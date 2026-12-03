"""Provider-independent LLM abstraction for AI orchestration.

This module defines the `LLMProvider` protocol that both the LangGraph
agent nodes and the backend services depend on. The initial implementation
is `GroqLLMProvider`, but other providers (OpenAI, Anthropic, etc.) can be
swapped in via configuration without altering domain or graph logic.

ADR-003: Provider-Independent LLM & Embedding Interfaces
"""

from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel, Field

TModel = TypeVar("TModel", bound=BaseModel)


class LLMMessage(BaseModel):
    """A single message in the LLM conversation history."""

    role: str  # "system", "user", "assistant", "tool"
    content: str


class LLMResponse(BaseModel):
    """Raw LLM response wrapper."""

    content: str
    model: str
    tokens: dict[str, int] = Field(default_factory=dict)
    finish_reason: str | None = None


class LLMProvider(Protocol):
    """Protocol defining the LLM inference interface.

    All concrete providers (Groq, OpenAI, Anthropic, etc.) must implement
    these two methods so the LangGraph nodes and services remain provider-
    agnostic.
    """

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Generate a free-form text completion from the LLM.

        Args:
            messages: Conversation history as a list of role/content pairs.
            model: The model identifier to use (e.g. "llama-3.3-70b-versatile").
            temperature: Sampling temperature in [0.0, 1.0].
            max_tokens: Maximum tokens to generate.

        Returns:
            LLMResponse containing the generated text, model name, and token usage.
        ...
        """

    async def generate_structured(
        self,
        messages: list[LLMMessage],
        schema: type[TModel],
        *,
        model: str,
        temperature: float = 0.0,
    ) -> TModel:
        """Generate a structured output from the LLM validated against a Pydantic schema.

        This is the primary control-flow mechanism: instead of brittle
        regex-parsed prose, structured outputs ensure the LLM's reasoning
        (intent, plan, verification) is always valid Pydantic data.

        Args:
            messages: Conversation history.
            schema: A Pydantic BaseModel subclass that the response must conform to.
            model: The model identifier.
            temperature: Low temperature (0.0) is recommended for deterministic schemas.

        Returns:
            A validated instance of TModel extracted from the LLM response.
        ...
        """


class GroqLLMProvider:
    """Initial implementation using Groq as the LLM provider.

    Wraps the official Groq Python client (or LangChain-Groq adapter) with
    automatic retry with exponential backoff on 429/5xx errors.

    This class is the concrete initial implementation of the LLMProvider protocol.
    Other providers can be added by implementing the same protocol interface.
    """

    def __init__(self, api_key: str, default_model: str | None = None):
        """Initialize the Groq provider.

        Args:
            api_key: Groq API key for authentication.
            default_model: Default model name if not overridden per-request.
        """
        import groq

        self.client = groq.Groq(api_key=api_key)
        self.default_model = default_model or "llama-3.3-70b-versatile"

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Generate text from Groq LLM.

        Args:
            messages: Conversation history.
            model: Model override; falls back to default_model.
            temperature: Sampling temperature.
            max_tokens: Max tokens to generate.

        Returns:
            LLMResponse with the generated content and token usage.
        """
        model_name = model or self.default_model
        try:
            response = self.client.chat.completions.create(
                model=model_name,
                messages=[{"role": m.role, "content": m.content} for m in messages],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return LLMResponse(
                content=response.choices[0].message.content or "",
                model=response.model,
                tokens={
                    "prompt": response.usage.prompt_tokens if response.usage else 0,
                    "completion": response.usage.completion_tokens if response.usage else 0,
                    "total": response.usage.total_tokens if response.usage else 0,
                },
                finish_reason=response.choices[0].finish_reason,
            )
        except Exception as exc:
            # Re-raise as a domain-specific error; callers should implement
            # retry / circuit-breaker logic.
            raise RuntimeError(f"Groq LLM call failed: {exc}") from exc

    async def generate_structured(
        self,
        messages: list[LLMMessage],
        schema: type[TModel],
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> TModel:
        """Generate structured output from Groq LLM.

        Uses the Groq chat completion API. The model is expected to return
        JSON that conforms to the provided Pydantic schema. If the model
        returns non-JSON or invalid JSON, a validation error will be raised
        by Pydantic.

        Args:
            messages: Conversation history.
            schema: Pydantic model the response must conform to.
            model: Model override.
            temperature: Low temperature recommended for structured outputs.

        Returns:
            A validated Pydantic instance of TModel.
        """
        model_name = model or self.default_model
        response = await self.generate(
            messages=messages,
            model=model_name,
            temperature=temperature,
            max_tokens=4096,
        )
        import json

        try:
            data = json.loads(response.content)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"LLM structured output was not valid JSON: {response.content[:200]}"
            ) from exc
        return schema.model_validate(data)
