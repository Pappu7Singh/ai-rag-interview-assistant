"""OpenAI embedding adapter."""

from openai import AsyncOpenAI

from app.core.config import Settings


class OpenAIEmbeddingService:
    """Generate vectors through OpenAI's asynchronous embeddings API."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncOpenAI | None = None

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate one embedding per input text, preserving input order."""
        if not texts:
            return []
        if self._settings.openai_api_key is None:
            raise RuntimeError("OPENAI_API_KEY is required for document ingestion")
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=self._settings.openai_api_key.get_secret_value()
            )

        embeddings: list[list[float]] = []
        batch_size = self._settings.embedding_batch_size
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset : offset + batch_size]
            response = await self._client.embeddings.create(
                model=self._settings.openai_embedding_model,
                input=batch,
                dimensions=self._settings.embedding_dimensions,
            )
            ordered_items = sorted(response.data, key=lambda item: item.index)
            embeddings.extend(item.embedding for item in ordered_items)
        return embeddings

    async def close(self) -> None:
        """Close the OpenAI HTTP client when it has been initialized."""
        if self._client is not None:
            await self._client.close()
