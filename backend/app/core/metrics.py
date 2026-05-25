from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram


# ── RAG Pipeline Metrics ──────────────────────────────────────────────────────

rag_query_total = Counter(
    "rag_query_total",
    "Total RAG queries processed",
    ["query_type", "status"],
)

rag_query_latency = Histogram(
    "rag_query_latency_seconds",
    "End-to-end RAG query latency",
    ["query_type"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
)

rag_retrieval_latency = Histogram(
    "rag_retrieval_latency_seconds",
    "Document retrieval latency",
    ["retrieval_type"],  # bm25, vector, hybrid
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0],
)

rag_docs_retrieved = Histogram(
    "rag_docs_retrieved_count",
    "Number of documents retrieved per query",
    ["stage"],  # pre_rerank, post_rerank
    buckets=[1, 2, 5, 10, 20, 50],
)

# ── LLM Metrics ───────────────────────────────────────────────────────────────

llm_tokens_total = Counter(
    "llm_tokens_total",
    "Total LLM tokens processed",
    ["direction"],  # input, output
)

llm_inference_latency = Histogram(
    "llm_inference_latency_seconds",
    "LLM inference latency",
    ["model"],
    buckets=[1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0],
)

# ── Cache Metrics ─────────────────────────────────────────────────────────────

cache_hits_total = Counter(
    "cache_hits_total",
    "Semantic cache hits",
    ["cache_type"],  # exact, semantic
)

cache_misses_total = Counter(
    "cache_misses_total",
    "Semantic cache misses",
)

# ── Ingestion Metrics ─────────────────────────────────────────────────────────

documents_ingested_total = Counter(
    "documents_ingested_total",
    "Total documents ingested",
    ["status", "file_type"],
)

ingestion_latency = Histogram(
    "ingestion_latency_seconds",
    "Document ingestion latency",
    ["file_type"],
    buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 300.0],
)

chunks_created_total = Counter(
    "chunks_created_total",
    "Total text chunks created during ingestion",
)

# ── Active Sessions ───────────────────────────────────────────────────────────

active_queries_gauge = Gauge(
    "rag_active_queries",
    "Number of currently processing queries",
)

# ── Evaluation Metrics ────────────────────────────────────────────────────────

eval_faithfulness = Histogram(
    "eval_faithfulness_score",
    "Answer faithfulness score",
    buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
)

eval_retrieval_precision = Histogram(
    "eval_retrieval_precision_score",
    "Retrieval precision score",
    buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
)


def setup_metrics() -> None:
    """Called at app startup to initialise any metric state."""
    active_queries_gauge.set(0)
