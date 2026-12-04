"""End-to-end tests for the M2b portal conversation flow.

The Groq provider is replaced through the ``get_llm_factory`` dependency, so
these tests exercise the real API, real database writes, and the real
LangGraph workflow without any network calls.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.ai.dependencies import get_llm_factory
from app.ai.providers import LLMResponse
from app.ai.schemas import IntentResult, PlanResult, PlanStep, VerificationResult

STRONG_PASSWORD = "StrongPassword123!"


class StubLLM:
    """Deterministic provider used to drive the agent workflow in tests."""

    def __init__(self, *, needs_human: bool = False, resolved: bool = True) -> None:
        self.needs_human = needs_human
        self.resolved = resolved

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        return LLMResponse(content="Your order is on the way.", model=model or "stub")

    async def generate_structured(
        self,
        messages: list[dict[str, str]],
        schema: type,
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ):
        if schema is IntentResult:
            return IntentResult(
                intent="order_status",
                goal="Find out where the order is",
                needs_human=self.needs_human,
                confidence=0.9,
            )
        if schema is PlanResult:
            return PlanResult(
                steps=[PlanStep(action="respond", description="Answer the customer")],
                needs_retrieval=False,
            )
        if schema is VerificationResult:
            return VerificationResult(
                passed=True,
                resolved=self.resolved,
                confidence=0.9,
                issues=[],
            )
        raise TypeError(f"Unsupported schema: {schema!r}")


async def _register(client: AsyncClient, *, email: str, full_name: str, org_name: str) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PASSWORD,
            "full_name": full_name,
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


async def _start_conversation(client: AsyncClient, slug: str, headers: dict) -> dict:
    res = await client.post(
        f"/api/v1/portal/{slug}/conversations",
        headers=headers,
        json={"subject": "Where is my order?"},
    )
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.asyncio
async def test_portal_turn_persists_messages_and_resolves(client: AsyncClient, app) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    account = await _register(
        client, email="customer@acme.io", full_name="Cara Customer", org_name="Acme Support"
    )
    slug = account["organization"]["slug"]
    org_id = account["organization"]["id"]
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    conversation = await _start_conversation(client, slug, headers)
    conv_id = conversation["id"]
    assert conversation["status"] == "open"

    turn = await client.post(
        f"/api/v1/portal/{slug}/conversations/{conv_id}/messages",
        headers=headers,
        json={"content": "Where is my order?"},
    )
    assert turn.status_code == 201, turn.text
    payload = turn.json()
    assert payload["customer_message"]["sender_type"] == "customer"
    assert payload["customer_message"]["content"] == "Where is my order?"
    assert payload["ai_message"]["sender_type"] == "ai"
    assert "couldn’t find enough information" in payload["ai_message"]["content"]
    assert payload["agent_run"]["intent"] == "order_status"
    assert payload["agent_run"]["conversation_status"] == "ai_handling"

    detail = await client.get(f"/api/v1/portal/{slug}/conversations/{conv_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["conversation"]["status"] == "ai_handling"
    assert [m["sender_type"] for m in body["messages"]] == ["customer", "ai"]

    listed = await client.get(f"/api/v1/portal/{slug}/conversations", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == conv_id

    admin_list = await client.get(f"/api/v1/organizations/{org_id}/conversations", headers=headers)
    assert admin_list.status_code == 200, admin_list.text
    assert admin_list.json()["total"] == 1

    admin_messages = await client.get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        headers=headers,
    )
    assert admin_messages.status_code == 200, admin_messages.text
    assert len(admin_messages.json()) == 2

    feedback = await client.post(
        f"/api/v1/portal/{slug}/conversations/{conv_id}/feedback",
        headers=headers,
        json={"rating": 5, "resolved_issue": True, "comment": "Fast help"},
    )
    assert feedback.status_code == 201, feedback.text
    assert feedback.json()["rating"] == 5


@pytest.mark.asyncio
async def test_portal_is_tenant_isolated(client: AsyncClient, app) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    tenant_a = await _register(client, email="a@acme.io", full_name="Alice", org_name="Tenant A")
    tenant_b = await _register(client, email="b@beta.io", full_name="Bob", org_name="Tenant B")
    slug_a = tenant_a["organization"]["slug"]
    slug_b = tenant_b["organization"]["slug"]
    headers_a = {"Authorization": f"Bearer {tenant_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {tenant_b['access_token']}"}

    conversation = await _start_conversation(client, slug_a, headers_a)
    conv_a = conversation["id"]

    # Bob cannot list or read Tenant A's portal data by slug.
    assert (
        await client.get(f"/api/v1/portal/{slug_a}/conversations", headers=headers_b)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/portal/{slug_a}/conversations/{conv_a}", headers=headers_b)
    ).status_code == 403

    # Under his own org slug, Alice's conversation id does not exist.
    assert (
        await client.get(f"/api/v1/portal/{slug_b}/conversations/{conv_a}", headers=headers_b)
    ).status_code == 404


@pytest.mark.asyncio
async def test_escalation_marks_conversation(client: AsyncClient, app) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    account = await _register(client, email="esc@acme.io", full_name="Eve", org_name="Escalate Org")
    slug = account["organization"]["slug"]
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    conversation = await _start_conversation(client, slug, headers)
    conv_id = conversation["id"]

    escalated = await client.post(
        f"/api/v1/portal/{slug}/conversations/{conv_id}/escalate",
        headers=headers,
        json={"reason": "customer_requested", "reason_detail": "Need a human"},
    )
    assert escalated.status_code == 200, escalated.text
    assert escalated.json()["status"] == "open"

    detail = await client.get(f"/api/v1/portal/{slug}/conversations/{conv_id}", headers=headers)
    assert detail.json()["conversation"]["status"] == "escalated"


@pytest.mark.asyncio
async def test_agent_failure_keeps_customer_message(client: AsyncClient, app) -> None:
    def broken_factory():
        raise RuntimeError("GROQ_API_KEY is not set")

    app.dependency_overrides[get_llm_factory] = lambda: broken_factory

    account = await _register(client, email="fail@acme.io", full_name="Fay", org_name="Failure Org")
    slug = account["organization"]["slug"]
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    conversation = await _start_conversation(client, slug, headers)
    conv_id = conversation["id"]

    turn = await client.post(
        f"/api/v1/portal/{slug}/conversations/{conv_id}/messages",
        headers=headers,
        json={"content": "Please help"},
    )
    assert turn.status_code == 502, turn.text
    assert turn.json()["error"]["code"] == "AGENT_TURN_FAILED"

    detail = await client.get(f"/api/v1/portal/{slug}/conversations/{conv_id}", headers=headers)
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert len(messages) == 1
    assert messages[0]["content"] == "Please help"
