

import time
from dataclasses import dataclass

import httpx

REQUEST_TIMEOUT_SECONDS = 10.0


@dataclass
class CheckResult:
    status_code: int | None
    response_time_ms: int | None
    is_up: bool
    error_message: str | None


async def check_url(client: httpx.AsyncClient, url: str) -> CheckResult:
    """
    Perform a single health check against `url`.

    "Up" is defined as: the server responded with any HTTP status code
    before the timeout elapsed. A 4xx/5xx still means the server is alive,
    so we treat anything with a status code as reachable, and surface the
    code itself so the dashboard can show it. Network failures, DNS
    failures, and timeouts are treated as "down".
    """
    start = time.perf_counter()
    try:
        response = await client.get(
            url,
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=True,
        )
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return CheckResult(
            status_code=response.status_code,
            response_time_ms=elapsed_ms,
            is_up=True,
            error_message=None,
        )
    except httpx.TimeoutException:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return CheckResult(
            status_code=None,
            response_time_ms=elapsed_ms,
            is_up=False,
            error_message="Request timed out",
        )
    except httpx.RequestError as exc:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return CheckResult(
            status_code=None,
            response_time_ms=elapsed_ms,
            is_up=False,
            error_message=str(exc) or exc.__class__.__name__,
        )
