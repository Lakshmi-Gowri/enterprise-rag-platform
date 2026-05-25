from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

import structlog
from rank_bm25 import BM25Okapi

from app.core.config import settings
from app.core.metrics import rag_docs_retrieved, rag_retrieval_latency
from app.services.cache_service import CacheService
from app.services.embedding_service import EmbeddingService

logger = structlog.get_logger(__name__)


def tokenize(text: str) -> List[str]:
    """Simple whitespace tokenizer with lowercasing."""
    return text.lower().split()


class HybridRetriever:
    """
    Hybrid retrieval combining BM25 (keyword) + Vector (semantic).

    Score fusion: RRF (Reciprocal Rank Fusion) for combining rankings.
    Final score = alpha * vector_score + (1 - alpha) * bm25_score
    """

    def __init__(
        self,
        embedding_service: Optional[EmbeddingService] = None,
        cache_service: Optional[CacheService] = None,
    ):
        self.embedding_service = embedding_service or EmbeddingService()
        self.cache_service = cache_service or CacheService()
        self.alpha = settings.HYBRID_ALPHA

    async def retrieve(
        self,
        query: str,
        top_k: int = 10,
        filter_doc_ids: Optional[List[str]] = None,
        query_embedding: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Execute hybrid retrieval:
        1. BM25 keyword search
        2. Vector similarity search (concurrent with BM25)
        3. RRF score fusion
        """
        # Reuse a pre-computed embedding (e.g. from cache check) to avoid a
        # second Ollama roundtrip, which costs ~5 s on CPU.
        if query_embedding is None:
            query_embedding = await self.embedding_service.embed_query(query)

        # Run both retrievals concurrently
        bm25_results, vector_results = await asyncio.gather(
            self._bm25_search(query, filter_doc_ids, top_k),
            self._vector_search(query_embedding, filter_doc_ids, top_k),
        )

        # Fuse scores
        fused = self._reciprocal_rank_fusion(bm25_results, vector_results, top_k=top_k)
        rag_docs_retrieved.labels(stage="pre_rerank").observe(len(fused))
        return fused

    async def _bm25_search(
        self,
        query: str,
        filter_doc_ids: Optional[List[str]],
        top_k: int,
    ) -> List[Dict[str, Any]]:
        t0 = time.perf_counter()
        try:
            corpus_texts, metadata_list = await self.cache_service.get_bm25_corpus(filter_doc_ids)
            if not corpus_texts:
                return []

            tokenized_corpus = [tokenize(t) for t in corpus_texts]
            bm25 = BM25Okapi(tokenized_corpus)
            scores = bm25.get_scores(tokenize(query))

            # Get top_k indices
            import numpy as np
            top_indices = np.argsort(scores)[::-1][:top_k]

            results = []
            for idx in top_indices:
                if scores[idx] > 0:
                    results.append(
                        {
                            "text": corpus_texts[idx],
                            "score": float(scores[idx]),
                            "metadata": metadata_list[idx] if idx < len(metadata_list) else {},
                            "retrieval_method": "bm25",
                        }
                    )
            return results
        except Exception as e:
            logger.warning("bm25_search_failed", error=str(e))
            return []
        finally:
            elapsed = time.perf_counter() - t0
            rag_retrieval_latency.labels(retrieval_type="bm25").observe(elapsed)

    async def _vector_search(
        self,
        query_embedding: List[float],
        filter_doc_ids: Optional[List[str]],
        top_k: int,
    ) -> List[Dict[str, Any]]:
        results = await self.embedding_service.search(
            query_vector=query_embedding,
            top_k=top_k,
            filter_doc_ids=filter_doc_ids,
        )
        return [
            {
                "text": r.payload.get("text", ""),
                "score": float(r.score),
                "metadata": {k: v for k, v in r.payload.items() if k != "text"},
                "retrieval_method": "vector",
            }
            for r in results
        ]

    def _reciprocal_rank_fusion(
        self,
        bm25_results: List[Dict],
        vector_results: List[Dict],
        top_k: int,
        k: int = 60,  # RRF constant
    ) -> List[Dict[str, Any]]:
        """Fuse BM25 and vector results using Reciprocal Rank Fusion."""
        scores: Dict[str, float] = {}
        docs: Dict[str, Dict] = {}

        def _key(doc: Dict) -> str:
            meta = doc.get("metadata", {})
            # Use chunk_id if available, else hash of text
            chunk_id = meta.get("chunk_id") or meta.get("id")
            if chunk_id:
                return str(chunk_id)
            import hashlib
            return hashlib.md5(doc["text"].encode()).hexdigest()

        for rank, doc in enumerate(bm25_results):
            key = _key(doc)
            scores[key] = scores.get(key, 0) + 1 / (k + rank + 1)
            if key not in docs:
                docs[key] = doc

        for rank, doc in enumerate(vector_results):
            key = _key(doc)
            scores[key] = scores.get(key, 0) + 1 / (k + rank + 1)
            if key not in docs:
                docs[key] = doc
            else:
                # Prefer higher individual scores
                if doc["score"] > docs[key]["score"]:
                    docs[key] = {**docs[key], "score": doc["score"], "retrieval_method": "hybrid"}

        # Sort by RRF score
        sorted_keys = sorted(scores, key=lambda k: scores[k], reverse=True)[:top_k]

        fused = []
        for key in sorted_keys:
            doc = docs[key].copy()
            doc["rrf_score"] = scores[key]
            doc["retrieval_method"] = "hybrid"
            fused.append(doc)

        return fused
