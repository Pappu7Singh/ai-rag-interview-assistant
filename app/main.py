"""FastAPI application factory and lifespan resource management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from qdrant_client import AsyncQdrantClient
from redis.asyncio import Redis

from app.api.routes.chat import router as chat_router
from app.api.routes.documents import router as documents_router
from app.api.routes.health import router as health_router
from app.core.config import get_settings
from app.db.session import create_session_factory
from app.services.booking_state_store import RedisBookingStateStore
from app.services.conversation_store import RedisConversationStore
from app.services.embeddings import OpenAIEmbeddingService
from app.services.llm import OpenAIChatService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create shared database resources at startup and dispose them at shutdown."""
    settings = get_settings()
    engine, session_factory = create_session_factory(settings.database_url)
    app.state.db_engine = engine
    app.state.session_factory = session_factory
    app.state.settings = settings
    app.state.embedding_provider = OpenAIEmbeddingService(settings)
    app.state.chat_generator = OpenAIChatService(settings)
    app.state.qdrant_client = AsyncQdrantClient(
        url=settings.qdrant_url,
        api_key=(
            settings.qdrant_api_key.get_secret_value()
            if settings.qdrant_api_key
            else None
        ),
    )
    app.state.redis_client = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )
    app.state.conversation_store = RedisConversationStore(
        client=app.state.redis_client,
        max_messages=settings.max_conversation_history_messages,
        ttl_seconds=settings.conversation_ttl_seconds,
    )
    app.state.booking_state_store = RedisBookingStateStore(
        client=app.state.redis_client,
        ttl_seconds=settings.conversation_ttl_seconds,
    )
    try:
        yield
    finally:
        try:
            await app.state.embedding_provider.close()
        finally:
            try:
                await app.state.chat_generator.close()
            finally:
                try:
                    await app.state.qdrant_client.close()
                finally:
                    try:
                        await app.state.redis_client.aclose()
                    finally:
                        await engine.dispose()


def create_app() -> FastAPI:
    """Build and configure the application instance."""
    settings = get_settings()
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    application.include_router(health_router)
    application.include_router(documents_router)
    application.include_router(chat_router)
    return application


app = create_app()
