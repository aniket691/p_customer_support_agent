"""Temporary live request/response demo for the tool registry."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import httpx
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.tool_execution import ToolExecution

BASE = "http://localhost:8010/api/v1"


def show(title: str, payload: Any) -> None:
    text = json.dumps(payload, indent=2, default=str)
    if len(text) > 3500:
        text = text[:3500] + "\n... (truncated)"
    print(f"\n=== {title} ===")
    print(text)


async def main() -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        email = f"demo-{uuid.uuid4().hex[:8]}@example.com"
        register = await client.post(
            f"{BASE}/auth/register",
            json={
                "email": email,
                "password": "StrongPassword123!",
                "full_name": "Request Response Demo",
                "organization_name": f"Demo {uuid.uuid4().hex[:6]}",
            },
        )
        register.raise_for_status()
        account = register.json()
        org_id = account["organization"]["id"]
        slug = account["organization"]["slug"]
        headers = {"Authorization": f"Bearer {account['access_token']}"}
        print(f"org: {slug} ({org_id})")

        schema = {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
                "token": {"type": "string"},
            },
            "required": ["message"],
            "additionalProperties": False,
        }

        echo = await client.post(
            f"{BASE}/organizations/{org_id}/tools",
            headers=headers,
            json={
                "name": "Echo",
                "slug": "echo",
                "description": "Echoes a JSON payload from a public endpoint.",
                "tool_type": "http_api",
                "endpoint_url": "https://postman-echo.com/post",
                "http_method": "POST",
                "input_schema": schema,
                "risk_level": "low",
                "requires_approval": False,
                "timeout_ms": 8000,
            },
        )
        echo.raise_for_status()
        show(
            "POST /tools (request payload sent to the registry)",
            {
                "endpoint": f"{BASE}/organizations/{org_id}/tools",
                "body": {
                    "name": "Echo",
                    "slug": "echo",
                    "description": "Echoes a JSON payload from a public endpoint.",
                    "tool_type": "http_api",
                    "endpoint_url": "https://postman-echo.com/post",
                    "http_method": "POST",
                    "input_schema": schema,
                    "risk_level": "low",
                    "requires_approval": False,
                    "timeout_ms": 8000,
                },
            },
        )
        show("POST /tools (registry response)", echo.json())

        test_payload = {"message": "hello from the registry", "token": "super-secret"}
        tested = await client.post(
            f"{BASE}/organizations/{org_id}/tools/{echo.json()['id']}/test",
            headers=headers,
            json={"input_payload": test_payload},
        )
        show(
            "POST /tools/{id}/test (request)",
            {
                "endpoint": f"{BASE}/organizations/{org_id}/tools/{echo.json()['id']}/test",
                "body": {"input_payload": test_payload},
            },
        )
        show(
            f"POST /tools/{{id}}/test (response, HTTP {tested.status_code})",
            tested.json(),
        )

        refund = await client.post(
            f"{BASE}/organizations/{org_id}/tools",
            headers=headers,
            json={
                "name": "Refund order",
                "slug": "refund_order",
                "description": "Refunds an order upstream.",
                "tool_type": "http_api",
                "endpoint_url": "https://postman-echo.com/post",
                "http_method": "POST",
                "input_schema": schema,
                "risk_level": "high",
                "requires_approval": True,
                "timeout_ms": 8000,
            },
        )
        refund.raise_for_status()

        gated = await client.post(
            f"{BASE}/organizations/{org_id}/tools/{refund.json()['id']}/test",
            headers=headers,
            json={"input_payload": {"message": "refund A-100", "token": "secret"}},
        )
        show(
            f"POST /tools/{{id}}/test on an approval-gated tool (HTTP {gated.status_code})",
            gated.json(),
        )
        if gated.status_code != 200:
            return

        approvals = await client.get(
            f"{BASE}/organizations/{org_id}/approvals",
            headers=headers,
            params={"status": "pending"},
        )
        show("GET /approvals?status=pending", approvals.json())

        approval_id = gated.json()["approval_id"]
        approved = await client.post(
            f"{BASE}/organizations/{org_id}/approvals/{approval_id}/approve",
            headers=headers,
            json={"note": "Verified with the customer."},
        )
        show(
            f"POST /approvals/{approval_id}/approve (HTTP {approved.status_code})",
            approved.json(),
        )

        if approved.status_code == 200:
            async with AsyncSessionLocal() as session:
                result = await session.execute(
                    select(ToolExecution)
                    .where(
                        ToolExecution.organization_id == uuid.UUID(org_id),
                        ToolExecution.tool_id == uuid.UUID(refund.json()["id"]),
                    )
                    .order_by(ToolExecution.created_at.desc())
                )
                execution = result.scalars().first()
                show(
                    "execution ledger after approval",
                    {
                        "status": execution.status,
                        "executed_by_type": execution.executed_by_type,
                        "duration_ms": execution.duration_ms,
                        "output_payload": execution.output_payload,
                        "error_message": execution.error_message,
                    },
                )


if __name__ == "__main__":
    asyncio.run(main())
