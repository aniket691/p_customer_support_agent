"""Analytics KPI correctness and agent-run persistence tests.

These tests deliberately use the real API and workflow through a deterministic
LLM stub, so the numbers asserted here come from persisted rows rather than
mocked service methods.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient

from app.ai.dependencies import get_llm_factory
from app.ai.providers import LLMResponse
from app.ai.schemas import IntentResult, PlanResult, PlanStep, VerificationResult

STAFF_PASSWORD = "StrongPassword123!"
CUSTOMER_PASSWORD = "CustomerPassword123!"


class StubLLM:
    """Deterministic provider that drives the real agent workflow."""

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
            "full_name": "Analytics Owner",
            "organization_name": org_name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _register_customer(client: AsyncClient, *, slug: str, email: str) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/support/{slug}/auth/register",
        json={"email": email, "password": CUSTOMER_PASSWORD, "name": "Portal Customer"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _open_ticket(client: AsyncClient, *, slug: str, token: str) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/support/{slug}/conversations",
        headers={"Authorization": f"Bearer {token}"},
        json={"subject": "Where is my order?"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_overview_uses_real_statuses_and_honors_date_window(client: AsyncClient) -> None:
    staff = await _register_staff(client, email="owner-kpis@acme.io", org_name="KPI Org")
    org_id = staff["organization"]["id"]
    slug = staff["organization"]["slug"]

    customer = await _register_customer(client, slug=slug, email="kpi-customer@example.com")
    customer_headers = _bearer(customer["access_token"])
    staff_headers = _bearer(staff["access_token"])

    resolved_ticket = await _open_ticket(client, slug=slug, token=customer["access_token"])
    escalated_ticket = await _open_ticket(client, slug=slug, token=customer["access_token"])

    resolved = await client.patch(
        f"/api/v1/organizations/{org_id}/conversations/{resolved_ticket['id']}",
        headers=staff_headers,
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200, resolved.text

    escalated = await client.post(
        f"/api/v1/support/{slug}/conversations/{escalated_ticket['id']}/escalate",
        headers=customer_headers,
        json={"reason": "customer_requested"},
    )
    assert escalated.status_code == 200, escalated.text

    overview = await client.get(
        f"/api/v1/organizations/{org_id}/analytics/overview",
        headers=staff_headers,
    )
    assert overview.status_code == 200, overview.text
    payload = overview.json()
    assert payload["total_conversations"] == 2
    assert payload["ai_resolved_count"] == 1
    assert payload["ai_resolution_rate"] == 50.0
    assert payload["escalation_count"] == 1
    assert payload["escalation_rate"] == 50.0

    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    empty = await client.get(
        f"/api/v1/organizations/{org_id}/analytics/overview",
        headers=staff_headers,
        params={"from_date": future},
    )
    assert empty.status_code == 200, empty.text
    assert empty.json()["total_conversations"] == 0
    assert empty.json()["ai_resolution_rate"] == 0.0

    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    stale = await client.get(
        f"/api/v1/organizations/{org_id}/analytics/overview",
        headers=staff_headers,
        params={"to_date": past},
    )
    assert stale.status_code == 200, stale.text
    assert stale.json()["total_conversations"] == 0


async def test_agent_run_is_persisted_and_feeds_performance(client: AsyncClient, app) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    staff = await _register_staff(client, email="owner-runs@acme.io", org_name="Run Org")
    org_id = staff["organization"]["id"]
    slug = staff["organization"]["slug"]
    staff_headers = _bearer(staff["access_token"])

    customer = await _register_customer(client, slug=slug, email="run-customer@example.com")
    created = await client.post(
        f"/api/v1/support/{slug}/conversations",
        headers=_bearer(customer["access_token"]),
        json={"subject": "Where is my order?", "initial_message": "Where is my order?"},
    )
    assert created.status_code == 201, created.text

    performance = await client.get(
        f"/api/v1/organizations/{org_id}/analytics/agent-performance",
        headers=staff_headers,
    )
    assert performance.status_code == 200, performance.text
    payload = performance.json()

    assert sum(payload["runs_by_status"].values()) == 1
    assert payload["top_intents"] == [{"intent": "order_status", "count": 1}]
    assert payload["avg_confidence"] > 0
    assert len(payload["daily_volume"]) == 31
    assert sum(point["count"] for point in payload["daily_volume"]) == 1
    assert payload["tool_success_rate"] == 0.0
