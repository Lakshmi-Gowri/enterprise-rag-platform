import uuid
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.rate_limit import limiter
from app.db.models.query_log import QueryLog
from app.db.models.user import User
from app.db.session import get_db
from app.rag.graph import run_rag_pipeline
from app.schemas.query import QueryRequest, QueryResponse, SourceChunk

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.post("", response_model=QueryResponse)
@limiter.limit("20/minute")
async def query(
    request: Request,
    body: QueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Execute a RAG query against the knowledge base.

    Flow:
    1. Classify query (extraction vs reasoning)
    2. Check semantic cache
    3. Hybrid retrieval (BM25 + vector)
    4. Cross-encoder reranking
    5. LLM generation (if not cached)
    6. Evaluation (faithfulness, hallucination)
    7. Store in cache + log to DB
    """
    doc_filters = (
        [str(did) for did in body.document_ids] if body.document_ids else None
    )

    try:
        result = await run_rag_pipeline(
            query=body.query,
            user_id=str(current_user.id),
            doc_filters=doc_filters,
            top_k=body.top_k or 5,
        )
    except Exception as e:
        logger.error("query_failed", error=str(e), user_id=str(current_user.id))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Query processing failed. Please try again.",
        )

    # Persist query log
    evaluation = result.get("evaluation") or {}
    timings = result.get("timings", {})
    token_usage = result.get("token_usage") or {}

    log_entry = QueryLog(
        user_id=current_user.id,
        query=body.query,
        query_type=result.get("query_type"),
        response=result["answer"],
        sources=result.get("sources", []),
        cache_hit=result["cache_hit"],
        total_latency_ms=timings.get("total"),
        retrieval_latency_ms=timings.get("retrieval"),
        llm_latency_ms=timings.get("llm"),
        prompt_tokens=token_usage.get("prompt_tokens"),
        completion_tokens=token_usage.get("completion_tokens"),
        faithfulness_score=evaluation.get("faithfulness_score"),
        retrieval_precision=evaluation.get("retrieval_precision"),
        hallucination_detected=evaluation.get("hallucination_detected"),
        trace_id=result.get("trace_id"),
    )
    db.add(log_entry)
    await db.flush()

    sources = [
        SourceChunk(
            document_id=uuid.UUID(s["document_id"]) if s.get("document_id") else uuid.uuid4(),
            filename=s.get("filename", ""),
            content=s.get("content", ""),
            page=s.get("page"),
            score=s.get("score", 0.0),
            retrieval_method=s.get("retrieval_method", "hybrid"),
        )
        for s in result.get("sources", [])
    ]

    return QueryResponse(
        query_id=log_entry.id,
        query=body.query,
        answer=result["answer"],
        query_type=result.get("query_type", "reasoning"),
        sources=sources if body.include_sources else [],
        cache_hit=result["cache_hit"],
        latency_ms=timings,
        token_usage=result.get("token_usage"),
        trace_id=result.get("trace_id"),
        created_at=datetime.now(timezone.utc),
    )
