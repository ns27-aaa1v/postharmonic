from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import compute, ledger
from app.db import get_engine
from app.main import app

QUEUE = "\n".join(
    [
        '{"slurm_id": "7", "name": "ph-r1t1-E1", "state": "running", "gres": "gres/shard:2",'
        ' "nodes": 1, "elapsed": "0:12", "where": "h200"}',
        '{"slurm_id": "8", "name": "ph-r1t2-E2", "state": "pending", "gres": "gres/shard:2",'
        ' "nodes": 1, "elapsed": "0:00", "where": "(Resources)"}',
        '{"slurm_id": "9", "name": "ph-r2-E1", "state": "running", "gres": "",'
        ' "nodes": 1, "elapsed": "1:02", "where": "h200"}',
        "not json",
    ]
)


def test_queue_rows_become_jobs_with_their_shares():
    jobs = compute.parse_queue(QUEUE, 4)
    assert [(j.run_id, j.experiment_id, j.state, j.shares) for j in jobs] == [
        ("r1t1", "E1", "running", 2),
        ("r1t2", "E2", "pending", 2),
        ("r2", "E1", "running", 4),  # a legacy whole-node job holds every share
    ]


def test_compute_lists_prices_and_paywalls_until_credits_cover_a_run(database, monkeypatch):
    monkeypatch.setattr(compute, "_cache", None)
    monkeypatch.setattr(compute, "_ssh_queue", lambda host, key: QUEUE)
    monkeypatch.setenv("GPU_HOST", "ph@gpu")
    monkeypatch.setenv("GPU_SSH_PRIVATE_KEY", "k")
    from app.config import get_settings

    get_settings.cache_clear()
    with TestClient(app) as c:
        out = c.get("/api/compute").json()
        assert {o["id"] for o in out["offers"]} == {"sandbox", "gpu_share", "gpu_minute"}
        assert out["unlocked"] is False and out["available_credits"] == 0
        pool = out["pool"]
        assert pool["reachable"] and pool["shares_total"] == 4 and pool["shares_busy"] == 4
        with Session(get_engine()) as s:
            ledger.grant(s, 100, "ch_1", "ch_1")
        assert c.get("/api/compute").json()["unlocked"] is True
    get_settings.cache_clear()


def test_compute_answers_when_the_gpu_box_is_down(database, monkeypatch):
    def down(host, key):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(compute, "_cache", None)
    monkeypatch.setattr(compute, "_ssh_queue", down)
    with TestClient(app) as c:
        out = c.get("/api/compute").json()
        assert out["pool"]["reachable"] is False and out["offers"]
