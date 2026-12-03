"""Baseline regression tests for app wiring, OpenAPI, and error envelopes."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_openapi_schema_generates_without_duplicate_routes(
    client: AsyncClient,
) -> None:
    response = await client.get("/openapi.json")
    assert response.status_code == 200

    paths = response.json()["paths"]
    # The health router must be mounted exactly once under /api/v1.
    assert "/api/v1/health" in paths
    assert "/api/v1/health/health" not in paths
    assert "/api/v1/auth/refresh" in paths


@pytest.mark.asyncio
async def test_unauthenticated_request_uses_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401

    body = response.json()
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert body["error"]["request_id"].startswith("req_")


@pytest.mark.asyncio
async def test_refresh_without_cookie_returns_401(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/refresh")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "MISSING_REFRESH_TOKEN"


@pytest.mark.asyncio
async def test_request_id_is_echoed_when_client_supplies_valid_one(
    client: AsyncClient,
) -> None:
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc.123"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-abc.123"


@pytest.mark.asyncio
async def test_invalid_request_id_is_replaced(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "bad id with spaces"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"].startswith("req_")
