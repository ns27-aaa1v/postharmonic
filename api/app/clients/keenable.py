"""Keenable search and fetch. Field names are the ones the map spike observed."""

import asyncio

import httpx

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
