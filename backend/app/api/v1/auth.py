from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import get_current_user
from app.core.rate_limit import rate_limit
from app.db.session import get_db_session
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    MeResponse,
    RefreshResponse,
    RegisterRequest,
    RegisterResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])
_optional_bearer = HTTPBearer(auto_error=False)

# Credential endpoints are the primary brute-force target. Limits are keyed by
# client address and degrade to an in-process counter if Redis is down.
_login_rate_limit = rate_limit("auth:login", limit=10, window_seconds=300)
_register_rate_limit = rate_limit("auth:register", limit=5, window_seconds=3600)
_refresh_rate_limit = rate_limit("auth:refresh", limit=30, window_seconds=300)


def _set_refresh_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path=f"{settings.api_v1_prefix}/auth",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path=f"{settings.api_v1_prefix}/auth",
    )


def _client_context(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("User-Agent")
    ip_address = request.client.host if request.client else None
    return user_agent, ip_address


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_register_rate_limit)],
)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> RegisterResponse:
    user_agent, ip_address = _client_context(request)
    result = await AuthService(db, settings).register(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        organization_name=body.organization_name,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, result.refresh_token, settings)
    assert isinstance(result.payload, RegisterResponse)
    return result.payload


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(_login_rate_limit)],
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    user_agent, ip_address = _client_context(request)
    result = await AuthService(db, settings).login(
        email=body.email,
        password=body.password,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, result.refresh_token, settings)
    assert isinstance(result.payload, LoginResponse)
    return result.payload


@router.post(
    "/refresh",
    response_model=RefreshResponse,
    dependencies=[Depends(_refresh_rate_limit)],
)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> RefreshResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    user_agent, ip_address = _client_context(request)
    try:
        result = await AuthService(db, settings).refresh(
            raw_refresh_token=raw_refresh,
            user_agent=user_agent,
            ip_address=ip_address,
        )
    except Exception:
        _clear_refresh_cookie(response, settings)
        raise
    _set_refresh_cookie(response, result.refresh_token, settings)
    assert isinstance(result.payload, RefreshResponse)
    return result.payload


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    bearer = credentials.credentials if credentials else None
    await AuthService(db, settings).logout(
        raw_refresh_token=raw_refresh,
        bearer_token=bearer,
    )
    _clear_refresh_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=MeResponse)
async def me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> MeResponse:
    return await AuthService(db, settings).get_me(current_user.id)
