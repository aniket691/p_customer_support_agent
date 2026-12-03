import pytest
from alembic import command
from alembic.config import Config
from httpx import AsyncClient

from app.core.config import get_settings

STRONG_PASSWORD = "StrongPassword123!"


@pytest.mark.asyncio
async def test_register_login_and_me_flow(client: AsyncClient) -> None:
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "Owner@Acme.io",
            "password": STRONG_PASSWORD,
            "full_name": "Alice Owner",
            "organization_name": "Acme Corp",
        },
    )
    assert reg_res.status_code == 201
    reg_body = reg_res.json()
    assert reg_body["user"]["email"] == "owner@acme.io"
    assert reg_body["organization"]["slug"] == "acme-corp"
    assert reg_body["organization"]["role"] == "owner"
    assert reg_body["access_token"]

    cookie_name = get_settings().refresh_cookie_name
    assert cookie_name in reg_res.cookies

    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {reg_body['access_token']}"},
    )
    assert me_res.status_code == 200
    me_body = me_res.json()
    assert me_body["email"] == "owner@acme.io"
    assert len(me_body["memberships"]) == 1
    assert me_body["memberships"][0]["role"] == "owner"

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@acme.io", "password": STRONG_PASSWORD},
    )
    assert login_res.status_code == 200
    login_body = login_res.json()
    assert login_body["organizations"][0]["slug"] == "acme-corp"
    assert login_body["access_token"]


@pytest.mark.asyncio
async def test_register_rejects_weak_password_and_duplicate_email(client: AsyncClient) -> None:
    weak_res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@acme.io",
            "password": "password1234",
            "full_name": "Weak User",
            "organization_name": "Weak Org",
        },
    )
    assert weak_res.status_code == 422
    assert weak_res.json()["error"]["code"] == "WEAK_PASSWORD"

    first = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "dup@acme.io",
            "password": STRONG_PASSWORD,
            "full_name": "First User",
            "organization_name": "Dup Org",
        },
    )
    assert first.status_code == 201

    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "DUP@acme.io",
            "password": STRONG_PASSWORD,
            "full_name": "Second User",
            "organization_name": "Dup Org Two",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


@pytest.mark.asyncio
async def test_login_invalid_credentials_returns_401(client: AsyncClient) -> None:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "missing@acme.io", "password": STRONG_PASSWORD},
    )
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_refresh_rotation_and_reuse_detection_revokes_family(client: AsyncClient) -> None:
    cookie_name = get_settings().refresh_cookie_name

    reg_res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "rotate@acme.io",
            "password": STRONG_PASSWORD,
            "full_name": "Rotate User",
            "organization_name": "Rotate Org",
        },
    )
    assert reg_res.status_code == 201
    old_refresh = reg_res.cookies[cookie_name]

    # First refresh succeeds and rotates token (cookie jar automatically sends old_refresh)
    ref_res = await client.post("/api/v1/auth/refresh")
    assert ref_res.status_code == 200
    ref_body = ref_res.json()
    new_access = ref_body["access_token"]
    new_refresh = ref_res.cookies[cookie_name]
    assert new_refresh != old_refresh

    # Replaying the rotated old token must trigger family revocation
    client.cookies.set(cookie_name, old_refresh)
    replay_res = await client.post("/api/v1/auth/refresh")
    assert replay_res.status_code == 401
    assert replay_res.json()["error"]["code"] == "SESSION_REVOKED"

    # Even the newer token in the same family must now be revoked
    client.cookies.set(cookie_name, new_refresh)
    subsequent_refresh = await client.post("/api/v1/auth/refresh")
    assert subsequent_refresh.status_code == 401

    # And the active access token bound to the revoked family is rejected
    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert me_res.status_code == 401
    assert me_res.json()["error"]["code"] == "SESSION_REVOKED"


@pytest.mark.asyncio
async def test_logout_revokes_session_and_clears_cookie(client: AsyncClient) -> None:
    cookie_name = get_settings().refresh_cookie_name

    reg_res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "logout@acme.io",
            "password": STRONG_PASSWORD,
            "full_name": "Logout User",
            "organization_name": "Logout Org",
        },
    )
    access_token = reg_res.json()["access_token"]
    refresh_token = reg_res.cookies[cookie_name]

    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert logout_res.status_code == 204

    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_res.status_code == 401

    client.cookies.set(cookie_name, refresh_token)
    refresh_res = await client.post("/api/v1/auth/refresh")
    assert refresh_res.status_code == 401


def test_alembic_upgrade_sql_generation() -> None:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", "sqlite+aiosqlite:///:memory:")
    command.upgrade(cfg, "head", sql=True)
