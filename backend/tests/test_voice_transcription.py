"""Voice transcription fallback tests.

The Groq call is stubbed so these tests stay offline. They cover the tenant
boundaries, token separation, upload limits, and clear errors for the
customer and staff transcription endpoints.
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.services.transcription_service import TranscriptionError, TranscriptionService

STAFF_PASSWORD = "StrongPassword123!"
CUSTOMER_PASSWORD = "CustomerPassword123!"
TRANSCRIPT = "How many days do I have to request a refund?"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


async def _register_customer(
    client: AsyncClient, *, slug: str, email: str
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/support/{slug}/auth/register",
        json={"email": email, "password": CUSTOMER_PASSWORD, "name": "Cara Customer"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _audio_file(
    payload: bytes = b"\x1aE\xdf\xa3fake-webm-audio",
) -> dict[str, tuple[str, bytes, str]]:
    return {"file": ("clip.webm", payload, "audio/webm")}


@pytest.fixture
def stub_transcription(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_transcribe(
        self: TranscriptionService,
        *,
        audio: bytes,
        filename: str,
        content_type: str | None,
    ) -> str:
        assert audio
        assert filename
        return TRANSCRIPT

    monkeypatch.setattr(TranscriptionService, "transcribe", fake_transcribe)


@pytest.mark.asyncio
async def test_customer_and_staff_can_transcribe(
    client: AsyncClient, stub_transcription: None
) -> None:
    staff = await _register_staff(client, email="voice-staff@acme.io", org_name="Voice Org")
    slug = staff["organization"]["slug"]
    customer = await _register_customer(client, slug=slug, email="voice-cara@example.com")

    customer_response = await client.post(
        f"/api/v1/support/{slug}/voice/transcribe",
        headers=_bearer(customer["access_token"]),
        files=_audio_file(),
    )
    assert customer_response.status_code == 200, customer_response.text
    assert customer_response.json()["text"] == TRANSCRIPT

    staff_response = await client.post(
        f"/api/v1/portal/{slug}/voice/transcribe",
        headers=_bearer(staff["access_token"]),
        files=_audio_file(),
    )
    assert staff_response.status_code == 200, staff_response.text
    assert staff_response.json()["text"] == TRANSCRIPT


@pytest.mark.asyncio
async def test_voice_endpoints_enforce_token_type_and_tenant(
    client: AsyncClient, stub_transcription: None
) -> None:
    first = await _register_staff(client, email="voice-a@acme.io", org_name="Voice A")
    second = await _register_staff(client, email="voice-b@acme.io", org_name="Voice B")
    slug_a = first["organization"]["slug"]
    slug_b = second["organization"]["slug"]
    customer_a = await _register_customer(client, slug=slug_a, email="a-cara@example.com")

    # A customer token cannot be used on the staff surface.
    wrong_surface = await client.post(
        f"/api/v1/portal/{slug_a}/voice/transcribe",
        headers=_bearer(customer_a["access_token"]),
        files=_audio_file(),
    )
    assert wrong_surface.status_code == 401

    # A staff token cannot be used on the consumer surface.
    wrong_surface = await client.post(
        f"/api/v1/support/{slug_a}/voice/transcribe",
        headers=_bearer(first["access_token"]),
        files=_audio_file(),
    )
    assert wrong_surface.status_code == 401

    # A customer token for org A cannot transcribe against org B.
    cross_tenant = await client.post(
        f"/api/v1/support/{slug_b}/voice/transcribe",
        headers=_bearer(customer_a["access_token"]),
        files=_audio_file(),
    )
    assert cross_tenant.status_code == 401

    # A staff token for org A cannot transcribe against org B.
    cross_tenant = await client.post(
        f"/api/v1/portal/{slug_b}/voice/transcribe",
        headers=_bearer(first["access_token"]),
        files=_audio_file(),
    )
    assert cross_tenant.status_code == 403


@pytest.mark.asyncio
async def test_voice_rejects_empty_and_oversized_audio(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    staff = await _register_staff(client, email="voice-limit@acme.io", org_name="Limit Org")
    slug = staff["organization"]["slug"]
    customer = await _register_customer(client, slug=slug, email="limit-cara@example.com")
    headers = _bearer(customer["access_token"])

    empty = await client.post(
        f"/api/v1/support/{slug}/voice/transcribe",
        headers=headers,
        files=_audio_file(b""),
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "VOICE_AUDIO_EMPTY"

    monkeypatch.setattr(get_settings(), "voice_max_audio_bytes", 1024)
    oversized = await client.post(
        f"/api/v1/support/{slug}/voice/transcribe",
        headers=headers,
        files=_audio_file(b"x" * 2048),
    )
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "VOICE_AUDIO_TOO_LARGE"


@pytest.mark.asyncio
async def test_transcription_errors_are_reported_clearly(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    staff = await _register_staff(client, email="voice-error@acme.io", org_name="Error Org")
    slug = staff["organization"]["slug"]
    customer = await _register_customer(client, slug=slug, email="error-cara@example.com")

    async def failing_transcribe(self, *, audio, filename, content_type):
        raise TranscriptionError("Speech transcription failed. Please try again.")

    monkeypatch.setattr(TranscriptionService, "transcribe", failing_transcribe)

    response = await client.post(
        f"/api/v1/support/{slug}/voice/transcribe",
        headers=_bearer(customer["access_token"]),
        files=_audio_file(),
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "VOICE_TRANSCRIPTION_FAILED"

    async def silent_transcribe(self, *, audio, filename, content_type):
        return "   "

    monkeypatch.setattr(TranscriptionService, "transcribe", silent_transcribe)
    silent = await client.post(
        f"/api/v1/support/{slug}/voice/transcribe",
        headers=_bearer(customer["access_token"]),
        files=_audio_file(),
    )
    assert silent.status_code == 422
    assert silent.json()["error"]["code"] == "VOICE_NO_SPEECH"
