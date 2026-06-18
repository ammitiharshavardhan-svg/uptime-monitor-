

import asyncio
import logging
import os

import httpx

from . import database
from .monitor import check_url

logger = logging.getLogger("uptime-monitor.scheduler")

CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS", "60"))


async def check_all_urls(client: httpx.AsyncClient) -> None:
    urls = database.list_urls()
    if not urls:
        return

    async def run_one(row):
        result = await check_url(client, row["url"])
        database.record_check(
            url_id=row["id"],
            status_code=result.status_code,
            response_time_ms=result.response_time_ms,
            is_up=result.is_up,
            error_message=result.error_message,
        )
        logger.info(
            "checked url_id=%s url=%s up=%s status=%s ms=%s",
            row["id"], row["url"], result.is_up, result.status_code, result.response_time_ms,
        )

    # Fire all checks concurrently rather than one-by-one so a slow/dead
    # URL doesn't delay the checks for every other URL in the same cycle.
    await asyncio.gather(*(run_one(row) for row in urls), return_exceptions=True)


async def scheduler_loop(stop_event: asyncio.Event) -> None:
    async with httpx.AsyncClient() as client:
        while not stop_event.is_set():
            try:
                await check_all_urls(client)
            except Exception:
                logger.exception("scheduler cycle failed")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=CHECK_INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                pass
