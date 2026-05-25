import uuid

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models.query_log import QueryLog
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.query import EvaluationRequest, EvaluationResult, QueryLogRead
from app.services.evaluation_service import EvaluationService

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.post("/run", response_model=EvaluationResult)
async def run_evaluation(
    body: EvaluationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run evaluation on a completed query."""
    result = await db.execute(
        select(QueryLog).where(
            QueryLog.id == body.query_id,
            QueryLog.user_id == current_user.id,
        )
    )
    log_entry = result.scalar_one_or_none()
    if not log_entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Query log not found")

    if not log_entry.response:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No response to evaluate")

    eval_service = EvaluationService()
    sources_as_docs = [
        {"text": s.get("content", ""), "metadata": s}
        for s in (log_entry.sources or [])
    ]
    scores = await eval_service.evaluate(
        query=log_entry.query,
        answer=log_entry.response,
        retrieved_docs=sources_as_docs,
    )

    # Persist scores
    log_entry.faithfulness_score = scores["faithfulness_score"]
    log_entry.retrieval_precision = scores["retrieval_precision"]
    log_entry.hallucination_detected = scores["hallucination_detected"]
    db.add(log_entry)

    return EvaluationResult(
        query_id=body.query_id,
        faithfulness_score=scores["faithfulness_score"],
        retrieval_precision=scores["retrieval_precision"],
        hallucination_detected=scores["hallucination_detected"],
        notes="Evaluated using local token-overlap + BM25 metrics",
    )


@router.get("/history", response_model=list[QueryLogRead])
async def get_query_history(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return query history with evaluation scores."""
    result = await db.execute(
        select(QueryLog)
        .where(QueryLog.user_id == current_user.id)
        .order_by(QueryLog.created_at.desc())
        .limit(limit)
    )
    return result.scalars().all()
