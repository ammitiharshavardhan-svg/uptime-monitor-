"""
FastAPI application: registers/lists/deletes monitored URLs and exposes
their latest + historical health-check data. Also owns the lifecycle of the
background scheduler (see scheduler.py).
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import AnyHttpUrl, BaseModel, Field

from . import database
from .monitor import check_url
from .scheduler import scheduler_loop

logging.basicConfig(level=logging.INFO)

_stop_event = asyncio.Event()
_scheduler_task: Optional[asyncio.Task] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    global _scheduler_task
    _scheduler_task = asyncio.create_task(scheduler_loop(_stop_event))
    yield
    _stop_event.set()
    if _scheduler_task:
        await _scheduler_task


app = FastAPI(title="Uptime Monitor API", lifespan=lifespan)

# The frontend is served from a different origin in local dev (e.g. when
# hitting the backend directly on :8000 instead of going through the
# frontend's nginx proxy on :3000), so CORS is left open. Fine for an MVP;
# would be locked down to a specific origin before any real deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AddUrlRequest(BaseModel):
    url: AnyHttpUrl
    name: Optional[str] = Field(default=None, max_length=120)


def _serialize_url(row, latest) -> dict:
    return {
        "id": row["id"],
        "url": row["url"],
        "name": row["name"],
        "created_at": row["created_at"],
        "latest_check": (
            {
                "status_code": latest["status_code"],
                "response_time_ms": latest["response_time_ms"],
                "is_up": bool(latest["is_up"]),
                "error_message": latest["error_message"],
                "checked_at": latest["checked_at"],
            }
            if latest
            else None
        ),
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/urls")
def get_urls():
    rows = database.list_urls()
    result = []
    for row in rows:
        latest = database.latest_check(row["id"])
        result.append(_serialize_url(row, latest))
    return result


@app.post("/api/urls", status_code=201)
async def create_url(payload: AddUrlRequest):
    url_str = str(payload.url)
    try:
        row = database.add_url(url_str, payload.name)
    except Exception as exc:
        # Most likely the UNIQUE constraint on `url`.
        raise HTTPException(status_code=409, detail="That URL is already being monitored.") from exc

    # Run an immediate check so the new URL doesn't sit in "pending" for up
    # to a full CHECK_INTERVAL_SECONDS before showing a real status.
    async with httpx.AsyncClient() as client:
        result = await check_url(client, url_str)
    database.record_check(
        url_id=row["id"],
        status_code=result.status_code,
        response_time_ms=result.response_time_ms,
        is_up=result.is_up,
        error_message=result.error_message,
    )

    latest = database.latest_check(row["id"])
    return _serialize_url(row, latest)


@app.post("/api/urls/{url_id}/check")
async def trigger_check(url_id: int):
    row = database.get_url(url_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown URL id")

    async with httpx.AsyncClient() as client:
        result = await check_url(client, row["url"])
    database.record_check(
        url_id=row["id"],
        status_code=result.status_code,
        response_time_ms=result.response_time_ms,
        is_up=result.is_up,
        error_message=result.error_message,
    )
    latest = database.latest_check(row["id"])
    return _serialize_url(row, latest)


@app.get("/api/urls/{url_id}/history")
def get_history(url_id: int, limit: int = 50):
    row = database.get_url(url_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown URL id")
    checks = database.list_checks(url_id, limit=limit)
    return [
        {
            "status_code": c["status_code"],
            "response_time_ms": c["response_time_ms"],
            "is_up": bool(c["is_up"]),
            "error_message": c["error_message"],
            "checked_at": c["checked_at"],
        }
        for c in checks
    ]


@app.delete("/api/urls/{url_id}", status_code=204)
def remove_url(url_id: int):
    deleted = database.delete_url(url_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Unknown URL id")
    return None
