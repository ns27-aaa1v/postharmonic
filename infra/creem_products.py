"""Create the credit-pack products in CREEM once, and print the PRICING__PACKS line for api/.env.

  uv run --with httpx infra/creem_products.py           test mode (test-api.creem.io), the default
  CREEM_API_BASE=https://api.creem.io/v1 uv run ...     live mode: real products, real charges

Reads CREEM_API_KEY. Refuses a live key against the test API and the reverse, so a key cannot
quietly create products in the wrong mode. Marketplace listings need no setup: the API creates one
product per listing when the owner publishes it.
"""

import json
import os
import sys

import httpx

BASE = os.environ.get("CREEM_API_BASE", "https://test-api.creem.io/v1")
PACKS = [("starter", 100, 1000), ("lab", 500, 4500)]  # id, credits, price in cents (app/config.py)


def main() -> int:
    key = os.environ["CREEM_API_KEY"]
    if ("test-api" in BASE) != key.startswith("creem_test_"):
        print(f"refused: a {'test' if key.startswith('creem_test_') else 'live'} key for {BASE}",
              file=sys.stderr)
        return 2
    c = httpx.Client(base_url=BASE, timeout=20,
                     headers={"User-Agent": "postharmonic/0.1", "x-api-key": key})
    packs = []
    for pid, credits, cents in PACKS:
        r = c.post("/products", json={
            "name": f"postharmonic {pid} pack: {credits} credits",
            "description": f"{credits} research credits for postharmonic runs",
            "price": cents, "currency": "EUR", "billing_type": "onetime",
            "tax_mode": "exclusive", "tax_category": "saas",
        })
        if r.status_code >= 300:
            print(f"create {pid} failed: {r.status_code} {r.text[:300]}", file=sys.stderr)
            return 1
        packs.append({"id": pid, "credits": credits, "price_cents": cents,
                      "creem_product_id": r.json()["id"]})
    print("PRICING__PACKS=" + json.dumps(packs, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
