"""Form autofill profile CRUD and tenant-scoped suggestion tests."""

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
            "full_name": "Autofill Owner",
            "organization_name": org_name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _register_customer(client: AsyncClient, *, slug: str, email: str) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/support/{slug}/auth/register",
        json={"email": email, "password": CUSTOMER_PASSWORD, "name": "Cara Customer"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_form_profile_crud_and_suggestions(client: AsyncClient) -> None:
    staff = await _register_staff(client, email="autofill-owner@acme.io", org_name="Autofill Org")
    org_id = staff["organization"]["id"]
    slug = staff["organization"]["slug"]
    staff_token = staff["access_token"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/form-profiles",
        headers=_bearer(staff_token),
        json={
            "name": "CRM ticket form",
            "domain": "https://CRM.Example.com/leads?x=1",
            "field_mappings": {
                "subject_line": "ticket.subject",
                "contact_email": "customer.email",
                "fixed_value": "literal:Website",
            },
        },
    )
    assert created.status_code == 201, created.text
    profile = created.json()
    profile_id = profile["id"]
    assert profile["domain"] == "crm.example.com"

    duplicate = await client.post(
        f"/api/v1/organizations/{org_id}/form-profiles",
        headers=_bearer(staff_token),
        json={"name": "Duplicate", "domain": "crm.example.com"},
    )
    assert duplicate.status_code == 409, duplicate.text

    invalid_token = await client.post(
        f"/api/v1/organizations/{org_id}/form-profiles",
        headers=_bearer(staff_token),
        json={
            "name": "Broken",
            "domain": "broken.example.com",
            "field_mappings": {"email": "customer.emial"},
        },
    )
    assert invalid_token.status_code == 422, invalid_token.text

    listed = await client.get(
        f"/api/v1/organizations/{org_id}/form-profiles",
        headers=_bearer(staff_token),
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()] == [profile_id]

    customer = await _register_customer(client, slug=slug, email="cara@example.com")
    ticket = await client.post(
        f"/api/v1/support/{slug}/conversations",
        headers=_bearer(customer["access_token"]),
        json={"subject": "Refund for order 123"},
    )
    assert ticket.status_code == 201, ticket.text
    conversation_id = ticket.json()["id"]

    suggested = await client.post(
        f"/api/v1/organizations/{org_id}/autofill/suggest",
        headers=_bearer(staff_token),
        json={
            "domain": "crm.example.com",
            "conversation_id": conversation_id,
            "fields": [
                {"key": "email", "name": "email", "field_type": "email"},
                {"key": "subject_line", "name": "subject_line"},
                {"key": "contact_email", "name": "contact_email"},
                {"key": "fixed_value", "name": "fixed_value"},
                {"key": "password", "name": "password", "field_type": "password"},
                {"key": "cc-number", "name": "cc-number", "field_type": "text"},
                {"key": "unknown_field", "name": "favorite_color"},
            ],
        },
    )
    assert suggested.status_code == 200, suggested.text
    payload = suggested.json()
    assert payload["profile_id"] == profile_id

    values = {row["key"]: row for row in payload["suggestions"]}
    assert values["email"]["value"] == "cara@example.com"
    assert values["subject_line"]["value"] == "Refund for order 123"
    assert values["contact_email"]["value"] == "cara@example.com"
    assert values["fixed_value"]["value"] == "Website"
    # Sensitive controls are never suggested and are not advertised as unmapped.
    assert "password" not in values
    assert "cc-number" not in values
    assert "password" not in payload["unmapped"]
    assert "cc-number" not in payload["unmapped"]
    assert "unknown_field" in payload["unmapped"]

    updated = await client.patch(
        f"/api/v1/organizations/{org_id}/form-profiles/{profile_id}",
        headers=_bearer(staff_token),
        json={"is_active": False},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["is_active"] is False

    inactive = await client.post(
        f"/api/v1/organizations/{org_id}/autofill/suggest",
        headers=_bearer(staff_token),
        json={
            "domain": "crm.example.com",
            "fields": [{"key": "fixed_value", "name": "fixed_value"}],
        },
    )
    assert inactive.status_code == 200, inactive.text
    assert inactive.json()["profile_id"] is None
    assert inactive.json()["suggestions"] == []

    deleted = await client.delete(
        f"/api/v1/organizations/{org_id}/form-profiles/{profile_id}",
        headers=_bearer(staff_token),
    )
    assert deleted.status_code == 204, deleted.text


async def test_form_profiles_are_tenant_scoped(client: AsyncClient) -> None:
    tenant_a = await _register_staff(client, email="autofill-a@acme.io", org_name="Autofill A")
    tenant_b = await _register_staff(client, email="autofill-b@beta.io", org_name="Autofill B")
    org_a = tenant_a["organization"]["id"]
    org_b = tenant_b["organization"]["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_a}/form-profiles",
        headers=_bearer(tenant_a["access_token"]),
        json={"name": "A profile", "domain": "a.example.com"},
    )
    assert created.status_code == 201, created.text
    profile_id = created.json()["id"]

    cross_read = await client.get(
        f"/api/v1/organizations/{org_b}/form-profiles/{profile_id}",
        headers=_bearer(tenant_b["access_token"]),
    )
    assert cross_read.status_code == 404, cross_read.text

    customer = await _register_customer(
        client, slug=tenant_a["organization"]["slug"], email="tenant-a@example.com"
    )
    ticket = await client.post(
        f"/api/v1/support/{tenant_a['organization']['slug']}/conversations",
        headers=_bearer(customer["access_token"]),
        json={"subject": "Tenant A only"},
    )
    assert ticket.status_code == 201, ticket.text

    cross_suggest = await client.post(
        f"/api/v1/organizations/{org_b}/autofill/suggest",
        headers=_bearer(tenant_b["access_token"]),
        json={
            "domain": "a.example.com",
            "conversation_id": ticket.json()["id"],
            "fields": [{"key": "email", "name": "email", "field_type": "email"}],
        },
    )
    assert cross_suggest.status_code == 404, cross_suggest.text
