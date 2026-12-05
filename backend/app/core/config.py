from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_JWT_FALLBACK = "dev-only-insecure-jwt-secret-change-in-production-32b"


class Settings(BaseSettings):
    """Application configuration loaded strictly from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AegisSupport API"
    app_env: str = Field(default="development")
    debug: bool = Field(default=False)
    api_v1_prefix: str = "/api/v1"
    log_level: str = Field(default="INFO")

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/aegissupport"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # Security & Auth
    jwt_secret_key: str = Field(default=_DEV_JWT_FALLBACK)
    app_encryption_key: SecretStr = Field(default=SecretStr(""))
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=15, ge=1, le=120)
    customer_token_expire_minutes: int = Field(default=1440, ge=15, le=10080)
    refresh_token_expire_days: int = Field(default=14, ge=1, le=90)
    refresh_cookie_name: str = Field(default="aegis_refresh_token")
    refresh_cookie_secure: bool = Field(default=False)
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = Field(default="lax")

    # AI Providers
    llm_provider: str = Field(default="groq")
    groq_api_key: SecretStr = Field(default=SecretStr(""))
    llm_default_model: str = Field(default="openai/gpt-oss-120b")
    llm_transcription_model: str = Field(default="whisper-large-v3-turbo")
    # Optional PEM bundle for environments with TLS inspection (e.g. a
    # corporate antivirus/proxy root). Verification is never disabled.
    llm_ca_bundle: str | None = Field(default=None)
    # Voice uploads are transcribed in memory and never persisted.
    voice_max_audio_bytes: int = Field(default=10 * 1024 * 1024, ge=64 * 1024)

    embedding_provider: str = Field(default="local")
    embedding_api_key: SecretStr = Field(default=SecretStr(""))
    embedding_base_url: str = Field(default="https://api.openai.com/v1")
    embedding_model: str = Field(default="text-embedding-3-small")
    embedding_dimensions: int = Field(default=1536, ge=1)

    # Retrieval (RAG)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_candidate_k: int = Field(default=30, ge=1, le=100)
    rag_min_score: float = Field(default=0.05, ge=0.0, le=1.0)
    chunk_size_chars: int = Field(default=800, ge=100, le=4000)
    chunk_overlap_chars: int = Field(default=120, ge=0, le=1000)

    def require_groq_key(self) -> str:
        """Return the Groq API key or raise a clear configuration error."""
        key = self.groq_api_key.get_secret_value().strip()
        if not key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Add it to backend/.env or the process environment."
            )
        return key

    def require_embedding_key(self) -> str:
        """Return the embedding API key or raise a clear configuration error."""
        key = self.embedding_api_key.get_secret_value().strip()
        if not key:
            raise RuntimeError(
                "EMBEDDING_API_KEY is not set. Add it to backend/.env or the process environment."
            )
        return key

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env.lower() == "production" and self.jwt_secret_key == _DEV_JWT_FALLBACK:
            raise ValueError("JWT_SECRET_KEY must be set to a strong secret in production.")
        if len(self.jwt_secret_key) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters.")
        if (
            self.app_env.lower() == "production"
            and not self.app_encryption_key.get_secret_value().strip()
        ):
            raise ValueError("APP_ENCRYPTION_KEY must be set in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
