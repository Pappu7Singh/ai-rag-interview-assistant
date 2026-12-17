"""Centralized application settings loaded from environment variables."""

from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration; secrets belong in environment variables."""

    app_name: str = "AI-Powered Document Assistant & Interview Booking System"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = (
        "postgresql+asyncpg://app_user:replace_with_a_local_password@localhost:5432/"
        "document_assistant"
    )
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "document_chunks"
    qdrant_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    openai_chat_model: str = "gpt-4o-mini"
    embedding_dimensions: int = Field(default=1536, ge=1)
    max_upload_file_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    embedding_batch_size: int = Field(default=100, ge=1, le=2048)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    max_rag_context_chars: int = Field(default=24000, ge=1000)
    max_conversation_history_messages: int = Field(
        default=20, ge=2, le=200, multiple_of=2
    )
    max_conversation_history_chars: int = Field(default=12000, ge=1000)
    conversation_ttl_seconds: int = Field(default=86400, ge=60)
    max_answer_tokens: int = Field(default=800, ge=1, le=8192)
    booking_timezone: str = "UTC"

    @field_validator("booking_timezone")
    @classmethod
    def validate_booking_timezone(cls, value: str) -> str:
        """Require a valid IANA timezone for interpreting preferred times."""
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("booking_timezone must be a valid IANA timezone") from exc
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached settings instance for dependency injection."""
    return Settings()
