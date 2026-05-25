from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional, TypedDict

import structlog
from langgraph.graph import END, StateGraph

from app.core.metrics import active_queries_gauge, rag_query_latency, rag_query_total
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.query_classifier import QueryClassifier
from app.rag.reranker import Reranker
from app.services.cache_service import CacheService
from app.services.embedding_service import EmbeddingService
from app.services.evaluation_service import EvaluationService
from app.services.llm_service import LLMService

logger = structlog.get_logger(__name__)


# ── State Schema ──────────────────────────────────────────────────────────────

class RAGState(TypedDict):
    # Input
    query: str
    user_id: str
    doc_filters: Optional[List[str]]
    top_k: int
    trace_id: str

    # Classification
    query_type: str  # "extraction" | "reasoning"

    # Cache
    cache_hit: bool
    cached_response: Optional[Dict[str, Any]]

    # Retrieval
    query_embedding: Optional[List[float]]
    retrieved_docs: List[Dict[str, Any]]
    reranked_docs: List[Dict[str, Any]]

    # Generation
    answer: str
    token_usage: Optional[Dict[str, int]]

    # Evaluation
    evaluation: Optional[Dict[str, Any]]

    # Timing
    timings: Dict[str, float]

    # Final
    error: Optional[str]


# ── Node Functions ────────────────────────────────────────────────────────────

