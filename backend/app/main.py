"""FastAPI application factory and entry point."""

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    BodySizeLimitMiddleware,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
)
from app.db.session import check_db_ready, check_redis_ready
from app.schemas.common import ReadinessResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured FastAPI application.

    Kept as a factory so tests can construct an isolated app instance while
    Uvicorn continues to import the module-level ``app`` below.
    """
    resolved = settings or get_settings()

    app = FastAPI(
        title=resolved.app_name,
        description="AegisSupport — Autonomous AI Customer Support SaaS",
        version="0.1.0",
        docs_url="/api/v1/docs" if resolved.debug else None,
        redoc_url="/api/v1/redoc" if resolved.debug else None,
    )

    # Middleware order: the last added wrapper is the outermost, so CORS runs
    # first (it must decorate even early rejections such as 413 responses).
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=resolved.max_request_body_bytes,
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=resolved.enable_hsts,
    )
    app.add_middleware(RequestIdMiddleware)
    if resolved.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(resolved.cors_origins),
            allow_origin_regex=resolved.cors_origin_regex or None,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)

    # Single canonical mount point. Individual routers already declare their
    # own prefixes (auth, organizations, tools, approvals, ...).
    from app.api.v1.router import api_v1_router

    app.include_router(api_v1_router, prefix=resolved.api_v1_prefix, tags=["api-v1"])

    @app.get("/health", include_in_schema=False)
    async def health_check() -> dict[str, str]:
        """Liveness probe for container orchestrators."""
        return {"status": "ok"}

    @app.get(
        "/health/ready",
        include_in_schema=False,
        response_model=ReadinessResponse,
    )
    async def readiness_check(response: Response) -> ReadinessResponse:
        """Readiness probe validating PostgreSQL and Redis connectivity."""
        db_ok = await check_db_ready()
        redis_ok = await check_redis_ready()
        ready = db_ok and redis_ok
        if not ready:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(
            status="ready" if ready else "degraded",
            db="up" if db_ok else "down",
            redis="up" if redis_ok else "down",
        )

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        """Service identity endpoint."""
        return {"message": "AegisSupport API", "version": "0.1.0", "docs": "/api/v1/docs"}

    return app


app = create_app()
configure_logging(get_settings().log_level)
