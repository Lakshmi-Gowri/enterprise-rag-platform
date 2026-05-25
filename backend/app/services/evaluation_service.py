from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import structlog

from app.core.metrics import eval_faithfulness, eval_retrieval_precision
from app.services.llm_service import LLMService

logger = structlog.get_logger(__name__)

# Minimum context overlap ratio for faithfulness
FAITHFULNESS_THRESHOLD = 0.6
PRECISION_THRESHOLD = 0.5


class EvaluationService:
    """
    Local evaluation pipeline (no external APIs).

    Metrics:
    1. Faithfulness – answer is grounded in retrieved context
    2. Retrieval Precision – retrieved docs are relevant to query
    3. Hallucination Detection – answer contains info not in context
    """

    def __init__(self, llm_service: Optional[LLMService] = None):
        self.llm = llm_service or LLMService()

    async def evaluate(
        self,
        query: str,
        answer: str,
        retrieved_docs: List[Dict[str, Any]],
        query_type: str = "reasoning",
    ) -> Dict[str, Any]:
        """Run all evaluation metrics and return scores."""
        faithfulness = self._compute_faithfulness(answer, retrieved_docs)
        precision = await self._compute_retrieval_precision(query, retrieved_docs)
        hallucination = self._detect_hallucination(answer, retrieved_docs, faithfulness)

        eval_faithfulness.observe(faithfulness)
        eval_retrieval_precision.observe(precision)

        result = {
            "faithfulness_score": round(faithfulness, 4),
            "retrieval_precision": round(precision, 4),
            "hallucination_detected": hallucination,
        }

        logger.info(
            "evaluation_done",
            faithfulness=result["faithfulness_score"],
            precision=result["retrieval_precision"],
            hallucination=hallucination,
        )
        return result

    def _compute_faithfulness(
        self, answer: str, retrieved_docs: List[Dict[str, Any]]
    ) -> float:
        """
        Token overlap–based faithfulness.

        Measures what fraction of answer n-grams appear in context.
        Simple heuristic that runs locally without LLM calls.
        """
        if not retrieved_docs or not answer.strip():
            return 0.0

        context = " ".join(doc.get("text", "") for doc in retrieved_docs).lower()
        answer_tokens = set(re.findall(r"\b\w{4,}\b", answer.lower()))

        if not answer_tokens:
            return 1.0

        context_tokens = set(re.findall(r"\b\w{4,}\b", context))
        overlap = answer_tokens & context_tokens
        return len(overlap) / len(answer_tokens)

    async def _compute_retrieval_precision(
        self, query: str, retrieved_docs: List[Dict[str, Any]]
    ) -> float:
        """
        BM25-based relevance score.

        Score each retrieved document against the query using
        token overlap ratio. Averages across top documents.
        """
        if not retrieved_docs:
            return 0.0

        query_tokens = set(re.findall(r"\b\w{3,}\b", query.lower()))
        if not query_tokens:
            return 0.5

        scores = []
        for doc in retrieved_docs:
            text = doc.get("text", "").lower()
            doc_tokens = set(re.findall(r"\b\w{3,}\b", text))
            if doc_tokens:
                overlap = query_tokens & doc_tokens
                scores.append(len(overlap) / len(query_tokens))

        return sum(scores) / len(scores) if scores else 0.0

    def _detect_hallucination(
        self,
        answer: str,
        retrieved_docs: List[Dict[str, Any]],
        faithfulness_score: float,
    ) -> bool:
        """
        Flag potential hallucinations.

        A hallucination is suspected when:
        - Faithfulness < 0.4 (answer not grounded in context)
        - Answer contains numeric claims not found in context
        """
        if faithfulness_score < 0.4:
            return True

        # Check if answer introduces numbers not in context
        context = " ".join(doc.get("text", "") for doc in retrieved_docs)
        answer_numbers = set(re.findall(r"\b\d+(?:\.\d+)?\b", answer))
        context_numbers = set(re.findall(r"\b\d+(?:\.\d+)?\b", context))

        unsupported_numbers = answer_numbers - context_numbers
        # Allow a couple of numbers (dates, rankings etc.)
        if len(unsupported_numbers) > 3:
            return True

        return False
