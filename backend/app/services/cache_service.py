from __future__ import annotations

import hashlib
import json
import pickle
from typing import Any, List, Optional, Tuple

import numpy as np
import redis.asyncio as aioredis
import structlog
from sklearn.metrics.pairwise import cosine_similarity

from app.core.config import settings
from app.core.metrics import cache_hits_total, cache_misses_total

logger = structlog.get_logger(__name__)

_redis_client: Optional[aioredis.Redis] = None

CACHE_KEY_PREFIX = "rag:cache:"
BM25_INDEX_KEY_PREFIX = "rag:bm25:"
SEMANTIC_CACHE_THRESHOLD = 0.92  # cosine similarity threshold for semantic cache hit


def get_redis_client() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=False,  # binary for pickle
            socket_connect_timeout=5,
            retry_on_timeout=True,
        )
    return _redis_client


class CacheService:
    """
    Semantic + exact caching layer.

    Strategy:
    1. Check exact hash cache (O(1)).
    2. If miss, scan semantic cache index for similar queries.
    3. On miss, after LLM response, store in both caches.
    """

    def __init__(self):
        self.redis = get_redis_client()
        self.ttl = settings.CACHE_TTL_SECONDS

    def _query_hash(self, query: str) -> str:
        return hashlib.sha256(query.strip().lower().encode()).hexdigest()

    def _exact_key(self, query_hash: str) -> str:
        return f"{CACHE_KEY_PREFIX}exact:{query_hash}"

    def _semantic_index_key(self) -> str:
        return f"{CACHE_KEY_PREFIX}semantic_index"

    async def get_exact(self, query: str) -> Optional[dict]:
        """Check exact-match cache."""
        key = self._exact_key(self._query_hash(query))
        raw = await self.redis.get(key)
        if raw:
            cache_hits_total.labels(cache_type="exact").inc()
            logger.debug("cache_exact_hit", query=query[:60])
            return json.loads(raw)
        return None

    async def get_semantic(
        self, query: str, query_embedding: List[float]
    ) -> Optional[dict]:
        """Check semantic cache via cosine similarity."""
        raw_index = await self.redis.get(self._semantic_index_key())
        if not raw_index:
            return None

        index: list = pickle.loads(raw_index)
        if not index:
            return None

        query_vec = np.array(query_embedding).reshape(1, -1)
        index_vecs = np.array([entry["embedding"] for entry in index])
        sims = cosine_similarity(query_vec, index_vecs)[0]
        best_idx = int(np.argmax(sims))
        best_score = float(sims[best_idx])

        if best_score >= SEMANTIC_CACHE_THRESHOLD:
            entry = index[best_idx]
            # Fetch the actual response
            raw = await self.redis.get(self._exact_key(entry["query_hash"]))
            if raw:
                cache_hits_total.labels(cache_type="semantic").inc()
                logger.info(
                    "cache_semantic_hit",
                    similarity=round(best_score, 4),
                    cached_query=entry["query"][:60],
                )
                return json.loads(raw)
        return None

    async def set(
        self, query: str, query_embedding: List[float], response: dict
    ) -> None:
        """Store response in exact + semantic cache."""
        query_hash = self._query_hash(query)
        key = self._exact_key(query_hash)

        # Exact cache
        await self.redis.setex(key, self.ttl, json.dumps(response))

        # Update semantic index
        raw_index = await self.redis.get(self._semantic_index_key())
        index: list = pickle.loads(raw_index) if raw_index else []

        # Avoid duplicates
        index = [e for e in index if e["query_hash"] != query_hash]
        index.append(
            {
                "query": query[:200],
                "query_hash": query_hash,
                "embedding": query_embedding,
            }
        )

        # Keep index bounded
        if len(index) > 10_000:
            index = index[-10_000:]

        await self.redis.setex(
            self._semantic_index_key(), self.ttl * 2, pickle.dumps(index)
        )
        logger.debug("cache_stored", query=query[:60])

    async def invalidate(self, query: str) -> None:
        await self.redis.delete(self._exact_key(self._query_hash(query)))

    # ── BM25 Index Storage ────────────────────────────────────────────────────

    async def store_bm25_index(self, document_id: str, corpus: List[str]) -> None:
        """Persist tokenised corpus for BM25 in Redis."""
        key = f"{BM25_INDEX_KEY_PREFIX}{document_id}"
        await self.redis.set(key, pickle.dumps(corpus))

    async def get_bm25_corpus(self, document_ids: Optional[List[str]] = None) -> Tuple[List[str], List[dict]]:
        """
        Return (corpus_texts, metadata_list) for BM25 scoring.
        If document_ids is None, return all.
        """
        if document_ids:
            keys = [f"{BM25_INDEX_KEY_PREFIX}{did}" for did in document_ids]
        else:
            # Scan all BM25 keys
            keys = []
            async for key in self.redis.scan_iter(f"{BM25_INDEX_KEY_PREFIX}*"):
                keys.append(key.decode() if isinstance(key, bytes) else key)

        corpus_texts: List[str] = []
        metadata_list: List[dict] = []

        for key in keys:
            raw = await self.redis.get(key)
            if raw:
                entries: List[dict] = pickle.loads(raw)
                for entry in entries:
                    corpus_texts.append(entry.get("text", ""))
                    metadata_list.append(entry.get("metadata", {}))

        return corpus_texts, metadata_list

    async def health_check(self) -> bool:
        try:
            await self.redis.ping()
            return True
        except Exception:
            return False
