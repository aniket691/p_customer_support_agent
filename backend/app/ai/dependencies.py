"""FastAPI dependencies for AI providers.

Routes depend on a *factory* rather than a live provider. The factory is
resolved per request, but the API key is only read when the first agent turn
actually runs. That keeps the app bootable without secrets and lets the
message endpoint persist the customer's text before any network call.
"""

from __future__ import annotations

from collections.abc import Callable

from app.ai.providers import GroqLLMProvider, LLMProvider
from app.core.config import get_settings

LLMFactory = Callable[[], LLMProvider]


def get_llm_factory() -> LLMFactory:
    """Return a callable that builds the configured LLM provider."""

    def build() -> LLMProvider:
        settings = get_settings()
        if settings.llm_provider != "groq":
            raise RuntimeError(f"Unsupported LLM provider: {settings.llm_provider}")
        return GroqLLMProvider(
            api_key=settings.require_groq_key(),
            default_model=settings.llm_default_model,
            ca_bundle=settings.llm_ca_bundle,
        )

    return build
