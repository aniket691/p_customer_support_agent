from collections.abc import AsyncGenerator

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

settings = get_settings()

_engine_kwargs: dict[str, object] = {
    "pool_pre_ping": True,
    "pool_size": settings.db_pool_size,
    "max_overflow": settings.db_max_overflow,
    "pool_timeout": settings.db_pool_timeout_seconds,
    "pool_recycle": settings.db_pool_recycle_seconds,
}
if settings.database_url.startswith("postgresql"):
    # Bound runaway queries and tag connections for DB-side observability.
    # Non-PostgreSQL URLs (e.g. SQLite in local probes) reject these args.
    _engine_kwargs["connect_args"] = {
        "server_settings": {
            "application_name": "aegissupport-api",
            "statement_timeout": str(settings.db_statement_timeout_ms),
        }
    }

engine: AsyncEngine = create_async_engine(settings.database_url, **_engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy session per request."""
    async with AsyncSessionLocal() as session:
        yield session


async def check_db_ready() -> bool:
    """Return True when PostgreSQL responds to a simple query."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def check_redis_ready() -> bool:
    """Return True when Redis responds to PING."""
    client = Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        pong = await client.ping()
        return bool(pong)
    except Exception:
        return False
    finally:
        await client.aclose()
