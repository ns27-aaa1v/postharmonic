import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import fixtures, llm, routes
from app.clients import keenable
from app.db import get_engine
from app.main import app
from app.models import ProjectRow, WatchHitRow


def _result(url: str, title: str, rid: str | None = None):
    return SimpleNamespace(id=rid, url=url, title=title, published_at="2026-12-02T10:00:00Z")


@pytest.fixture
def client(database, monkeypatch):
    async def triage(question, title, text):
        return f"note on {title}"

    monkeypatch.setattr(llm, "triage", triage)
    monkeypatch.setattr(routes, "WATCH_POLLS", 1)
    with TestClient(app) as c:
        yield c


def _done_project(pid: str = "p1", monitor: str | None = "mon_1", secret: str | None = None) -> str:
    with Session(get_engine()) as s:
        s.add(
            ProjectRow(
                id=pid,
                question="Does LoRA rank matter?",
                status="done",
                sources=[],
                monitor_id=monitor,
                monitor_secret=secret,
            )
        )
        s.commit()
    return pid


def test_check_watch_stores_triaged_hits_once(client, monkeypatch):
    calls = []

    async def trigger(mid):
        calls.append(mid)

    async def results(mid, limit=10):
        return [
            _result("https://a.test/1", "New LoRA paper", "res_1"),
            _result("https://b.test/2", "Other"),
        ]

    monkeypatch.setattr(keenable, "trigger", trigger)
    monkeypatch.setattr(keenable, "results", results)
    pid = _done_project()
    p = client.post(f"/api/projects/{pid}/watch/check").json()
    assert calls == ["mon_1"]
    assert {h["title"]: h["relevance_note"] for h in p["watch"]["hits"]} == {
        "New LoRA paper": "note on New LoRA paper",
        "Other": "note on Other",
    }
    assert p["watch"]["status"] == "active" and p["watch"]["last_checked_at"]
    assert len(client.post(f"/api/projects/{pid}/watch/check").json()["watch"]["hits"]) == 2


def test_check_watch_without_a_monitor_is_409(client):
    pid = _done_project(monitor=None)
    assert client.post(f"/api/projects/{pid}/watch/check").status_code == 409


def test_follow_up_creates_a_child_project_once(client, monkeypatch):
    started = []

    async def start(pid, question):
        started.append((pid, question))

    monkeypatch.setattr(routes, "start_prepare", start)
    pid = _done_project()
    # Real hit ids are "<12-hex project id>:<24 hex>", 37 characters. SQLite ignores varchar
    # lengths and Postgres does not, so the column width is asserted directly.
    hid = "ea1d7a546837:274fd178734a0b597c485100"
    assert ProjectRow.__table__.c.origin_hit_id.type.length >= len(hid)
    with Session(get_engine()) as s:
        s.add(WatchHitRow(id=hid, project_id=pid, url="https://a.test/1", title="New LoRA paper"))
        s.commit()
    child = client.post(f"/api/watch-hits/{hid}/follow-up")
    assert child.status_code == 201
    c = child.json()
    assert (c["parent_id"], c["origin_hit_id"], c["status"]) == (pid, hid, "mapping")
    assert c["question"] == "Does LoRA rank matter? Follow-up given: New LoRA paper"
    again = client.post(f"/api/watch-hits/{hid}/follow-up").json()
    assert again["id"] == c["id"] and len(started) == 1


def test_keenable_webhook_verifies_and_stores_the_hit(client):
    import base64
    import hashlib
    import hmac
    import time

    from keenable.webhooks import verify_webhook  # noqa: F401 - the SDK the handler relies on

    secret = "whsec_" + base64.b64encode(b"k" * 24).decode()
    pid = _done_project(secret=secret)
    body = json.dumps(
        {
            "id": "evt_1",
            "type": "monitor.result.found",
            "created_at": "2026-12-03T16:00:00Z",
            "data": {
                "monitor_id": "mon_1",
                "result": {"id": "res_9", "url": "https://c.test/9", "title": "Pushed paper"},
            },
        }
    ).encode()
    ts = str(int(time.time()))
    key = base64.b64decode(secret.removeprefix("whsec_"))
    sig = base64.b64encode(hmac.new(key, f"evt_1.{ts}.".encode() + body, hashlib.sha256).digest())
    headers = {
        "webhook-id": "evt_1",
        "webhook-timestamp": ts,
        "webhook-signature": f"v1,{sig.decode()}",
    }
    assert (
        client.post(f"/api/webhooks/keenable/{pid}", content=body, headers=headers).status_code
        == 200
    )
    assert (
        client.post(f"/api/webhooks/keenable/{pid}", content=body, headers=headers).status_code
        == 200
    )
    bad = {**headers, "webhook-signature": "v1,AAAA"}
    assert (
        client.post(f"/api/webhooks/keenable/{pid}", content=body, headers=bad).status_code == 401
    )
    hits = client.get(f"/api/projects/{pid}").json()["watch"]["hits"]
    assert [(h["title"], h["relevance_note"]) for h in hits] == [
        ("Pushed paper", "note on Pushed paper")
    ]


def test_empty_monitor_falls_back_to_a_dated_search(client, monkeypatch):
    seen = {}

    async def trigger(mid):
        pass

    async def results(mid, limit=10):
        return []

    async def search(query, n=8, published_after=None):
        seen.update(query=query, published_after=published_after)
        return [
            {
                "url": "https://new.test/1",
                "title": "Fresh paper",
                "published_at": "2026-12-01T00:00:00Z",
            },
            {"url": "https://mapped.test/s1", "title": "Already mapped"},
        ]

    monkeypatch.setattr(keenable, "trigger", trigger)
    monkeypatch.setattr(keenable, "results", results)
    monkeypatch.setattr(keenable, "search", search)
    pid = _done_project()
    with Session(get_engine()) as s:
        row = s.get(ProjectRow, pid)
        row.watch_query = "LoRA rank fine-tuning"
        src = fixtures.SOURCES[0].model_dump(mode="json")
        row.sources = [{**src, "url": "https://mapped.test/s1"}]
        s.commit()
    hits = client.post(f"/api/projects/{pid}/watch/check").json()["watch"]["hits"]
    assert [(h["title"], h["found_by"]) for h in hits] == [("Fresh paper", "search")]
    assert seen["query"] == "LoRA rank fine-tuning" and seen["published_after"].startswith("20")
