"""Keenable search and fetch. Field names are the ones the map spike observed."""

import asyncio

import httpx
from keenable import Keenable

from app.config import get_settings

# The spike hit Keenable's 10 requests/s organisation limit with 8 concurrent fetches.
_LIMIT = asyncio.Semaphore(4)


async def _post(path: str, body: dict) -> dict:
    headers = {"X-API-Key": get_settings().keenable_api_key.get_secret_value()}
    async with _LIMIT, httpx.AsyncClient(base_url="https://api.keenable.ai", timeout=25) as c:
        for attempt in range(2):
            r = await c.post(path, json=body, headers=headers)
            if r.status_code != 429 or attempt:
                r.raise_for_status()
                return r.json()
            await asyncio.sleep(float(r.headers.get("retry-after", "1")))
    raise AssertionError("unreachable")


async def search(query: str, n: int = 8) -> list[dict]:
    """Results carry title, url, snippet, published_at."""
    body = await _post("/v1/search", {"query": query, "mode": "pro", "max_results": n})
    return body.get("results", [])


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
    kwargs: dict = {"name": name, "search": {"query": query, "max_results": 8}}
    if webhook_url:
        kwargs["webhook"] = {"url": webhook_url, "events": ["monitor.result.found"]}
    m = await asyncio.to_thread(_sdk().monitors.create, **kwargs)
    return m.id, (m.webhook.secret if m.webhook else None)


async def trigger(monitor_id: str) -> None:
    await asyncio.to_thread(_sdk().monitors.trigger, monitor_id)


async def results(monitor_id: str, limit: int = 10) -> list:
    page = await asyncio.to_thread(_sdk().monitors.results, monitor_id, limit=limit)
    return page.data
