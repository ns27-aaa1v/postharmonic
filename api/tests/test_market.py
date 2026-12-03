import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import market
from app.clients import creem
from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import ProjectRow, RunRow

SECRET = "whsec_test"


@pytest.fixture
def client(database, tmp_path, monkeypatch):
    monkeypatch.setenv("CREEM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://ph.example")
    get_settings.cache_clear()
    calls = {}

    async def create_product(name, description, price_cents, currency):
        calls["product"] = (name, price_cents, currency)
        return "prod_listing_1"

    async def create_product_checkout(product_id, success_url, request_id, metadata=None):
        calls["checkout"] = (product_id, success_url, request_id, metadata)
        return "https://checkout.creem.io/ch_x"

    monkeypatch.setattr(creem, "create_product", create_product)
    monkeypatch.setattr(creem, "create_product_checkout", create_product_checkout)
    market._checkouts.clear()  # every TestClient request comes from the same client address
    with TestClient(app) as c:
        c.calls = calls
        yield c


def _done_project(tmp_path, with_model=True):
    with Session(get_engine()) as s:
        s.add(
            ProjectRow(
                id="p1",
                question="Does X beat Y?",
                status="done",
                sources=[],
                findings={
                    "experiments": [
                        {
                            "id": "E1",
                            "metrics": [
                                {
                                    "id": "E1:val_loss",
                                    "name": "val_loss",
                                    "value": 2.31,
                                    "baseline": 2.4,
                                }
                            ],
                        }
                    ],
                    "hypotheses": [],
                    "report_md": "",
                    "next_directions": [],
                },
            )
        )
        s.add(
            RunRow(
                id="r1", project_id="p1", status="done", gpu_budget_seconds=600, credits_reserved=20
            )
        )
        s.commit()
    if with_model:
        d = tmp_path / "artifacts" / "r1" / "E1"
        d.mkdir(parents=True)
        (d / "artifact.tar").write_bytes(b"weights" * 100)
        (d / "artifact.json").write_text(
            json.dumps(
                {"kind": "model", "run": "r1", "name": "E1", "size": 700, "sha256": "cd" * 32}
            )
        )


def _paid(event_id, checkout_id, token, product_id="prod_listing_1"):
    body = json.dumps(
        {
            "id": event_id,
            "eventType": "checkout.completed",
            "object": {
                "id": checkout_id,
                "request_id": token,
                "product": {"id": product_id},
                "customer": {"id": "cust_9"},
                "order": {"status": "paid"},
            },
        }
    ).encode()
    sig = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"creem-signature": sig}


def test_list_buy_and_download_a_model(client, tmp_path):
    _done_project(tmp_path)
    r = client.post(
        "/api/projects/p1/listings",
        json={"experiment_id": "E1", "title": "Diff-attn TinyStories 10M", "price_cents": 500},
    )
    assert r.status_code == 201, r.text
    listing = r.json()
    assert client.calls["product"] == ("Diff-attn TinyStories 10M (E1)", 500, "EUR")
    assert listing["metrics"][0]["name"] == "val_loss" and listing["sha256"] == "cd" * 32
    assert [x["id"] for x in client.get("/api/market/listings").json()] == [listing["id"]]

    co = client.post(f"/api/market/listings/{listing['id']}/checkout").json()
    token = co["license"]
    product, success, request_id, meta = client.calls["checkout"]
    assert (product, request_id, meta) == ("prod_listing_1", token, {"license": token})
    assert success == f"https://ph.example/market/{listing['id']}?license={token}"

    dl = f"/api/market/listings/{listing['id']}/download?license={token}"
    assert client.get(dl).status_code == 403  # not paid yet
    assert client.get(f"/api/market/licenses/{token}").json()["status"] == "pending"

    body, headers = _paid("evt_1", "ch_1", token)
    assert client.post("/api/webhooks/creem", content=body, headers=headers).json() == {
        "status": "licensed"
    }
    lic = client.get(f"/api/market/licenses/{token}").json()
    assert lic["status"] == "paid" and lic["download_url"] == dl
    got = client.get(dl)
    assert got.status_code == 200 and got.content == b"weights" * 100

    # A resend of the same checkout under a new event id changes nothing.
    body, headers = _paid("evt_2", "ch_1", token)
    assert client.post("/api/webhooks/creem", content=body, headers=headers).json() == {
        "status": "duplicate"
    }


def test_a_license_only_opens_its_own_listing(client, tmp_path):
    _done_project(tmp_path)
    lid = client.post(
        "/api/projects/p1/listings",
        json={"experiment_id": "E1", "title": "Model", "price_cents": 500},
    ).json()["id"]
    token = client.post(f"/api/market/listings/{lid}/checkout").json()["license"]
    assert client.get(f"/api/market/listings/other/download?license={token}").status_code == 403
    assert client.get(f"/api/market/listings/{lid}/download?license=forged").status_code == 403


def test_checkout_is_rate_limited_per_client(client, tmp_path):
    _done_project(tmp_path)
    lid = client.post(
        "/api/projects/p1/listings",
        json={"experiment_id": "E1", "title": "Model", "price_cents": 500},
    ).json()["id"]
    codes = [client.post(f"/api/market/listings/{lid}/checkout").status_code for _ in range(6)]
    assert codes == [200] * market.CHECKOUTS_PER_MINUTE + [429]


def test_listing_needs_a_finished_run_with_a_saved_model(client, tmp_path):
    _done_project(tmp_path, with_model=False)
    r = client.post(
        "/api/projects/p1/listings",
        json={"experiment_id": "E1", "title": "Model", "price_cents": 500},
    )
    assert r.status_code == 404
    assert "product" not in client.calls  # no CREEM product for a model that does not exist
    assert (
        client.post(
            "/api/projects/p1/listings",
            json={"experiment_id": "E1", "title": "Model", "price_cents": 50},
        ).status_code
        == 422
    )
