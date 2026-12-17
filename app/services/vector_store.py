"""Qdrant collection management and document chunk storage."""

from uuid import UUID, uuid5

from qdrant_client import AsyncQdrantClient, models

from app.core.config import Settings
from app.schemas.chat import RetrievedChunk


class QdrantVectorStore:
    """Ensure the configured collection exists and store chunk vectors."""

    def __init__(self, client: AsyncQdrantClient, settings: Settings) -> None:
        self._client = client
        self._collection = settings.qdrant_collection
        self._dimensions = settings.embedding_dimensions

    async def ensure_collection(self) -> None:
        """Create the collection when absent and reject incompatible dimensions."""
        exists = await self._client.collection_exists(self._collection)
        if not exists:
            try:
                await self._client.create_collection(
                    collection_name=self._collection,
                    vectors_config=models.VectorParams(
                        size=self._dimensions,
                        distance=models.Distance.COSINE,
                    ),
                )
            except Exception:
                # Another concurrent request may have created it after our check.
                if not await self._client.collection_exists(self._collection):
                    raise

        collection = await self._client.get_collection(self._collection)
        vectors = collection.config.params.vectors
        if isinstance(vectors, dict) or vectors.size != self._dimensions:
            raise RuntimeError(
                f"Qdrant collection {self._collection!r} does not match the configured "
                f"{self._dimensions}-dimension unnamed vector configuration"
            )

    async def store_chunks(
        self,
        document_id: UUID,
        filename: str,
        chunks: list[str],
        embeddings: list[list[float]],
    ) -> None:
        """Upsert chunk vectors and source metadata as Qdrant point payloads."""
        if len(chunks) != len(embeddings):
            raise ValueError("Each chunk must have exactly one embedding")
        points = [
            models.PointStruct(
                id=str(uuid5(document_id, str(index))),
                vector=embedding,
                payload={
                    "document_id": str(document_id),
                    "chunk_index": index,
                    "original_text": chunk,
                    "filename": filename,
                },
            )
            for index, (chunk, embedding) in enumerate(
                zip(chunks, embeddings, strict=True)
            )
        ]
        if points:
            await self._client.upsert(
                collection_name=self._collection,
                points=points,
                wait=True,
            )

    async def delete_document_chunks(self, document_id: UUID) -> None:
        """Remove all points belonging to a document (compensating cleanup)."""
        await self._client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=str(document_id)),
                        )
                    ]
                )
            ),
            wait=True,
        )

    async def search(
        self,
        query_vector: list[float],
        limit: int,
    ) -> list[RetrievedChunk]:
        """Return the highest-scoring chunks and their stored source payloads."""
        await self.ensure_collection()
        result = await self._client.query_points(
            collection_name=self._collection,
            query=query_vector,
            limit=limit,
            with_payload=True,
        )
        chunks: list[RetrievedChunk] = []
        for point in result.points:
            payload = point.payload or {}
            try:
                chunks.append(
                    RetrievedChunk(
                        document_id=payload["document_id"],
                        chunk_index=payload["chunk_index"],
                        filename=payload["filename"],
                        text=payload["original_text"],
                        score=point.score,
                    )
                )
            except (KeyError, ValueError, TypeError):
                # Ignore malformed payloads rather than returning false citations.
                continue
        return chunks
