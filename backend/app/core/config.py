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
    # Reject oversized JSON/upload bodies before they reach a route.
    max_request_body_bytes: int = Field(default=12 * 1024 * 1024, ge=1024)
    # Emit HSTS only when the deployment is served over HTTPS.
    enable_hsts: bool = Field(default=False)
    # Rate limiting is on by default. It degrades to a per-process limiter when
    # Redis is unavailable so auth endpoints never become an open relay.
    rate_limit_enabled: bool = Field(default=True)
    trust_proxy_headers: bool = Field(default=False)

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/aegissupport"
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=200)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=300)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_statement_timeout_ms: int = Field(default=30000, ge=1000, le=600000)
    redis_url: str = Field(default="redis://localhost:6379/0")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    # Chrome extension pages have an opaque ``chrome-extension://<id>`` origin.
    # The autofill extension normally relies on host permissions, but matching
    # the scheme here keeps browser CORS preflights working in every browser.
    cors_origin_regex: str | None = Field(
        default=r"^chrome-extension://[a-p]{32}$",
        description="Optional regex for extra allowed origins (extension IDs).",
    )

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
        is_production = self.app_env.lower() == "production"
        if is_production and self.jwt_secret_key == _DEV_JWT_FALLBACK:
            raise ValueError("JWT_SECRET_KEY must be set to a strong secret in production.")
        if len(self.jwt_secret_key) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters.")
        if is_production and not self.app_encryption_key.get_secret_value().strip():
            raise ValueError("APP_ENCRYPTION_KEY must be set in production.")
        if is_production and self.debug:
            raise ValueError("DEBUG must be false in production.")
        if is_production and not self.refresh_cookie_secure:
            raise ValueError("REFRESH_COOKIE_SECURE must be true in production.")
        if is_production and "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain '*' in production.")
        if self.jwt_algorithm not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be an HMAC algorithm.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
