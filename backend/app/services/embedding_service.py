from __future__ import annotations

from typing import List, Optional

import structlog
from langchain_ollama import OllamaEmbeddings
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qdrant_models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.core.config import settings
from app.core.metrics import rag_retrieval_latency

logger = structlog.get_logger(__name__)

_qdrant_client: Optional[AsyncQdrantClient] = None
_embedding_model: Optional[OllamaEmbeddings] = None


def get_embedding_model() -> OllamaEmbeddings:
    global _embedding_model
    if _embedding_model is None:
        _embedding_model = OllamaEmbeddings(
            model=settings.OLLAMA_EMBEDDING_MODEL,
        )
    return _embedding_model


def get_qdrant_client() -> AsyncQdrantClient:
    global _qdrant_client
    if _qdrant_client is None:
        _qdrant_client = AsyncQdrantClient(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
            timeout=30,
        )
    return _qdrant_client


class EmbeddingService:
    """Handles embeddings and Qdrant vector storage."""

    def __init__(self):
        self.client = get_qdrant_client()
        self.model = get_embedding_model()
        self.collection = settings.QDRANT_COLLECTION_NAME
        self.dim = settings.EMBEDDING_DIMENSION

    async def ensure_collection(self) -> None:
        """Create Qdrant collection if it doesn't exist."""
        try:
            await self.client.get_collection(self.collection)
            logger.info("qdrant_collection_exists", collection=self.collection)
        except (UnexpectedResponse, Exception):
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config=qdrant_models.VectorParams(
                    size=self.dim,
                    distance=qdrant_models.Distance.COSINE,
                ),
                hnsw_config=qdrant_models.HnswConfigDiff(
                    m=16,
                    ef_construct=100,
                ),
                optimizers_config=qdrant_models.OptimizersConfigDiff(
                    indexing_threshold=20000,
                ),
            )
            logger.info("qdrant_collection_created", collection=self.collection)

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Embed a list of texts using Ollama."""
        return await self.model.aembed_documents(texts)

    async def embed_query(self, text: str) -> List[float]:
        """Embed a single query string."""
        return await self.model.aembed_query(text)

    async def upsert_chunks(
        self,
        document_id: str,
        chunks: List[dict],
    ) -> int:
        """Embed and upsert document chunks into Qdrant.

        Each chunk dict: {id, text, metadata}
        """
        texts = [c["text"] for c in chunks]
        vectors = await self.embed_texts(texts)

        points = [
            qdrant_models.PointStruct(
                id=chunk["id"],
                vector=vector,
                payload={
                    "document_id": document_id,
                    "text": chunk["text"],
                    **chunk.get("metadata", {}),
                },
            )
            for chunk, vector in zip(chunks, vectors)
        ]

        await self.client.upsert(
            collection_name=self.collection,
            points=points,
            wait=True,
        )
        return len(points)

    async def search(
        self,
        query_vector: List[float],
        top_k: int = 10,
        filter_doc_ids: Optional[List[str]] = None,
    ) -> List[qdrant_models.ScoredPoint]:
        """Vector similarity search."""
        query_filter = None
        if filter_doc_ids:
            query_filter = qdrant_models.Filter(
                must=[
                    qdrant_models.FieldCondition(
                        key="document_id",
                        match=qdrant_models.MatchAny(any=filter_doc_ids),
                    )
                ]
            )

        with rag_retrieval_latency.labels(retrieval_type="vector").time():
            results = await self.client.search(
                collection_name=self.collection,
                query_vector=query_vector,
                limit=top_k,
                query_filter=query_filter,
                with_payload=True,
            )
        return results

    async def delete_document_chunks(self, document_id: str) -> None:
        """Delete all vectors belonging to a document."""
        await self.client.delete(
            collection_name=self.collection,
            points_selector=qdrant_models.FilterSelector(
                filter=qdrant_models.Filter(
                    must=[
                        qdrant_models.FieldCondition(
                            key="document_id",
                            match=qdrant_models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
        )
