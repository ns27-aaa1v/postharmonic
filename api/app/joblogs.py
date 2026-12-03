"""Job logs for the graph view's terminal: what each job ran and printed.

While a run is live the log is read from its sandbox VM (`/work/exp/<E>/gpu-<J>.log` for a GPU
job, `run-<J>.log` for a CPU one). When the run ends, `keep()` copies every job's log tail to
ARTIFACTS_DIR/<main run>/logs/ before the VM stops, so the terminal still opens afterwards.
"""

import re
import shlex
from pathlib import Path

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import boat
from app.config import get_settings
from app.db import get_engine
from app.models import EventRow, ProjectRow, RunRow
from app.schemas import JobLog

router = APIRouter(prefix="/api")

TAIL_BYTES = 64 * 1024
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _dir(main_run_id: str) -> Path:
    return Path(get_settings().artifacts_dir, main_run_id, "logs")


def _candidates(exp: str, job: str) -> list[str]:
    return [f"/work/exp/{exp}/gpu-{job}.log", f"/work/exp/{exp}/run-{job}.log"]


async def _tail(sid: str, paths: list[str]) -> str | None:
    for p in paths:
        code, out = await boat.exec(
            sid, f"test -f {shlex.quote(p)} && tail -c {TAIL_BYTES} {shlex.quote(p)}", timeout=15
        )
        if code == 0:
            return out
    return None


async def keep(sid: str, run_id: str, main_run_id: str, jobs: list[dict]) -> int:
    """Copies each job's log tail off the VM; returns how many were kept."""
    out = _dir(main_run_id)
    kept = 0
    for j in jobs:
        job, exp = str(j.get("job_id", "")), str(j.get("experiment_id", ""))
        if not (SAFE.match(job) and SAFE.match(exp)):
            continue
        paths = [f"/work/{j['log_path']}"] if j.get("log_path") else []
        text = await _tail(sid, paths + _candidates(exp, job))
        if text is None:
            continue
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{run_id}-{job}.log").write_text(text)
        kept += 1
    return kept


@router.get("/projects/{project_id}/jobs/{job_id}/log")
async def job_log(project_id: str, job_id: str) -> JobLog:
    """The job's command and the tail of its output, live from the VM or as kept at the end."""
    if not SAFE.match(job_id):
        raise HTTPException(404, "no such job")
    with Session(get_engine()) as s:
        if s.get(ProjectRow, project_id) is None:
            raise HTTPException(404, f"no project {project_id}")
        runs = {r.id: r for r in s.scalars(select(RunRow).where(RunRow.project_id == project_id))}
        main = next((r for r in runs.values() if r.parent_id is None), None)
        started = [
            (e.run_id, e.payload)
            for e in s.scalars(
                select(EventRow)
                .where(EventRow.run_id.in_(list(runs)), EventRow.source == "run")
                .order_by(EventRow.id)
            )
            if e.payload.get("job_id") == job_id and e.payload.get("type") == "experiment"
        ]
    if not started or main is None:
        raise HTTPException(404, f"no job {job_id} in this project")
    run_id, first = started[0]
    run = runs[run_id]
    exp = str(first.get("experiment_id", ""))
    msg = str(first.get("message", ""))
    command = msg.split(": ", 1)[1] if ": " in msg else None
    finished = any(p.get("status") in ("done", "failed") for _, p in started[1:])
    out = JobLog(
        job_id=job_id,
        experiment_id=exp,
        track=run.track,
        command=command,
        status="running" if not finished else str(started[-1][1].get("status")),
        text="",
        live=False,
    )
    kept = _dir(main.id) / f"{run_id}-{job_id}.log"
    if kept.exists():
        out.text = kept.read_text(errors="replace")
        return out
    if run.status in ("starting", "running") and run.sandbox_id and SAFE.match(exp):
        text = await _tail(run.sandbox_id, _candidates(exp, job_id))
        if text is not None:
            out.text, out.live = text, True
    return out
