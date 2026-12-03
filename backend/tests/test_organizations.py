from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog

STRONG_PASSWORD = "StrongPassword123!"


async def _register_user(
    client: AsyncClient, *, email: str, full_name: str, org_name: str
) -> dict[str, object]:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PASSWORD,
            "full_name": full_name,
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201
    return res.json()  # type: ignore[no-any-return]


@pytest.mark.asyncio
async def test_cross_tenant_isolation_returns_403(client: AsyncClient) -> None:
    tenant_a = await _register_user(
        client, email="a@acme.io", full_name="Alice A", org_name="Tenant A"
    )
    tenant_b = await _register_user(
        client, email="b@beta.io", full_name="Bob B", org_name="Tenant B"
    )
    org_a_id = tenant_a["organization"]["id"]  # type: ignore[index]
    token_b = tenant_b["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    for method, path in [
        ("get", f"/api/v1/organizations/{org_a_id}"),
        ("patch", f"/api/v1/organizations/{org_a_id}"),
        ("get", f"/api/v1/organizations/{org_a_id}/members"),
        ("post", f"/api/v1/organizations/{org_a_id}/members"),
    ]:
        kwargs = {"json": {"name": "Hacked"}} if method == "patch" else {}
        if method == "post":
            kwargs = {"json": {"email": "b@beta.io", "role": "admin"}}
        res = await getattr(client, method)(path, headers=headers_b, **kwargs)
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_rbac_matrix_for_all_roles(client: AsyncClient, db_session: AsyncSession) -> None:
    owner = await _register_user(
        client, email="owner@org.io", full_name="Owner", org_name="RBAC Org"
    )
    admin_user = await _register_user(
        client, email="admin@org.io", full_name="Admin", org_name="Admin Personal"
    )
    agent_user = await _register_user(
        client, email="agent@org.io", full_name="Agent", org_name="Agent Personal"
    )
    viewer_user = await _register_user(
        client, email="viewer@org.io", full_name="Viewer", org_name="Viewer Personal"
    )

    org_id = owner["organization"]["id"]  # type: ignore[index]
    owner_headers = {"Authorization": f"Bearer {owner['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin_user['access_token']}"}
    agent_headers = {"Authorization": f"Bearer {agent_user['access_token']}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_user['access_token']}"}

    # Owner adds admin, agent, viewer
    add_admin = await client.post(
        f"/api/v1/organizations/{org_id}/members",
        headers=owner_headers,
        json={"email": "admin@org.io", "role": "admin"},
    )
    assert add_admin.status_code == 201
    admin_member_id = add_admin.json()["id"]

    add_agent = await client.post(
        f"/api/v1/organizations/{org_id}/members",
        headers=admin_headers,
        json={"email": "agent@org.io", "role": "agent"},
    )
    assert add_agent.status_code == 201
    agent_member_id = add_agent.json()["id"]

    add_viewer = await client.post(
        f"/api/v1/organizations/{org_id}/members",
        headers=admin_headers,
        json={"email": "viewer@org.io", "role": "viewer"},
    )
    assert add_viewer.status_code == 201
    viewer_member_id = add_viewer.json()["id"]

    # Viewer and Agent can read org & members, cannot update org or manage members
    for h in (viewer_headers, agent_headers):
        assert (await client.get(f"/api/v1/organizations/{org_id}", headers=h)).status_code == 200
        assert (
            await client.get(f"/api/v1/organizations/{org_id}/members", headers=h)
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/organizations/{org_id}",
                headers=h,
                json={"name": "Nope"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/organizations/{org_id}/members",
                headers=h,
                json={"email": "someone@org.io", "role": "viewer"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/organizations/{org_id}/members/{viewer_member_id}",
                headers=h,
                json={"role": "agent"},
            )
        ).status_code == 403
        assert (
            await client.delete(
                f"/api/v1/organizations/{org_id}/members/{viewer_member_id}",
                headers=h,
            )
        ).status_code == 403

    # Admin cannot update org settings (owner only)
    assert (
        await client.patch(
            f"/api/v1/organizations/{org_id}",
            headers=admin_headers,
            json={"name": "Admin Rename"},
        )
    ).status_code == 403

    # Owner updates org name and settings
    upd = await client.patch(
        f"/api/v1/organizations/{org_id}",
        headers=owner_headers,
        json={"name": "RBAC Org Updated", "settings": {"timezone": "UTC"}},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "RBAC Org Updated"
    assert upd.json()["settings"]["timezone"] == "UTC"

    # Admin can update non-owner roles and remove non-owners
    role_upd = await client.patch(
        f"/api/v1/organizations/{org_id}/members/{agent_member_id}",
        headers=admin_headers,
        json={"role": "viewer"},
    )
    assert role_upd.status_code == 200
    assert role_upd.json()["role"] == "viewer"

    del_res = await client.delete(
        f"/api/v1/organizations/{org_id}/members/{viewer_member_id}",
        headers=admin_headers,
    )
    assert del_res.status_code == 204

    # Verify audit logs captured the lifecycle events
    audit_rows = (
        (
            await db_session.execute(
                select(AuditLog.action).where(AuditLog.organization_id == UUID(str(org_id)))
            )
        )
        .scalars()
        .all()
    )
    assert "organization.created" in audit_rows
    assert "organization.updated" in audit_rows
    assert "member.added" in audit_rows
    assert "member.role_changed" in audit_rows
    assert "member.removed" in audit_rows
    assert admin_member_id


@pytest.mark.asyncio
async def test_owner_protection_and_org_creation(client: AsyncClient) -> None:
    owner = await _register_user(
        client, email="chief@acme.io", full_name="Chief", org_name="Chief Org"
    )
    admin_user = await _register_user(
        client, email="deputy@acme.io", full_name="Deputy", org_name="Deputy Org"
    )
    org_id = owner["organization"]["id"]  # type: ignore[index]
    owner_headers = {"Authorization": f"Bearer {owner['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin_user['access_token']}"}

    await client.post(
        f"/api/v1/organizations/{org_id}/members",
        headers=owner_headers,
        json={"email": "deputy@acme.io", "role": "admin"},
    )

    members = (
        await client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_headers)
    ).json()
    owner_member = next(m for m in members if m["role"] == "owner")
    admin_member = next(m for m in members if m["role"] == "admin")

    # Admin cannot promote self to owner or modify/delete owner
    assert (
        await client.patch(
            f"/api/v1/organizations/{org_id}/members/{admin_member['id']}",
            headers=admin_headers,
            json={"role": "owner"},
        )
    ).status_code == 403
    assert (
        await client.delete(
            f"/api/v1/organizations/{org_id}/members/{owner_member['id']}",
            headers=admin_headers,
        )
    ).status_code == 403

    # Last owner cannot be demoted or removed even by themselves
    assert (
        await client.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_member['id']}",
            headers=owner_headers,
            json={"role": "admin"},
        )
    ).status_code == 409
    assert (
        await client.delete(
            f"/api/v1/organizations/{org_id}/members/{owner_member['id']}",
            headers=owner_headers,
        )
    ).status_code == 409

    # Owner can create an additional organization and list all memberships
    new_org = await client.post(
        "/api/v1/organizations",
        headers=owner_headers,
        json={"name": "Second Brand", "slug": "second-brand"},
    )
    assert new_org.status_code == 201
    assert new_org.json()["slug"] == "second-brand"
    assert new_org.json()["role"] == "owner"

    orgs_list = await client.get("/api/v1/organizations", headers=owner_headers)
    assert orgs_list.status_code == 200
    assert len(orgs_list.json()) == 2
