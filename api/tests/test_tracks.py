"""Parallel tracks: one sandbox per hypothesis, merged into one project's findings."""

import asyncio
import io
import json
import tarfile
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import ledger, workflows
from app.db import get_engine
from app.main import app
from app.models import EventRow, ProjectRow, RunRow
from app.workflows import merge_findings, split_tracks, track_plan

PLAN = {
    "intent": "i",
    "hypotheses": [{"id": "H1", "text": "a"}, {"id": "H2", "text": "b"}, {"id": "H3", "text": "c"}],
    "experiments": [
        {"id": "E1", "hypothesis_id": "H1", "title": "x", "measures": "exact_match",
         "est_gpu_minutes": 3},
        {"id": "E2", "hypothesis_id": "H2", "title": "y", "measures": "exact_match",
         "est_gpu_minutes": 1},
    ],
    "est_credits": 10,
    "reserve_credits": 20,
    "limits": {"gpu_budget_seconds": 600},
}  # fmt: skip


def _findings(h: str, e: str, job: str) -> dict:
    return {
        "hypotheses": [{"id": h, "verdict": "supported", "evidence": f"[{e}:exact_match]"}],
        "experiments": [{"id": e, "metrics": []}],
        "report_md": f"report {h}",
        "next_directions": ["more seeds"],
        "provenance": {"jobs": [], "metrics": []},
        "media": [],
    }


def test_one_track_per_tested_hypothesis():
    # H3 has no experiment, so it gets no sandbox.
    assert split_tracks(PLAN, 3) == [["H1"], ["H2"]]
    assert split_tracks(PLAN, 1) == []
    one = {**PLAN, "experiments": PLAN["experiments"][:1]}
    assert split_tracks(one, 3) == []


def test_more_hypotheses_than_tracks_are_dealt_round_robin():
    plan = {
        **PLAN,
        "experiments": [
            {**PLAN["experiments"][0], "id": f"E{i}", "hypothesis_id": f"H{i}"} for i in (1, 2, 3)
        ],
    }
    assert split_tracks(plan, 2) == [["H1", "H3"], ["H2"]]


def test_a_track_sees_only_its_hypotheses_and_experiments():
    mine = track_plan(PLAN, ["H2"])
    assert [h["id"] for h in mine["hypotheses"]] == ["H2"]
    assert [e["id"] for e in mine["experiments"]] == ["E2"]
    assert mine["reserve_credits"] == PLAN["reserve_credits"]


def test_bundle_tells_a_track_its_part():
    project = ProjectRow(id="p", question="Q?", status="running", sources=[], plan=PLAN)
    run = RunRow(id="r1t2", track="T2", hypothesis_ids=["H2"])
    with tarfile.open(fileobj=io.BytesIO(workflows._bundle(project, "k", run, 2))) as tar:
        brief = tar.extractfile("work/BRIEF.md").read().decode()
        plan = json.loads(tar.extractfile("work/plan.json").read())
    assert "You are track T2" in brief and "one of 2 sandboxes" in brief
    assert [h["id"] for h in plan["hypotheses"]] == ["H2"]


def test_merge_keeps_every_track_verdict_and_labels_reports():
    merged = merge_findings(
        [("T1", ["H1"], _findings("H1", "E1", "J1")), ("T2", ["H2"], _findings("H2", "E2", "J1"))]
    )
    assert [h["id"] for h in merged["hypotheses"]] == ["H1", "H2"]
    assert [e["id"] for e in merged["experiments"]] == ["E1", "E2"]
    assert merged["next_directions"] == ["more seeds"]
    assert "## Track T1: H1" in merged["report_md"] and "## Track T2: H2" in merged["report_md"]


def _run_step(step, *args):
    return asyncio.run(step.__wrapped__(*args))


def test_tracks_split_budget_then_settle_once(database):
    with TestClient(app) as c:
        with Session(get_engine()) as s:
            s.add(ProjectRow(id="p1", question="q?", status="running", sources=[], plan=PLAN))
            s.add(
                RunRow(
                    id="r1",
                    project_id="p1",
                    status="starting",
                    gpu_budget_seconds=600,
                    credits_reserved=20,
                )
            )
            ledger.grant(s, 100, "ch_1", "ch_1")
            ledger.hold(s, "r1", "p1", 20)
            s.commit()
        ids = _run_step(workflows.tracks_step, "r1")
        assert ids == ["r1t1", "r1t2"]
        assert _run_step(workflows.tracks_step, "r1") == ids  # a replay creates nothing more
        with Session(get_engine()) as s:
            t1, t2 = s.get(RunRow, "r1t1"), s.get(RunRow, "r1t2")
            assert (t1.track, t1.hypothesis_ids, t1.gpu_budget_seconds) == ("T1", ["H1"], 450)
            assert (t2.track, t2.hypothesis_ids, t2.gpu_budget_seconds) == ("T2", ["H2"], 150)
            assert t1.web_token != t2.web_token
            t1.status, t1.gpu_seconds, t1.findings = "done", 120, _findings("H1", "E1", "J1")
            t2.status, t2.gpu_seconds, t2.failure = "failed", 30, "stopped at the limit"
            s.add(
                EventRow(
                    run_id="r1t2",
                    source="run",
                    seq=1,
                    ts=datetime.now(UTC),
                    payload={"type": "step"},
                )
            )
            s.commit()
        _run_step(workflows.merge_step, "r1")
        with Session(get_engine()) as s:
            run, project = s.get(RunRow, "r1"), s.get(ProjectRow, "p1")
            assert run.status == "done" and run.gpu_seconds == 150
            assert [h["id"] for h in project.findings["hypotheses"]] == ["H1"]
            held = ledger.totals(s)[1]
            assert held == 0  # the parent's hold is released once, for all tracks
            out = c.get("/api/projects/p1").json()
            assert [t["id"] for t in out["run"]["tracks"]] == ["T1", "T2"]
            assert out["run"]["tracks"][1]["failure"] == "stopped at the limit"
            events = c.get("/api/projects/p1/events").json()
            assert events[-1]["track"] == "T2"
            g = c.get("/api/projects/p1/graph").json()
            runs = {(e["source"], e["target"]) for e in g["edges"] if e["kind"] == "runs"}
            assert {("project", "sandbox:T1"), ("project", "sandbox:T2")} <= runs
            assert {("sandbox:T1", "E1"), ("sandbox:T2", "E2")} <= runs
            assert [x["id"] for x in g["sandboxes"]] == ["T1", "T2"]
            assert "tests H2" in g["sandboxes"][1]["summary"]
