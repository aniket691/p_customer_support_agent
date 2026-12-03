from fastapi import APIRouter, Response, status

from app.db.session import check_db_ready, check_redis_ready
from app.schemas.common import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Liveness probe returning 200 when the API process is running."""
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=ReadinessResponse)
async def health_ready(response: Response) -> ReadinessResponse:
    """Readiness probe verifying PostgreSQL and Redis connectivity."""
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
