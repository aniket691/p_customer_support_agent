"""Staff escalation lifecycle and analytics endpoint coverage."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

STAFF_PASSWORD = "StrongPassword123!"
CUSTOMER_PASSWORD = "CustomerPassword123!"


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


async def _register_customer(client: AsyncClient, *, slug: str, email: str) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/support/{slug}/auth/register",
        json={"email": email, "password": CUSTOMER_PASSWORD, "name": "Portal Customer"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_staff_escalation_lifecycle_and_tenant_isolation(client: AsyncClient) -> None:
    staff = await _register_staff(client, email="staff-esc-life@acme.io", org_name="Esc Lifecycle")
    org_id = staff["organization"]["id"]
    slug = staff["organization"]["slug"]
    staff_token = staff["access_token"]

    customer = await _register_customer(client, slug=slug, email="esc-life@example.com")
    ticket = await client.post(
        f"/api/v1/support/{slug}/conversations",
        headers=_bearer(customer["access_token"]),
        json={"subject": "Need a human"},
    )
    assert ticket.status_code == 201, ticket.text
    conversation_id = ticket.json()["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/escalations",
        headers=_bearer(staff_token),
        json={"conversation_id": conversation_id, "reason": "staff_requested"},
    )
    assert created.status_code == 201, created.text
    escalation_id = created.json()["id"]
    assert created.json()["status"] == "open"

    listed = await client.get(
        f"/api/v1/organizations/{org_id}/escalations",
        headers=_bearer(staff_token),
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()] == [escalation_id]

    fetched = await client.get(
        f"/api/v1/organizations/{org_id}/escalations/{escalation_id}",
        headers=_bearer(staff_token),
    )
    assert fetched.status_code == 200, fetched.text

    assigned = await client.post(
        f"/api/v1/organizations/{org_id}/escalations/{escalation_id}/assign",
        headers=_bearer(staff_token),
        json={"assigned_to": staff["user"]["id"]},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "assigned"
    assert assigned.json()["assigned_to"] == staff["user"]["id"]

    resolved = await client.post(
        f"/api/v1/organizations/{org_id}/escalations/{escalation_id}/resolve",
        headers=_bearer(staff_token),
        json={"resolution_notes": "Answered by email"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"

    # A second tenant must never be able to read the first tenant's escalation.
    other = await _register_staff(client, email="staff-esc-other@beta.io", org_name="Esc Other")
    cross = await client.get(
        f"/api/v1/organizations/{other['organization']['id']}/escalations/{escalation_id}",
        headers=_bearer(other["access_token"]),
    )
    assert cross.status_code == 404, cross.text


async def test_admin_analytics_and_audit_logs_are_tenant_scoped(client: AsyncClient) -> None:
    staff = await _register_staff(client, email="staff-analytics@acme.io", org_name="Analytics Org")
    org_id = staff["organization"]["id"]
    token = staff["access_token"]

    overview = await client.get(
        f"/api/v1/organizations/{org_id}/analytics/overview",
        headers=_bearer(token),
    )
    assert overview.status_code == 200, overview.text
    payload = overview.json()
    for key in (
        "total_conversations",
        "ai_resolution_rate",
        "escalation_rate",
        "pending_approvals",
    ):
        assert key in payload

    performance = await client.get(
        f"/api/v1/organizations/{org_id}/analytics/agent-performance",
        headers=_bearer(token),
    )
    assert performance.status_code == 200, performance.text

    logs = await client.get(
        f"/api/v1/organizations/{org_id}/audit-logs?limit=10",
        headers=_bearer(token),
    )
    assert logs.status_code == 200, logs.text

    other = await _register_staff(client, email="staff-analytics-b@beta.io", org_name="Analytics B")
    forbidden = await client.get(
        f"/api/v1/organizations/{other['organization']['id']}/analytics/overview",
        headers=_bearer(token),
    )
    assert forbidden.status_code == 403, forbidden.text
