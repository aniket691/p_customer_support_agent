"""Provider tests that do not hit the network.

The workflow tests use a stub provider, so they cannot catch a regression where
the real Groq provider forgets to tell the model which JSON keys to emit. These
tests exercise that serialization with a fake Groq client.
"""

from __future__ import annotations

import json
from typing import Any

from app.ai.providers import GroqLLMProvider, LLMMessage
from app.ai.schemas import IntentResult


class _FakeMessage:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeChoice:
    def __init__(self, content: str, finish_reason: str = "stop") -> None:
        self.message = _FakeMessage(content)
        self.finish_reason = finish_reason


class _FakeUsage:
    prompt_tokens = 10
    completion_tokens = 5
    total_tokens = 15


class _FakeResponse:
    def __init__(self, content: str) -> None:
        self.choices = [_FakeChoice(content)]
        self.model = "fake-model"
        self.usage = _FakeUsage()


class _FakeCompletions:
    def __init__(self, response: _FakeResponse) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> _FakeResponse:
        self.calls.append(kwargs)
        return self.response


class _FakeChat:
    def __init__(self, response: _FakeResponse) -> None:
        self.completions = _FakeCompletions(response)


class _FakeGroqClient:
    def __init__(self, response: _FakeResponse) -> None:
        self.chat = _FakeChat(response)


def _provider_with(response: _FakeResponse) -> tuple[GroqLLMProvider, _FakeGroqClient]:
    provider = GroqLLMProvider(api_key="test-key")
    client = _FakeGroqClient(response)
    provider.client = client  # type: ignore[assignment]
    return provider, client


def _intent_json() -> str:
    return json.dumps(
        {
            "intent": "refund",
            "goal": "get a refund",
            "needs_human": False,
            "confidence": 0.9,
        }
    )


async def test_generate_structured_injects_schema_into_system_prompt() -> None:
    provider, client = _provider_with(_FakeResponse(_intent_json()))

    result = await provider.generate_structured(
        [
            LLMMessage(role="system", content="Analyse the request. Return JSON only."),
            LLMMessage(role="user", content="I want a refund."),
        ],
        IntentResult,
        model="test-model",
    )

    assert result.intent == "refund"
    call = client.chat.completions.calls[0]
    assert call["response_format"] == {"type": "json_object"}
    system = call["messages"][0]
    assert system["role"] == "system"
    assert "JSON Schema" in system["content"]
    for key in ("intent", "goal", "needs_human", "confidence"):
        assert f'"{key}"' in system["content"]


async def test_generate_structured_inserts_system_message_when_missing() -> None:
    provider, client = _provider_with(_FakeResponse(_intent_json()))

    await provider.generate_structured(
        [LLMMessage(role="user", content="I want a refund.")],
        IntentResult,
        model="test-model",
    )

    messages = client.chat.completions.calls[0]["messages"]
    assert messages[0]["role"] == "system"
    assert "JSON Schema" in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "I want a refund."}


async def test_generate_returns_text_without_schema_injection() -> None:
    provider, client = _provider_with(_FakeResponse("hello"))

    result = await provider.generate(
        [LLMMessage(role="user", content="hi")],
        model="test-model",
    )

    assert result.content == "hello"
    call = client.chat.completions.calls[0]
    assert call["messages"] == [{"role": "user", "content": "hi"}]
    assert "response_format" not in call
