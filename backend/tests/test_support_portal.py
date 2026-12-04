"""Consumer portal and staff inbox tests.

These exercise the real API and database with a deterministic LLM stub, so no
network calls are made. Key guarantees under test:

- customer JWTs are tenant-scoped and cannot be used on staff endpoints
- staff JWTs cannot be used on the consumer portal
- one customer can never read another customer's ticket
- escalation pauses the AI so a human can reply without the bot talking over them
- staff replies and status changes are visible to the customer
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from app.ai.dependencies import get_llm_factory
from app.ai.providers import LLMResponse
from app.ai.schemas import IntentResult, PlanResult, PlanStep, VerificationResult

STAFF_PASSWORD = "StrongPassword123!"
CUSTOMER_PASSWORD = "CustomerPassword123!"


class StubLLM:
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
                goal="Find the order",
                needs_human=False,
                confidence=0.9,
            )
        if schema is PlanResult:
            return PlanResult(
                steps=[PlanStep(action="respond", description="Answer the customer")],
                needs_retrieval=False,
            )
        if schema is VerificationResult:
            return VerificationResult(passed=True, resolved=True, confidence=0.9, issues=[])
        raise TypeError(f"Unsupported schema: {schema!r}")


async def _register_staff(client: AsyncClient, *, email: str, org_name: str) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STAFF_PASSWORD,
            "full_name": "Staff Owner",
            "organization_name": org_name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _register_customer(
    client: AsyncClient, *, slug: str, email: str, name: str = "Cara Customer"
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/support/{slug}/auth/register",
        json={"email": email, "password": CUSTOMER_PASSWORD, "name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_ticket(client: AsyncClient, *, slug: str, token: str, subject: str) -> dict:
    response = await client.post(
        f"/api/v1/support/{slug}/conversations",
        headers=_bearer(token),
        json={"subject": subject},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_customer_auth_and_token_separation(client: AsyncClient) -> None:
    staff = await _register_staff(client, email="staff-auth@acme.io", org_name="Auth Org")
    slug = staff["organization"]["slug"]
    staff_token = staff["access_token"]

    org_info = await client.get(f"/api/v1/support/{slug}")
    assert org_info.status_code == 200, org_info.text
    assert org_info.json() == {"name": "Auth Org", "slug": slug}

    customer = await _register_customer(client, slug=slug, email="cara@example.com")
    customer_token = customer["access_token"]
    assert customer["customer"]["email"] == "cara@example.com"
    assert customer["token_type"] == "bearer"

    duplicate = await client.post(
        f"/api/v1/support/{slug}/auth/register",
        json={
            "email": "cara@example.com",
            "password": CUSTOMER_PASSWORD,
            "name": "Cara Again",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    wrong = await client.post(
        f"/api/v1/support/{slug}/auth/login",
        json={"email": "cara@example.com", "password": "WrongPassword123!"},
    )
    assert wrong.status_code == 401

    login = await client.post(
        f"/api/v1/support/{slug}/auth/login",
        json={"email": "cara@example.com", "password": CUSTOMER_PASSWORD},
    )
    assert login.status_code == 200, login.text
    assert login.json()["customer"]["name"] == "Cara Customer"

    me = await client.get(f"/api/v1/support/{slug}/auth/me", headers=_bearer(customer_token))
    assert me.status_code == 200, me.text
    assert me.json()["organization_slug"] == slug

    # Tokens are not interchangeable between staff and consumer surfaces.
    assert (await client.get("/api/v1/auth/me", headers=_bearer(customer_token))).status_code == 401
    assert (
        await client.get(f"/api/v1/support/{slug}/auth/me", headers=_bearer(staff_token))
    ).status_code == 401

    other = await _register_staff(client, email="staff-other@beta.io", org_name="Other Org")
    cross_org = await client.get(
        f"/api/v1/support/{other['organization']['slug']}/auth/me",
        headers=_bearer(customer_token),
    )
    assert cross_org.status_code == 401


@pytest.mark.asyncio
async def test_ticket_flow_and_customer_isolation(client: AsyncClient, app) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    tenant_a = await _register_staff(client, email="staff-a@acme.io", org_name="Tenant A")
    tenant_b = await _register_staff(client, email="staff-b@beta.io", org_name="Tenant B")
    slug_a = tenant_a["organization"]["slug"]
    slug_b = tenant_b["organization"]["slug"]

    # The same email can be a customer of two different organizations.
    customer_a = await _register_customer(client, slug=slug_a, email="shared@example.com")
    customer_b = await _register_customer(client, slug=slug_b, email="shared@example.com")

    ticket = await _create_ticket(
        client, slug=slug_a, token=customer_a["access_token"], subject="Where is my order?"
    )
    assert ticket["status"] == "open"
    assert ticket["ticket_ref"].startswith("TCK-")

    turn = await client.post(
        f"/api/v1/support/{slug_a}/conversations/{ticket['id']}/messages",
        headers=_bearer(customer_a["access_token"]),
        json={"content": "Where is my order?"},
    )
    assert turn.status_code == 201, turn.text
    payload = turn.json()
    assert payload["ai_message"]["sender_type"] == "ai"
    assert payload["agent_run"]["intent"] == "order_status"
    assert payload["ai_paused"] is False

    # Customer B is valid for Tenant B, but Tenant A's ticket is invisible.
    cross = await client.get(
        f"/api/v1/support/{slug_b}/conversations/{ticket['id']}",
        headers=_bearer(customer_b["access_token"]),
    )
    assert cross.status_code == 404

    # A customer from Tenant A cannot use their token on Tenant B's portal.
    wrong_portal = await client.get(
        f"/api/v1/support/{slug_b}/conversations",
        headers=_bearer(customer_a["access_token"]),
    )
    assert wrong_portal.status_code == 401

    inbox = await client.get(
        f"/api/v1/organizations/{tenant_a['organization']['id']}/conversations",
        headers=_bearer(tenant_a["access_token"]),
    )
    assert inbox.status_code == 200, inbox.text
    items = inbox.json()["items"]
    assert len(items) == 1
    assert items[0]["ticket_ref"] == ticket["ticket_ref"]
    assert items[0]["customer_email"] == "shared@example.com"

    # The preview must reflect the newest message in the thread (the AI reply),
    # not the customer's opening message.
    thread = await client.get(
        f"/api/v1/support/{slug_a}/conversations/{ticket['id']}",
        headers=_bearer(customer_a["access_token"]),
    )
    assert thread.status_code == 200, thread.text
    latest = thread.json()["conversation"]
    assert items[0]["last_message_at"] == latest["last_message_at"]
    assert (
        items[0]["last_message_preview"]
        == " ".join(thread.json()["messages"][-1]["content"].split())[:140]
    )
    assert items[0]["last_message_preview"] != "Where is my order?"


@pytest.mark.asyncio
async def test_new_ticket_with_initial_message_runs_agent(client: AsyncClient, app) -> None:
    """A ticket opened with a question must get an AI reply immediately."""
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    staff = await _register_staff(
        client, email="staff-first-turn@acme.io", org_name="First Turn Org"
    )
    slug = staff["organization"]["slug"]
    customer = await _register_customer(client, slug=slug, email="first-turn@example.com")

    created = await client.post(
        f"/api/v1/support/{slug}/conversations",
        headers=_bearer(customer["access_token"]),
        json={
            "subject": "Where is my order?",
            "initial_message": "Where is my order?",
        },
    )
    assert created.status_code == 201, created.text
    ticket = created.json()
    # The agent ran during creation, so the returned ticket already moved past
    # the untouched "open" state instead of waiting for a second message.
    assert ticket["status"] != "open"

    detail = await client.get(
        f"/api/v1/support/{slug}/conversations/{ticket['id']}",
        headers=_bearer(customer["access_token"]),
    )
    assert detail.status_code == 200, detail.text
    messages = detail.json()["messages"]
    assert [m["sender_type"] for m in messages] == ["customer", "ai"]
    assert messages[-1]["content"].strip()


@pytest.mark.asyncio
async def test_same_org_customers_cannot_read_each_others_tickets(
    client: AsyncClient,
) -> None:
    staff = await _register_staff(client, email="staff-iso@acme.io", org_name="Iso Org")
    slug = staff["organization"]["slug"]

    first = await _register_customer(client, slug=slug, email="first@example.com", name="First")
    second = await _register_customer(client, slug=slug, email="second@example.com", name="Second")
    ticket = await _create_ticket(
        client, slug=slug, token=first["access_token"], subject="Private issue"
    )

    assert (
        await client.get(
            f"/api/v1/support/{slug}/conversations/{ticket['id']}",
            headers=_bearer(second["access_token"]),
        )
    ).status_code == 404

    listed = await client.get(
        f"/api/v1/support/{slug}/conversations",
        headers=_bearer(second["access_token"]),
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


@pytest.mark.asyncio
async def test_escalation_pauses_ai_and_staff_reply_reaches_customer(
    client: AsyncClient, app
) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    staff = await _register_staff(client, email="staff-esc@acme.io", org_name="Escalation Org")
    org_id = staff["organization"]["id"]
    slug = staff["organization"]["slug"]
    staff_token = staff["access_token"]

    customer = await _register_customer(client, slug=slug, email="esc@example.com")
    customer_token = customer["access_token"]
    ticket = await _create_ticket(client, slug=slug, token=customer_token, subject="Refund")
    conv_id = ticket["id"]

    first = await client.post(
        f"/api/v1/support/{slug}/conversations/{conv_id}/messages",
        headers=_bearer(customer_token),
        json={"content": "I need a refund"},
    )
    assert first.status_code == 201, first.text
    assert first.json()["ai_paused"] is False

    escalated = await client.post(
        f"/api/v1/support/{slug}/conversations/{conv_id}/escalate",
        headers=_bearer(customer_token),
        json={"reason": "customer_requested", "reason_detail": "Need a human"},
    )
    assert escalated.status_code == 200, escalated.text

    detail = await client.get(
        f"/api/v1/support/{slug}/conversations/{conv_id}",
        headers=_bearer(customer_token),
    )
    assert detail.json()["conversation"]["status"] == "escalated"

    paused = await client.post(
        f"/api/v1/support/{slug}/conversations/{conv_id}/messages",
        headers=_bearer(customer_token),
        json={"content": "Any update?"},
    )
    assert paused.status_code == 201, paused.text
    assert paused.json()["ai_paused"] is True
    assert paused.json()["ai_message"] is None
    assert paused.json()["agent_run"] is None

    inbox = await client.get(
        f"/api/v1/organizations/{org_id}/conversations",
        headers=_bearer(staff_token),
        params={"status": "escalated"},
    )
    assert inbox.status_code == 200, inbox.text
    assert inbox.json()["total"] == 1

    reply = await client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        headers=_bearer(staff_token),
        json={"content": "I can help with that refund."},
    )
    assert reply.status_code == 201, reply.text
    assert reply.json()["sender_type"] == "human_agent"

    admin_detail = await client.get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}",
        headers=_bearer(staff_token),
    )
    assert admin_detail.status_code == 200, admin_detail.text
    admin_conversation = admin_detail.json()["conversation"]
    assert admin_conversation["assigned_user_id"] == staff["user"]["id"]
    assert admin_conversation["status"] == "escalated"
    assert admin_conversation["customer_email"] == "esc@example.com"

    resolved = await client.patch(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}",
        headers=_bearer(staff_token),
        json={"status": "resolved", "priority": "high"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["conversation"]["status"] == "resolved"
    assert resolved.json()["conversation"]["priority"] == "high"

    customer_detail = await client.get(
        f"/api/v1/support/{slug}/conversations/{conv_id}",
        headers=_bearer(customer_token),
    )
    body = customer_detail.json()
    assert body["conversation"]["status"] == "resolved"
    assert [m["sender_type"] for m in body["messages"]][-1] == "human_agent"

    feedback = await client.post(
        f"/api/v1/support/{slug}/conversations/{conv_id}/feedback",
        headers=_bearer(customer_token),
        json={"rating": 5, "resolved_issue": True, "comment": "Human help was great"},
    )
    assert feedback.status_code == 201, feedback.text


@pytest.mark.asyncio
async def test_staff_assignee_must_belong_to_org(client: AsyncClient) -> None:
    tenant_a = await _register_staff(client, email="assign-a@acme.io", org_name="Assign A")
    tenant_b = await _register_staff(client, email="assign-b@beta.io", org_name="Assign B")
    slug = tenant_a["organization"]["slug"]
    org_id = tenant_a["organization"]["id"]
    customer = await _register_customer(client, slug=slug, email="assign@example.com")
    ticket = await _create_ticket(
        client, slug=slug, token=customer["access_token"], subject="Assign me"
    )

    invalid = await client.patch(
        f"/api/v1/organizations/{org_id}/conversations/{ticket['id']}",
        headers=_bearer(tenant_a["access_token"]),
        json={"assigned_user_id": tenant_b["user"]["id"]},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_ASSIGNEE"