def build_rag_graph(
    embedding_service: Optional[EmbeddingService] = None,
    cache_service: Optional[CacheService] = None,
    llm_service: Optional[LLMService] = None,
    reranker: Optional[Reranker] = None,
    eval_service: Optional[EvaluationService] = None,
) -> StateGraph:
    """Build and compile the LangGraph RAG pipeline."""

    # Initialise services (singleton-friendly)
    _embedding = embedding_service or EmbeddingService()
    _cache = cache_service or CacheService()
    _llm = llm_service or LLMService()
    _reranker = reranker or Reranker()
    _retriever = HybridRetriever(embedding_service=_embedding, cache_service=_cache)
    _classifier = QueryClassifier()
    _eval = eval_service or EvaluationService(llm_service=_llm)

    # ── Node: Conversational Response ───────────────────────────────────

    async def conversational_response(state: RAGState) -> RAGState:
        """Return an instant reply for greetings / chitchat without touching retrieval."""
        state["answer"] = _classifier.conversational_reply(state["query"])
        state["retrieved_docs"] = []
        state["reranked_docs"] = []
        state["token_usage"] = None
        state["evaluation"] = None
        state["timings"]["conversational"] = 0.0
        logger.info("node_conversational", trace_id=state["trace_id"])
        return state

    # ── Node: Classify Query ────────────────────────────────────────────────

    async def classify_query(state: RAGState) -> RAGState:
        t0 = time.perf_counter()
        query_type = _classifier.classify(state["query"])
        state["query_type"] = query_type
        state["timings"]["classify"] = (time.perf_counter() - t0) * 1000
        logger.info("node_classify", query_type=query_type, trace_id=state["trace_id"])
        return state

    # ── Node: Check Cache ───────────────────────────────────────────────────

    async def check_cache(state: RAGState) -> RAGState:
        t0 = time.perf_counter()

        # Step 1: exact cache check (no embedding needed)
        cached = await _cache.get_exact(state["query"])
        if cached:
            state["cache_hit"] = True
            state["cached_response"] = cached
            state["timings"]["cache_check"] = (time.perf_counter() - t0) * 1000
            return state

        # Embed query (needed for both semantic cache and vector retrieval)
        embedding = await _embedding.embed_query(state["query"])
        state["query_embedding"] = embedding

        # Step 2: semantic cache check
        cached = await _cache.get_semantic(state["query"], embedding)
        if cached:
            state["cache_hit"] = True
            state["cached_response"] = cached
            state["timings"]["cache_check"] = (time.perf_counter() - t0) * 1000
            return state

        state["cache_hit"] = False
        state["timings"]["cache_check"] = (time.perf_counter() - t0) * 1000
        return state

    # ── Node: Retrieve Documents ────────────────────────────────────────────

    async def retrieve_documents(state: RAGState) -> RAGState:
        t0 = time.perf_counter()
        docs = await _retriever.retrieve(
            query=state["query"],
            top_k=state.get("top_k", 10),
            filter_doc_ids=state.get("doc_filters"),
            query_embedding=state.get("query_embedding"),  # reuse from cache check
        )
        state["retrieved_docs"] = docs
        state["timings"]["retrieval"] = (time.perf_counter() - t0) * 1000
        logger.info(
            "node_retrieve",
            docs_found=len(docs),
            trace_id=state["trace_id"],
        )
        return state

    # ── Node: Rerank Documents ──────────────────────────────────────────────

    async def rerank_documents(state: RAGState) -> RAGState:
        t0 = time.perf_counter()
        reranked = _reranker.rerank(
            query=state["query"],
            documents=state["retrieved_docs"],
        )
        state["reranked_docs"] = reranked
        state["timings"]["rerank"] = (time.perf_counter() - t0) * 1000
        logger.info(
            "node_rerank",
            docs_after_rerank=len(reranked),
            trace_id=state["trace_id"],
        )
        return state

    # ── Node: Generate Response ─────────────────────────────────────────────

    async def generate_response(state: RAGState) -> RAGState:
        t0 = time.perf_counter()

        # Smart routing: for simple extraction, try direct context answer first
        docs = state["reranked_docs"]
        query_type = state.get("query_type", "reasoning")

        result = await _llm.generate(
            query=state["query"],
            context_chunks=docs,
            query_type=query_type,
            trace_id=state["trace_id"],
        )

        state["answer"] = result["answer"]
        state["token_usage"] = {
            "prompt_tokens": result["prompt_tokens"],
            "completion_tokens": result["completion_tokens"],
        }
        state["timings"]["llm"] = result["latency_ms"]
        logger.info(
            "node_generate",
            tokens=result["completion_tokens"],
            trace_id=state["trace_id"],
        )
        return state

    # ── Node: Evaluate Response ─────────────────────────────────────────────

    async def evaluate_response(state: RAGState) -> RAGState:
        t0 = time.perf_counter()
        try:
            evaluation = await _eval.evaluate(
                query=state["query"],
                answer=state["answer"],
                retrieved_docs=state["reranked_docs"],
                query_type=state.get("query_type", "reasoning"),
            )
            state["evaluation"] = evaluation
        except Exception as e:
            logger.warning("evaluation_failed", error=str(e))
            state["evaluation"] = None
        state["timings"]["evaluation"] = (time.perf_counter() - t0) * 1000
        return state

    # ── Node: Cache Response ────────────────────────────────────────────────

    async def cache_response(state: RAGState) -> RAGState:
        if not state["cache_hit"] and state.get("answer"):
            try:
                embedding = state.get("query_embedding") or await _embedding.embed_query(
                    state["query"]
                )
                await _cache.set(
                    query=state["query"],
                    query_embedding=embedding,
                    response={
                        "answer": state["answer"],
                        "query_type": state.get("query_type"),
                        "token_usage": state.get("token_usage"),
                    },
                )
            except Exception as e:
                logger.warning("cache_store_failed", error=str(e))
        return state

    # ── Routing Functions ───────────────────────────────────────────────────
    def route_after_classify(state: RAGState) -> str:
        return "conversational" if state["query_type"] == "conversational" else "cache"
    def route_after_cache(state: RAGState) -> str:
        return "cached" if state["cache_hit"] else "retrieve"

    # ── Build Graph ─────────────────────────────────────────────────────────

    graph = StateGraph(RAGState)

    graph.add_node("classify_query", classify_query)
    graph.add_node("conversational_response", conversational_response)
    graph.add_node("check_cache", check_cache)
    graph.add_node("retrieve_documents", retrieve_documents)
    graph.add_node("rerank_documents", rerank_documents)
    graph.add_node("generate_response", generate_response)
    graph.add_node("evaluate_response", evaluate_response)
    graph.add_node("cache_response", cache_response)

    graph.set_entry_point("classify_query")
    graph.add_conditional_edges(
        "classify_query",
        route_after_classify,
        {"conversational": "conversational_response", "cache": "check_cache"},
    )
    graph.add_edge("conversational_response", END)
    graph.add_conditional_edges(
        "check_cache",
        route_after_cache,
        {"cached": END, "retrieve": "retrieve_documents"},
    )
    graph.add_edge("retrieve_documents", "rerank_documents")
    graph.add_edge("rerank_documents", "generate_response")
    graph.add_edge("generate_response", "evaluate_response")
    graph.add_edge("evaluate_response", "cache_response")
    graph.add_edge("cache_response", END)

    return graph.compile()


