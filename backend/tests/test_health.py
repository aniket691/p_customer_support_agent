from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from app.api.v1 import health as health_module


@pytest.mark.asyncio
async def test_health_liveness_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers.get("X-Request-ID", "").startswith("req_")


@pytest.mark.asyncio
async def test_health_ready_returns_200_when_dependencies_up(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health_module, "check_db_ready", AsyncMock(return_value=True))
    monkeypatch.setattr(health_module, "check_redis_ready", AsyncMock(return_value=True))

    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "db": "up", "redis": "up"}


@pytest.mark.asyncio
async def test_health_ready_returns_503_when_dependency_down(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health_module, "check_db_ready", AsyncMock(return_value=True))
    monkeypatch.setattr(health_module, "check_redis_ready", AsyncMock(return_value=False))

    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "db": "up", "redis": "down"}


@pytest.mark.asyncio
async def test_not_found_uses_standard_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/nonexistent-endpoint")
    assert response.status_code == 404
    body = response.json()
    assert "error" in body
    assert body["error"]["code"] == "HTTP_404"
    assert body["error"]["request_id"].startswith("req_")
