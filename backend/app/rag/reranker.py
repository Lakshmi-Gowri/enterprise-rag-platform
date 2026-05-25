from __future__ import annotations

import time
from functools import lru_cache
from typing import Any, Dict, List

import structlog
from sentence_transformers import CrossEncoder

from app.core.config import settings
from app.core.metrics import rag_docs_retrieved, rag_retrieval_latency

logger = structlog.get_logger(__name__)

RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache(maxsize=1)
def _load_model() -> CrossEncoder:
    logger.info("loading_reranker_model", model=RERANKER_MODEL)
    model = CrossEncoder(RERANKER_MODEL, max_length=512)
    logger.info("reranker_model_loaded")
    return model


class Reranker:
    """
    Cross-encoder reranker using sentence-transformers.

    Runs locally – no API calls. The cross-encoder scores
    (query, passage) pairs directly, giving better ranking
    quality than bi-encoder cosine similarity alone.
    """

    def __init__(self):
        self.model = _load_model()
        self.top_k = settings.RERANK_TOP_K

    def rerank(
        self,
        query: str,
        documents: List[Dict[str, Any]],
        top_k: int | None = None,
    ) -> List[Dict[str, Any]]:
        """
        Rerank documents using cross-encoder.

        Args:
            query: User query string
            documents: List of dicts with 'text' key
            top_k: Number of top documents to return

        Returns:
            Reranked and trimmed document list
        """
        if not documents:
            return []

        top_k = top_k or self.top_k
        t0 = time.perf_counter()

        pairs = [(query, doc["text"]) for doc in documents]
        scores = self.model.predict(pairs, show_progress_bar=False)

        ranked = sorted(
            zip(documents, scores), key=lambda x: x[1], reverse=True
        )[:top_k]

        elapsed = time.perf_counter() - t0
        rag_retrieval_latency.labels(retrieval_type="rerank").observe(elapsed)
        rag_docs_retrieved.labels(stage="post_rerank").observe(len(ranked))

        logger.debug(
            "reranking_done",
            input_docs=len(documents),
            output_docs=len(ranked),
            latency_ms=round(elapsed * 1000, 2),
        )

        result = []
        for doc, score in ranked:
            result.append({**doc, "rerank_score": float(score)})
        return result
