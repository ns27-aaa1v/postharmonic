import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.clients import creem
from app.main import app

SECRET = "whsec_test"
PACKS = [{"id": "starter", "credits": 100, "price_cents": 1000, "creem_product_id": "prod_1"}]


def _sign(body: bytes) -> str:
    return hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def _paid_event(event_id: str, product_id: str, checkout_id: str = "ch_1") -> bytes:
    # Envelope and object fields as recorded in the CREEM spike (checkout.completed).
    return json.dumps(
        {
            "id": event_id,
            "eventType": "checkout.completed",
            "created_at": 1764770000000,
            "object": {
                "id": checkout_id,
                "product": {"id": product_id},
                "customer": {"id": "cust_1"},
                "order": {"id": "ord_1", "status": "paid"},
            },
        }
    ).encode()


@pytest.fixture
def client(database, monkeypatch):
    monkeypatch.setenv("CREEM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("PRICING__PACKS", json.dumps(PACKS))
    with TestClient(app) as c:
        yield c


def _post(client, body: bytes, signature: str | None = None):
    sig = _sign(body) if signature is None else signature
    return client.post("/api/webhooks/creem", content=body, headers={"creem-signature": sig})


def test_verify_accepts_valid_and_rejects_tampered():
    body = b'{"id":"evt_1"}'
    assert creem.verify(body, _sign(body), SECRET)
    assert not creem.verify(body + b" ", _sign(body), SECRET)
    assert not creem.verify(body, "", SECRET)


def test_verify_refuses_everything_without_a_secret():
    # With an empty secret, anyone can compute the HMAC and grant themselves credits.
    body = b'{"id":"evt_1"}'
    forged = hmac.new(b"", body, hashlib.sha256).hexdigest()
    assert not creem.verify(body, forged, "")


def test_paid_checkout_grants_the_pack(client):
    assert _post(client, _paid_event("evt_1", "prod_1")).status_code == 200
    credits = client.get("/api/credits").json()
    assert credits["available"] == 100
    assert credits["ledger"][0]["creem_ref"] == "ch_1"


def test_duplicate_creem_event_grants_once(client):
    body = _paid_event("evt_1", "prod_1")
    assert _post(client, body).status_code == 200
    assert _post(client, body).status_code == 200
    # A dashboard resend gets a new event id for the same checkout.
    assert _post(client, _paid_event("evt_2", "prod_1")).status_code == 200
    assert client.get("/api/credits").json()["available"] == 100


def test_unknown_product_grants_nothing(client):
    assert _post(client, _paid_event("evt_3", "prod_unknown")).status_code == 200
    assert client.get("/api/credits").json()["available"] == 0


def test_bad_signature_is_401(client):
    assert _post(client, _paid_event("evt_4", "prod_1"), signature="00").status_code == 401
    assert client.get("/api/credits").json()["available"] == 0


def test_checkout_rejects_unknown_pack(client):
    assert client.post("/api/credits/checkout", json={"pack": "nope"}).status_code == 404
