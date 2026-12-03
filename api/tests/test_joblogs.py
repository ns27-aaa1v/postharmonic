import asyncio
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import joblogs
from app.db import get_engine
from app.main import app
from app.models import EventRow, ProjectRow, RunRow


def _project(status: str = "running") -> None:
    with Session(get_engine()) as s:
        s.add(ProjectRow(id="p1", question="q?", status="running", sources=[]))
        s.add(
            RunRow(
                id="r1",
                project_id="p1",
                status=status,
                sandbox_id="sb1",
                gpu_budget_seconds=600,
                credits_reserved=10,
            )
        )
        s.add(
            EventRow(
                run_id="r1",
                source="run",
                seq=1,
                ts=datetime.now(UTC),
                payload={
                    "type": "experiment",
                    "job_id": "J1",
                    "experiment_id": "E1",
                    "status": "running",
                    "message": "J1 GPU job started: bash mj.sh --render mj.json",
                },
            )
        )
        s.commit()


def test_live_log_comes_from_the_vm(database, monkeypatch):
    calls = []

    async def fake_exec(sid, command, **kw):
        calls.append((sid, command))
        return (0, "step 1\nstep 2\n") if "gpu-J1.log" in command else (1, "")

    monkeypatch.setattr(joblogs.boat, "exec", fake_exec)
    with TestClient(app) as c:
        _project()
        out = c.get("/api/projects/p1/jobs/J1/log").json()
    assert out["command"] == "bash mj.sh --render mj.json"
    assert out["live"] is True and out["status"] == "running"
    assert out["text"] == "step 1\nstep 2\n"
    assert calls[0][0] == "sb1"


def test_kept_log_is_served_after_the_run(database, monkeypatch, tmp_path):
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()

    async def fake_exec(sid, command, **kw):
        return (0, "final output\n") if "/work/exp/E1/gpu-J1.log" in command else (1, "")

    monkeypatch.setattr(joblogs.boat, "exec", fake_exec)
    with TestClient(app) as c:
        _project(status="done")
        kept = asyncio.run(
            joblogs.keep("sb1", "r1", "r1", [{"job_id": "J1", "experiment_id": "E1"}])
        )
        assert kept == 1

        async def gone(*a, **kw):
            raise AssertionError("a finished run must not touch the VM")

        monkeypatch.setattr(joblogs.boat, "exec", gone)
        out = c.get("/api/projects/p1/jobs/J1/log").json()
        assert out["text"] == "final output\n" and out["live"] is False
        assert c.get("/api/projects/p1/jobs/J9/log").status_code == 404
        assert c.get("/api/projects/p1/jobs/..%2Fx/log").status_code == 404
    get_settings.cache_clear()


def test_live_frame_comes_from_the_sandbox(database, monkeypatch):
    import base64

    jpeg = b"\xff\xd8\xff\xe0fakejpeg"

    async def fake_exec(sid, command, **kw):
        assert "live.jpg" in command
        return 0, base64.b64encode(jpeg).decode()

    monkeypatch.setattr(joblogs.boat, "exec", fake_exec)
    with TestClient(app) as c:
        _project()
        r = c.get("/api/projects/p1/sandboxes/T1/frame")
        assert r.status_code == 200 and r.content == jpeg
        assert r.headers["content-type"] == "image/jpeg"
        assert c.get("/api/projects/p1/sandboxes/T2/frame").status_code == 404
