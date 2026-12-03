"""CREEM test-mode calls. Paths and fields are the ones the CREEM spike verified."""

import hashlib
import hmac

import httpx

from app.config import Pack, get_settings

# CREEM answers 403 to Python's default user agent.
_UA = {"User-Agent": "postharmonic/0.1"}


def verify(raw: bytes, signature: str, secret: str) -> bool:
    # No secret configured means no delivery can be trusted: an empty-key HMAC is public.
    if not secret:
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


def _client() -> httpx.AsyncClient:
    st = get_settings()
    return httpx.AsyncClient(
        base_url=st.creem_api_base,
        headers={**_UA, "x-api-key": st.creem_api_key.get_secret_value()},
        timeout=15,
    )


async def create_product(name: str, description: str, price_cents: int, currency: str) -> str:
    """A one-time-payment product, one per marketplace listing. Returns its CREEM id."""
    body = {
        "name": name,
        "description": description or name,
        "price": price_cents,
        "currency": currency,
        "billing_type": "onetime",
        "tax_mode": "exclusive",
        "tax_category": "saas",
    }
    async with _client() as c:
        r = await c.post("/products", json=body)
        r.raise_for_status()
        return r.json()["id"]


async def create_product_checkout(
    product_id: str, success_url: str, request_id: str, metadata: dict | None = None
) -> str:
    body = {"product_id": product_id, "success_url": success_url, "request_id": request_id}
    if metadata:
        body["metadata"] = metadata
    async with _client() as c:
        r = await c.post("/checkouts", json=body)
        r.raise_for_status()
        return r.json()["checkout_url"]


async def create_checkout(pack: Pack, success_url: str, request_id: str) -> str:
    body = {
        "product_id": pack.creem_product_id,
        "success_url": success_url,
        "request_id": request_id,
    }
    async with _client() as c:
        r = await c.post("/checkouts", json=body)
        r.raise_for_status()
        return r.json()["checkout_url"]


async def consume(customer_id: str, credits: int, key: str) -> str | None:
    """Debit the customer's default credits account. Returns the CREEM transaction id.

    CREEM's product feature grants the credits on purchase, so only the debit is ours.
    A replayed idempotency key returns the original transaction, so retries are safe.
    """
    if not get_settings().creem_credits_api or credits <= 0:
        return None
    async with _client() as c:
        r = await c.get("/customer-credits/accounts", params={"customer": customer_id})
        r.raise_for_status()
        body = r.json()
        accounts = body.get("items", body) if isinstance(body, dict) else body
        account = next(a for a in accounts if a.get("name") == "default")
        r = await c.post(
            f"/customer-credits/accounts/{account['id']}/debit",
            json={"amount": str(credits), "reference": key, "idempotency_key": key},
        )
        r.raise_for_status()
        return r.json()["id"]
