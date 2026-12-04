"""Tool registry, SSRF, schema validation, and approval gate tests."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tool import Tool
from app.models.tool_execution import ToolExecution
from app.tools.executor import ToolExecutor

_SCHEMA = {
    "type": "object",
    "properties": {"order_id": {"type": "string"}},
    "required": ["order_id"],
    "additionalProperties": False,
}


async def _register(client: AsyncClient, *, email: str, org_name: str) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Tool Tester",
            "organization_name": org_name,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _headers(account: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {account['access_token']}"}


def _tool_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": "Order lookup",
        "slug": "order_lookup",
        "description": "Look up an order by ID.",
        "tool_type": "http_api",
        "endpoint_url": "https://example.com/api/orders",
        "http_method": "POST",
        "input_schema": _SCHEMA,
        "risk_level": "low",
        "requires_approval": False,
        "timeout_ms": 3000,
    }
    payload.update(overrides)
    return payload


@pytest.mark.asyncio
async def test_tool_crud_and_tenant_isolation(client: AsyncClient) -> None:
    account = await _register(client, email="tools-a@acme.io", org_name="Tools A")
    other = await _register(client, email="tools-b@acme.io", org_name="Tools B")
    headers = _headers(account)
    org_id = account["organization"]["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/tools",
        headers=headers,
        json=_tool_payload(auth_config={"headers": {"Authorization": "Bearer secret"}}),
    )
    assert created.status_code == 201, created.text
    tool = created.json()
    assert tool["has_auth_config"] is True
    assert "auth_config" not in tool
    assert "secret" not in created.text

    listed = await client.get(f"/api/v1/organizations/{org_id}/tools", headers=headers)
    assert listed.status_code == 200
    assert [item["slug"] for item in listed.json()] == ["order_lookup"]

    other_org_id = other["organization"]["id"]
    other_list = await client.get(
        f"/api/v1/organizations/{other_org_id}/tools", headers=_headers(other)
    )
    assert other_list.json() == []
    cross_tenant = await client.get(
        f"/api/v1/organizations/{other_org_id}/tools/{tool['id']}",
        headers=_headers(other),
    )
    assert cross_tenant.status_code == 404

    updated = await client.patch(
        f"/api/v1/organizations/{org_id}/tools/{tool['id']}",
        headers=headers,
        json={"is_enabled": False, "risk_level": "medium"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["is_enabled"] is False
    assert updated.json()["risk_level"] == "medium"

    deleted = await client.delete(
        f"/api/v1/organizations/{org_id}/tools/{tool['id']}", headers=headers
    )
    assert deleted.status_code == 204, deleted.text
    assert (await client.get(f"/api/v1/organizations/{org_id}/tools", headers=headers)).json() == []


@pytest.mark.asyncio
async def test_tool_definition_validation_and_ssrf(client: AsyncClient) -> None:
    account = await _register(client, email="tools-val@acme.io", org_name="Tools Validate")
    headers = _headers(account)
    org_id = account["organization"]["id"]
    url = f"/api/v1/organizations/{org_id}/tools"

    bad_schema = await client.post(
        url,
        headers=headers,
        json=_tool_payload(slug="bad_schema", input_schema={"type": "string"}),
    )
    assert bad_schema.status_code == 422

    loose_schema = await client.post(
        url,
        headers=headers,
        json=_tool_payload(
            slug="loose_schema",
            input_schema={"type": "object", "additionalProperties": True},
        ),
    )
    assert loose_schema.status_code == 422

    for index, endpoint in enumerate(
        (
            "http://127.0.0.1:8080/internal",
            "http://169.254.169.254/latest/meta-data",
            "http://localhost/admin",
            "ftp://example.com/file",
        )
    ):
        blocked = await client.post(
            url,
            headers=headers,
            json=_tool_payload(slug=f"blocked_{index}", endpoint_url=endpoint),
        )
        assert blocked.status_code == 422, blocked.text

    created = await client.post(url, headers=headers, json=_tool_payload())
    assert created.status_code == 201, created.text

    duplicate = await client.post(url, headers=headers, json=_tool_payload())
    assert duplicate.status_code == 409

    invalid_input = await client.post(
        f"{url}/{created.json()['id']}/test",
        headers=headers,
        json={"input_payload": {"order_id": 123, "extra": True}},
    )
    assert invalid_input.status_code == 422, invalid_input.text
    assert invalid_input.json()["error"]["details"]["errors"]


@pytest.mark.asyncio
async def test_executor_runs_once_per_idempotency_key(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    account = await _register(client, email="tools-exec@acme.io", org_name="Tools Exec")
    headers = _headers(account)
    org_id = account["organization"]["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/tools",
        headers=headers,
        json=_tool_payload(auth_config={"headers": {"X-Api-Key": "super-secret"}}),
    )
    assert created.status_code == 201, created.text

    tool = (
        await db_session.execute(select(Tool).where(Tool.id == UUID(created.json()["id"])))
    ).scalar_one()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"status": "shipped", "token": "should-not-leak"},
            headers={"content-type": "application/json"},
        )

    async def allow(_url: str) -> None:
        return None

    first = await ToolExecutor.execute(
        tool=tool,
        organization_id=tool.organization_id,
        input_payload={"order_id": "A-100"},
        idempotency_key="order:A-100",
        db=db_session,
        transport=httpx.MockTransport(handler),
        resolver=allow,
    )
    second = await ToolExecutor.execute(
        tool=tool,
        organization_id=tool.organization_id,
        input_payload={"order_id": "A-100"},
        idempotency_key="order:A-100",
        db=db_session,
        transport=httpx.MockTransport(handler),
        resolver=allow,
    )
    await db_session.commit()

    assert first["status"] == "succeeded", first
    assert first["output_payload"]["body"]["token"] == "***MASKED***"
    assert second["replayed"] is True
    assert len(seen) == 1
    assert seen[0].headers["x-api-key"] == "super-secret"

    count = await db_session.scalar(
        select(func.count())
        .select_from(ToolExecution)
        .where(ToolExecution.organization_id == tool.organization_id)
    )
    assert count == 1


@pytest.mark.asyncio
async def test_approval_gate_blocks_execution_until_approved(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = await _register(client, email="tools-appr@acme.io", org_name="Tools Approval")
    headers = _headers(account)
    org_id = account["organization"]["id"]
    slug = account["organization"]["slug"]

    conversation = await client.post(
        f"/api/v1/portal/{slug}/conversations",
        headers=headers,
        json={"subject": "Order issue"},
    )
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/tools",
        headers=headers,
        json=_tool_payload(
            slug="refund_order",
            name="Refund order",
            risk_level="high",
            requires_approval=True,
        ),
    )
    assert created.status_code == 201, created.text
    tool_id = created.json()["id"]

    tested = await client.post(
        f"/api/v1/organizations/{org_id}/tools/{tool_id}/test",
        headers=headers,
        json={"input_payload": {"order_id": "A-200"}, "conversation_id": conversation_id},
    )
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["status"] == "pending_approval"
    assert result["requires_approval"] is True
    approval_id = result["approval_id"]
    assert approval_id

    approvals = await client.get(f"/api/v1/organizations/{org_id}/approvals", headers=headers)
    assert approvals.status_code == 200, approvals.text
    assert len(approvals.json()) == 1
    assert approvals.json()[0]["tool_slug"] == "refund_order"

    execution = (
        await db_session.execute(
            select(ToolExecution).where(ToolExecution.tool_id == UUID(tool_id))
        )
    ).scalar_one()
    assert execution.status == "pending_approval"

    async def fake_execute_approved(
        *, execution: ToolExecution, tool: Tool, db: AsyncSession, **_: Any
    ) -> dict[str, Any]:
        execution.status = "succeeded"
        execution.executed_by_type = "human_approved"
        execution.output_payload = {"status_code": 200, "body": {"refunded": True}}
        execution.duration_ms = 12
        await db.flush()
        return {"status": "succeeded"}

    monkeypatch.setattr(ToolExecutor, "execute_approved", fake_execute_approved)

    approved = await client.post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/approve",
        headers=headers,
        json={"note": "Verified with the customer"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    await db_session.refresh(execution)
    assert execution.status == "succeeded"
    assert execution.executed_by_type == "human_approved"


@pytest.mark.asyncio
async def test_rejecting_approval_marks_execution_rejected(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    account = await _register(client, email="tools-rej@acme.io", org_name="Tools Reject")
    headers = _headers(account)
    org_id = account["organization"]["id"]
    slug = account["organization"]["slug"]

    conversation = await client.post(
        f"/api/v1/portal/{slug}/conversations",
        headers=headers,
        json={"subject": "Refund please"},
    )
    conversation_id = conversation.json()["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/tools",
        headers=headers,
        json=_tool_payload(slug="delete_account", risk_level="high", requires_approval=True),
    )
    tool_id = created.json()["id"]
    tested = await client.post(
        f"/api/v1/organizations/{org_id}/tools/{tool_id}/test",
        headers=headers,
        json={"input_payload": {"order_id": "A-300"}, "conversation_id": conversation_id},
    )
    approval_id = tested.json()["approval_id"]

    rejected = await client.post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/reject",
        headers=headers,
        json={"note": "Too risky without verification"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"

    execution = (
        await db_session.execute(
            select(ToolExecution).where(ToolExecution.tool_id == UUID(tool_id))
        )
    ).scalar_one()
    assert execution.status == "rejected"


@pytest.mark.asyncio
async def test_admin_tester_can_create_approval_without_conversation(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = await _register(client, email="tools-tester@acme.io", org_name="Tools Tester")
    headers = _headers(account)
    org_id = account["organization"]["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/tools",
        headers=headers,
        json=_tool_payload(slug="close_account", risk_level="high", requires_approval=True),
    )
    assert created.status_code == 201, created.text
    tool_id = created.json()["id"]

    tested = await client.post(
        f"/api/v1/organizations/{org_id}/tools/{tool_id}/test",
        headers=headers,
        json={"input_payload": {"order_id": "A-400"}},
    )
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["status"] == "pending_approval"
    assert result["approval_id"]
    assert result["error"] is None

    execution = (
        await db_session.execute(
            select(ToolExecution).where(ToolExecution.tool_id == UUID(tool_id))
        )
    ).scalar_one()
    assert execution.status == "pending_approval"
    assert execution.conversation_id is None

    async def fake_execute_approved(
        *, execution: ToolExecution, tool: Tool, db: AsyncSession, **_: Any
    ) -> dict[str, Any]:
        execution.status = "succeeded"
        execution.executed_by_type = "human_approved"
        await db.flush()
        return {"status": "succeeded"}

    monkeypatch.setattr(ToolExecutor, "execute_approved", fake_execute_approved)

    approved = await client.post(
        f"/api/v1/organizations/{org_id}/approvals/{result['approval_id']}/approve",
        headers=headers,
        json={"note": "Reviewed in the admin tester."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    await db_session.refresh(execution)
    assert execution.status == "succeeded"
