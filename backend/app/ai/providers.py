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
            model: The model identifier to use (e.g. "openai/gpt-oss-120b").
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
    """Groq implementation of the provider-independent LLM interface.

    Uses the official async Groq client so FastAPI's event loop is never
    blocked during inference. Timeouts and retries are bounded in the client
    constructor; callers still receive a clear RuntimeError on failure.
    """

    def __init__(
        self,
        api_key: str,
        default_model: str | None = None,
        ca_bundle: str | None = None,
    ):
        """Initialize the Groq provider.

        Args:
            api_key: Groq API key for authentication.
            default_model: Default model name if not overridden per-request.
            ca_bundle: Optional path to a PEM CA bundle. Use this in
                environments with TLS inspection so the interceptor's root is
                trusted explicitly; certificate verification stays enabled.
        """
        from groq import AsyncGroq

        if not api_key or not api_key.strip():
            raise ValueError("Groq API key is required")

        http_client = None
        if ca_bundle:
            import httpx

            http_client = httpx.AsyncClient(verify=ca_bundle, timeout=45.0)

        self.client = AsyncGroq(
            api_key=api_key.strip(),
            timeout=45.0,
            max_retries=2,
            http_client=http_client,
        )
        self.default_model = default_model or "openai/gpt-oss-120b"

    @staticmethod
    def _serialize_messages(
        messages: list[LLMMessage] | list[dict[str, str]],
    ) -> list[dict[str, str]]:
        """Normalize LLMMessage models or role/content dicts into Groq's format."""
        serialized: list[dict[str, str]] = []
        for message in messages:
            if isinstance(message, LLMMessage):
                serialized.append({"role": message.role, "content": message.content})
            elif isinstance(message, dict):
                serialized.append(
                    {"role": str(message["role"]), "content": str(message["content"])}
                )
            else:
                raise TypeError("messages must contain LLMMessage instances or role/content dicts")
        return serialized

    async def generate(
        self,
        messages: list[LLMMessage] | list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Generate text from Groq without blocking the event loop."""
        model_name = model or self.default_model
        try:
            response = await self.client.chat.completions.create(
                model=model_name,
                messages=self._serialize_messages(messages),
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as exc:
            raise RuntimeError(f"Groq LLM call failed: {exc}") from exc

        choice = response.choices[0]
        usage = response.usage
        return LLMResponse(
            content=choice.message.content or "",
            model=response.model,
            tokens={
                "prompt": usage.prompt_tokens if usage else 0,
                "completion": usage.completion_tokens if usage else 0,
                "total": usage.total_tokens if usage else 0,
            },
            finish_reason=choice.finish_reason,
        )

    async def generate_structured(
        self,
        messages: list[LLMMessage] | list[dict[str, str]],
        schema: type[TModel],
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> TModel:
        """Generate JSON validated against a Pydantic schema.

        Groq's JSON mode constrains the response to valid JSON; the schema is
        also injected into the prompt because JSON mode alone does not tell the
        model which keys to emit. Pydantic then validates shape and types.
        Invalid JSON or schema mismatches surface as explicit errors instead of
        silently degrading into prose.
        """
        import json

        model_name = model or self.default_model
        serialized = self._serialize_messages(messages)
        if schema is not dict:
            schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
            instruction = (
                "Respond with a single JSON object that conforms to the JSON Schema "
                "below. Return JSON only: no markdown, no code fences, no prose. "
                "Include every required property and use exactly the property names "
                f"defined by the schema.\nJSON Schema:\n{schema_json}"
            )
            if serialized and serialized[0]["role"] == "system":
                serialized[0] = {
                    "role": "system",
                    "content": f"{serialized[0]['content']}\n\n{instruction}",
                }
            else:
                serialized.insert(0, {"role": "system", "content": instruction})
        try:
            response = await self.client.chat.completions.create(
                model=model_name,
                messages=serialized,
                temperature=temperature,
                max_tokens=4096,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            raise RuntimeError(f"Groq structured LLM call failed: {exc}") from exc

        content = response.choices[0].message.content or ""
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"LLM structured output was not valid JSON: {content[:200]}") from exc

        if schema is dict:
            return data  # type: ignore[return-value]

        return schema.model_validate(data)
