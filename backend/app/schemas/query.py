from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    document_ids: Optional[List[uuid.UUID]] = None  # restrict to specific docs
    top_k: Optional[int] = Field(default=5, ge=1, le=20)
    include_sources: bool = True
    stream: bool = False


class SourceChunk(BaseModel):
    document_id: uuid.UUID
    filename: str
    content: str
    page: Optional[int]
    score: float
    retrieval_method: str  # bm25, vector, hybrid


class QueryResponse(BaseModel):
    query_id: uuid.UUID
    query: str
    answer: str
    query_type: str  # extraction | reasoning
    sources: List[SourceChunk]
    cache_hit: bool
    latency_ms: Dict[str, float]
    token_usage: Optional[Dict[str, int]]
    trace_id: Optional[str]
    created_at: datetime


class EvaluationRequest(BaseModel):
    query_id: uuid.UUID


class EvaluationResult(BaseModel):
    query_id: uuid.UUID
    faithfulness_score: float
    retrieval_precision: float
    hallucination_detected: bool
    notes: Optional[str]


class QueryLogRead(BaseModel):
    id: uuid.UUID
    query: str
    query_type: Optional[str]
    response: Optional[str]
    cache_hit: bool
    total_latency_ms: Optional[float]
    faithfulness_score: Optional[float]
    retrieval_precision: Optional[float]
    hallucination_detected: Optional[bool]
    created_at: datetime

    model_config = {"from_attributes": True}
