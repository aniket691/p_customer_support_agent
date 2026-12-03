import asyncio
import contextlib
import logging
import signal

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import check_redis_ready

logger = logging.getLogger(__name__)


async def run_worker() -> None:
    """Baseline background worker loop for Phase 1 environment verification."""
    settings = get_settings()
    configure_logging(settings.log_level)
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    logger.info("Background worker started (env=%s)", settings.app_env)
    while not stop_event.is_set():
        redis_ok = await check_redis_ready()
        if not redis_ok:
            logger.warning("Worker Redis connectivity check failed; retrying in 10s")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=10.0)
        except TimeoutError:
            continue
    logger.info("Background worker stopped")


if __name__ == "__main__":
    asyncio.run(run_worker())
