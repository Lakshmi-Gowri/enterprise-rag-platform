from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import structlog
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.core.metrics import llm_inference_latency, llm_tokens_total

logger = structlog.get_logger(__name__)

_llm_instance: Optional[ChatOllama] = None

RAG_SYSTEM_PROMPT = """You are an expert AI assistant for an enterprise knowledge base.
Answer questions accurately and concisely based ONLY on the provided context.
If the context doesn't contain enough information, say so clearly.
Always cite the source documents in your answer.
Do not hallucinate or make up information."""

EXTRACTION_SYSTEM_PROMPT = """You are a precise information extractor.
Extract exactly what is asked from the provided context.
Give direct, factual answers. Keep answers concise."""


def get_llm() -> ChatOllama:
    global _llm_instance
    if _llm_instance is None:
        _llm_instance = ChatOllama(
            model=settings.OLLAMA_LLM_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=settings.OLLAMA_TEMPERATURE,
            num_predict=settings.OLLAMA_MAX_TOKENS,
            timeout=settings.OLLAMA_REQUEST_TIMEOUT,
        )
    return _llm_instance


class LLMService:
    """Wrapper around Ollama for structured RAG generation."""

    def __init__(self):
        self.llm = get_llm()
        self.model = settings.OLLAMA_LLM_MODEL

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True,
    )
    async def generate(
        self,
        query: str,
        context_chunks: List[Dict[str, Any]],
        query_type: str = "reasoning",
        trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate an answer from retrieved context.

        Returns dict with: answer, prompt_tokens, completion_tokens, latency_ms
        """
        system_prompt = (
            EXTRACTION_SYSTEM_PROMPT if query_type == "extraction" else RAG_SYSTEM_PROMPT
        )

        context = self._build_context(context_chunks)
        user_message = f"""Context:
{context}

Question: {query}

Answer:"""

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_message),
        ]

        t0 = time.perf_counter()
        response = await self.llm.ainvoke(messages)
        elapsed = time.perf_counter() - t0

        llm_inference_latency.labels(model=self.model).observe(elapsed)

        # Token accounting (Ollama response_metadata)
        meta = response.response_metadata or {}
        prompt_tokens = meta.get("prompt_eval_count", 0)
        completion_tokens = meta.get("eval_count", 0)

        llm_tokens_total.labels(direction="input").inc(prompt_tokens)
        llm_tokens_total.labels(direction="output").inc(completion_tokens)

        logger.info(
            "llm_generation_done",
            model=self.model,
            query_type=query_type,
            latency_ms=round(elapsed * 1000, 2),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            trace_id=trace_id,
        )

        return {
            "answer": response.content,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency_ms": round(elapsed * 1000, 2),
        }

    def _build_context(self, chunks: List[Dict[str, Any]]) -> str:
        """Format retrieved chunks into a numbered context block."""
        parts = []
        for i, chunk in enumerate(chunks, 1):
            meta = chunk.get("metadata", {})
            filename = meta.get("original_filename", meta.get("filename", "Unknown"))
            page = meta.get("page", "")
            page_str = f" (page {page})" if page else ""
            parts.append(f"[{i}] Source: {filename}{page_str}\n{chunk['text']}")
        return "\n\n---\n\n".join(parts)

    async def health_check(self) -> bool:
        """Check if Ollama is reachable and the model is available."""
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
                models = resp.json().get("models", [])
                return any(m["name"].startswith(self.model.split(":")[0]) for m in models)
        except Exception:
            return False
