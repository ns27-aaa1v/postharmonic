"""CREEM test-mode spike: products, checkout, webhook endpoint, customer credits.

Run: python3 api/scripts/spike_creem.py   (reads CREEM_API_KEY from api/.env; never prints it)
"""
import hashlib
import hmac
import json
import pathlib
import urllib.error
import urllib.request

BASE = "https://test-api.creem.io/v1"
ENV = pathlib.Path(__file__).resolve().parents[1] / ".env"
KEY = next(
    l.split("=", 1)[1].strip()
    for l in ENV.read_text().splitlines()
    if l.startswith("CREEM_API_KEY=")
)


def call(method, path, body=None, headers=None):
    h = {"x-api-key": KEY, "User-Agent": "postharmonic-spike/0.1", "Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(BASE + path, method=method, headers=h, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        out = json.loads(raw)
    except ValueError:
        out = raw.decode()[:300]
    shown = json.loads(json.dumps(out)) if not isinstance(out, str) else out
    if isinstance(shown, dict) and "secret" in shown:
        shown["secret"] = "<redacted>"
    print(f"\n{method} {path} -> HTTP {status}\n  req: {json.dumps(body)}\n  res: {json.dumps(shown)[:1800]}")
    return status, out


def product(name, cents, credits, ext):
    return {
        "name": name,
        "description": f"{credits} postharmonic credits",
        "price": cents,
        "currency": "EUR",
        "billing_type": "onetime",
        "tax_mode": "inclusive",
        "tax_category": "saas",
        "external_id": ext,
        "features": [
            {
                "type": "customerCredits",
                "description": f"{credits} credits",
                "customer_credits": {"amount": str(credits), "unit_label": "credits"},
            }
        ],
    }


def main():
    _, starter = call("POST", "/products", product("postharmonic starter", 1000, 100, "ph-starter"))
    _, lab = call("POST", "/products", product("postharmonic lab", 4500, 500, "ph-lab"))
    call("POST", "/checkouts", {
        "product_id": starter["id"],
        "request_id": "spike-1",
        "success_url": "http://localhost:5173/credits/return?project=test",
        "metadata": {"project": "test"},
    })
    _, wh = call("POST", "/webhooks", {"url": "https://example.com/webhooks/creem", "name": "postharmonic spike", "events": ["checkout.completed", "credits.granted", "credits.consumed"]})
    if isinstance(wh, dict) and wh.get("secret"):
        sig = hmac.new(wh["secret"].encode(), b"{}", hashlib.sha256).hexdigest()
        print("  (local HMAC-SHA256 hex of '{}' computed OK, len", len(sig), ")")
        call("GET", f"/webhooks/{wh['id']}/secret")
    call("GET", "/webhooks")
    _, cust = call("POST", "/customers", {"email": "spike+ph@example.com", "name": "Spike Tester", "external_id": "ph-user-1"})
    cid = cust.get("id") if isinstance(cust, dict) else None
    if not cid:
        return
    _, acct = call("POST", "/customer-credits/accounts", {"customer_id": cid, "name": "default", "unit_label": "credits"})
    aid = acct.get("id")
    if not aid:
        return
    call("POST", f"/customer-credits/accounts/{aid}/credit", {"amount": "100", "reference": "spike-grant-1", "idempotency_key": "spike-grant-1"})
    call("POST", f"/customer-credits/accounts/{aid}/credit", {"amount": "100", "reference": "spike-grant-1", "idempotency_key": "spike-grant-1"})  # replay
    call("GET", f"/customer-credits/accounts/{aid}/balance")
    call("POST", f"/customer-credits/accounts/{aid}/debit", {"amount": "30", "reference": "spike-job-1", "idempotency_key": "spike-job-1"})
    call("POST", f"/customer-credits/accounts/{aid}/debit", {"amount": "30", "reference": "spike-job-1", "idempotency_key": "spike-job-1"})  # replay
    call("GET", f"/customer-credits/accounts/{aid}/balance")
    call("POST", f"/customer-credits/accounts/{aid}/debit", {"amount": "9999", "reference": "spike-job-2", "idempotency_key": "spike-job-2"})  # overdraw
    call("GET", f"/customer-credits/accounts/{aid}/entries")
    call("GET", "/customer-credits/transactions?reference=spike-job-1")


if __name__ == "__main__":
    main()