# ── Pipeline Entry Point ──────────────────────────────────────────────────────

_compiled_graph = None


def get_rag_pipeline():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_rag_graph()
    return _compiled_graph


async def run_rag_pipeline(
    query: str,
    user_id: str,
    doc_filters: Optional[List[str]] = None,
    top_k: int = 5,
) -> Dict[str, Any]:
    """
    Execute the full RAG pipeline and return structured response.
    """
    trace_id = str(uuid.uuid4())
    pipeline = get_rag_pipeline()

    active_queries_gauge.inc()
    t_start = time.perf_counter()

    initial_state: RAGState = {
        "query": query,
        "user_id": user_id,
        "doc_filters": doc_filters,
        "top_k": top_k,
        "trace_id": trace_id,
        "query_type": "reasoning",
        "cache_hit": False,
        "cached_response": None,
        "query_embedding": None,
        "retrieved_docs": [],
        "reranked_docs": [],
        "answer": "",
        "token_usage": None,
        "evaluation": None,
        "timings": {},
        "error": None,
    }

    try:
        final_state = await pipeline.ainvoke(initial_state)
    except Exception as e:
        logger.error("rag_pipeline_failed", error=str(e), trace_id=trace_id)
        active_queries_gauge.dec()
        raise

    total_ms = (time.perf_counter() - t_start) * 1000
    active_queries_gauge.dec()

    query_type = final_state.get("query_type", "reasoning")
    rag_query_total.labels(query_type=query_type, status="success").inc()
    rag_query_latency.labels(query_type=query_type).observe(total_ms / 1000)

    # Build response
    if final_state["cache_hit"] and final_state.get("cached_response"):
        cached = final_state["cached_response"]
        return {
            "answer": cached["answer"],
            "query_type": cached.get("query_type", query_type),
            "sources": [],
            "cache_hit": True,
            "timings": {"total": total_ms, **final_state.get("timings", {})},
            "token_usage": cached.get("token_usage"),
            "evaluation": None,
            "trace_id": trace_id,
        }

    docs = final_state.get("reranked_docs", [])
    sources = [
        {
            "document_id": d.get("metadata", {}).get("document_id", ""),
            "filename": d.get("metadata", {}).get("original_filename", ""),
            "content": d["text"][:500],
            "page": d.get("metadata", {}).get("page"),
            "score": d.get("rerank_score", d.get("rrf_score", 0.0)),
            "retrieval_method": d.get("retrieval_method", "hybrid"),
        }
        for d in docs
    ]

    return {
        "answer": final_state.get("answer", ""),
        "query_type": query_type,
        "sources": sources,
        "cache_hit": False,
        "timings": {"total": total_ms, **final_state.get("timings", {})},
        "token_usage": final_state.get("token_usage"),
        "evaluation": final_state.get("evaluation"),
        "trace_id": trace_id,
    }
