"""Keenable search and fetch. Field names are the ones the map spike observed."""

import asyncio

import httpx
from keenable import Keenable

from app.config import get_settings

# The spike hit Keenable's 10 requests/s organisation limit with 8 concurrent fetches.
_LIMIT = asyncio.Semaphore(4)


class KeenableError(Exception):
    """A non-2xx answer; the message is Keenable's own, for the agent or the page to show."""


async def _post(path: str, body: dict) -> dict:
    headers = {"X-API-Key": get_settings().keenable_api_key.get_secret_value()}
    async with _LIMIT, httpx.AsyncClient(base_url="https://api.keenable.ai", timeout=25) as c:
        for attempt in range(2):
            r = await c.post(path, json=body, headers=headers)
            if r.status_code != 429 or attempt:
                if r.is_error:
                    try:
                        err = r.json()
                        msg = err.get("message") or err.get("error") or r.text
                    except ValueError:
                        msg = r.text
                    raise KeenableError(f"{r.status_code}: {str(msg)[:300]}")
                return r.json()
            await asyncio.sleep(float(r.headers.get("retry-after", "1")))
    raise AssertionError("unreachable")


async def search(
    query: str, n: int = 8, published_after: str | None = None, as_of: str | None = None
) -> list[dict]:
    """Results carry title, url, snippet, published_at, acquired_at. Dates are RFC 3339.

    With as_of, the Time Machine answers with pages acquired before that date.
    """
    req: dict = {"query": query, "max_results": n}
    if published_after:
        req["published_after"] = published_after
    if as_of:
        req["as_of"] = as_of
        body = await _post("/v1/time-machine/search", req)
    else:
        body = await _post("/v1/search", {**req, "mode": "pro"})
    return body.get("results", [])


async def fetch_page(url: str, as_of: str | None = None) -> dict:
    """The page's text, live or as captured at as_of. Fields per contracts.md 4.5."""
    req: dict = {"urls": [url], "content": {"max_chars": 200_000}}
    if as_of:
        body = await _post("/v1/time-machine/fetch", {**req, "as_of": as_of})
    else:
        body = await _post("/v1/fetch", req)
    r = (body.get("results") or [{}])[0]
    content = r.get("content") if isinstance(r.get("content"), str) else ""
    return {
        "url": r.get("url", url),
        "status": r.get("status") or ("ok" if content else "no_content"),
        "title": r.get("title"),
        "acquired_at": r.get("acquired_at"),
        "published_at": r.get("published_at"),
        "content": content,
        "truncated": bool(r.get("truncated")),
        "total_chars": r.get("total_chars") or len(content),
    }


async def fetch(url: str, prompt: str, schema: dict) -> dict:
    """One page. `content` is the raw page text; `structured` is Keenable's extraction."""
    body = await _post(
        "/v1/fetch",
        {
            "urls": [url],
            # The default 50,000-character cap cuts papers off; an arXiv PDF ran to 81,195.
            "content": {"prompt": prompt, "schema": schema, "max_chars": 200_000},
            "retrieval": {"max_age_hours": 24},
        },
    )
    results = body.get("results") or [{"url": url, "error": "empty response"}]
    return results[0]


# Monitors go through the SDK, which the monitor spike exercised; it is synchronous.


def _sdk() -> Keenable:
    return Keenable(api_key=get_settings().keenable_api_key.get_secret_value())


async def create_monitor(name: str, query: str, webhook_url: str | None) -> tuple[str, str | None]:
    """Returns the monitor id and its webhook secret, which Keenable shows only on create."""
    # Without a schedule a monitor runs only when triggered; Keenable's minimum spacing is 10m.
    kwargs: dict = {
        "name": name,
        "search": {"query": query, "max_results": 8},
        "schedule": {"type": "interval", "value": "30m"},
    }
    if webhook_url:
        kwargs["webhook"] = {"url": webhook_url, "events": ["monitor.result.found"]}
    m = await asyncio.to_thread(_sdk().monitors.create, **kwargs)
    return m.id, (m.webhook.secret if m.webhook else None)


async def trigger(monitor_id: str) -> None:
    await asyncio.to_thread(_sdk().monitors.trigger, monitor_id)


async def results(monitor_id: str, limit: int = 10) -> list:
    page = await asyncio.to_thread(_sdk().monitors.results, monitor_id, limit=limit)
    return page.data
