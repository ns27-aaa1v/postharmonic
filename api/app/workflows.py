"""Durable workflows (DBOS). Workflow bodies hold no I/O; every call to the outside is a step,
and every step is safe to re-run after a restart."""

import asyncio
import base64
import hashlib
import io
import json
import secrets
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from dbos import DBOS, SetWorkflowID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import artifacts, joblogs, ledger, media, pricing, runlog
from app.clients import boat, creem, keenable
from app.config import get_settings
from app.db import get_engine
from app.llm import PlanDraft, make_plan, score_relevance, watch_topic, write_queries
from app.models import EventRow, ProjectRow, RunRow
from app.schemas import Findings, Limits, Plan, Source
from app.sources import fulltext_urls, quote_in, read_depth

MAX_SOURCES = 8
MIN_SOURCES = 3
MIN_RELEVANCE = 4
PER_HOST = 2

EXTRACT_PROMPT = (
    "From the paper's body, not its abstract: its main claim, its method, its key numbers "
    "from the results, and one sentence quoted verbatim from the results or method section."
)
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("claim", "method", "key_numbers", "quote")},
    "required": ["claim", "method", "key_numbers", "quote"],
}


def to_plan(draft: PlanDraft) -> Plan:
    p = pricing._p()
    minutes = sum(e.est_gpu_minutes for e in draft.experiments)
    reserve = pricing.reserve_credits(minutes)
    return Plan(
        intent=draft.intent,
        hypotheses=draft.hypotheses,
        experiments=draft.experiments,
        est_credits=p.base_credits + p.gpu_minute_credits * minutes,
        reserve_credits=reserve,
        limits=Limits(gpu_budget_seconds=pricing.gpu_budget_seconds(reserve)),
    )


def _update(project_id: str, **fields) -> None:
    with Session(get_engine()) as s:
        row = s.get(ProjectRow, project_id)
        for k, v in fields.items():
            setattr(row, k, v)
        s.commit()


def _pick_urls(hits: list[dict]) -> list[dict]:
    """Rank order, unique URLs, at most PER_HOST per host (the spike got 3 pages of one repo)."""
    seen, per_host, out = set(), {}, []
    for h in hits:
        url, host = h["url"], urlparse(h["url"]).netloc
        if url in seen or per_host.get(host, 0) >= PER_HOST:
            continue
        seen.add(url)
        per_host[host] = per_host.get(host, 0) + 1
        out.append(h)
    return out[: MAX_SOURCES + 4]  # spares, for pages that fail to fetch


async def _read(hit: dict) -> tuple[dict, str] | None:
    """Fetch the full text, trying each candidate URL until one reads as a full paper."""
    best: tuple[dict, str, str] | None = None
    for url in fulltext_urls(hit["url"]):
        try:
            r = await keenable.fetch(url, EXTRACT_PROMPT, EXTRACT_SCHEMA)
        except Exception:  # noqa: BLE001 - a failed candidate falls through to the next
            continue
        text = r.get("content") if isinstance(r.get("content"), str) else ""
        if r.get("error") or not text:
            continue
        if best is None or len(text) > len(best[1]):
            best = (r, text, url)
        if read_depth(text)[1] == "full":
            break
    if best is None:
        return None
    r, text, url = best
    extracted = r.get("structured") if isinstance(r.get("structured"), dict) else {}
    sections, depth = read_depth(text)
    quote = str(extracted.get("quote", ""))
    source = {
        "url": hit["url"],
        "title": r.get("title") or hit.get("title") or hit["url"],
        "published_at": hit.get("published_at"),
        "claim": str(extracted.get("claim", "")),
        "method": str(extracted.get("method", "")),
        "key_numbers": str(extracted.get("key_numbers", "")),
        "quote": quote,
        "fetched_url": url,
        "chars": len(text),
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "sections_found": sections,
        "read_depth": depth,
        "quote_verified": quote_in(quote, text),
    }
    return source, text


@DBOS.step()
async def map_step(project_id: str, question: str) -> list[dict]:
    queries = await write_queries(question)
    results = await asyncio.gather(*(keenable.search(q, 8) for q in queries))
    hits = _pick_urls([h for rs in results for h in rs])
    read = [x for x in await asyncio.gather(*(_read(h) for h in hits)) if x][:MAX_SOURCES]
    if len(read) < MIN_SOURCES:
        raise RuntimeError(f"only {len(read)} sources could be read; at least {MIN_SOURCES} needed")
    drafts = [Source(id=f"S{i}", **src) for i, (src, _) in enumerate(read, start=1)]
    scores = await score_relevance(question, drafts)
    ranked = sorted(zip(scores, read, strict=True), key=lambda x: -x[0])
    kept = [x for x in ranked if x[0] >= MIN_RELEVANCE] or ranked[:MIN_SOURCES]
    if len(kept) < MIN_SOURCES:
        kept = ranked[:MIN_SOURCES]
    sources, papers = [], {}
    for i, (score, (src, text)) in enumerate(kept, start=1):
        sid = f"S{i}"
        sources.append(Source(id=sid, relevance=score, **src).model_dump(mode="json"))
        papers[sid] = text
    _update(project_id, sources=sources, papers=papers, status="planning")
    return sources


@DBOS.step()
async def plan_step(project_id: str, question: str, sources: list[dict]) -> dict:
    draft = await make_plan(question, [Source.model_validate(s) for s in sources])
    plan = to_plan(draft).model_dump(mode="json")
    _update(project_id, plan=plan, status="planned")
    return plan


@DBOS.step()
async def fail_step(project_id: str, stage: str, service: str, message: str) -> None:
    _update(
        project_id,
        status="failed",
        failure={"stage": stage, "service": service, "message": message},
    )


@DBOS.workflow()
async def prepare_project(project_id: str, question: str) -> None:
    try:
        sources = await map_step(project_id, question)
    except Exception as e:  # noqa: BLE001 - every failure is shown on the page
        await fail_step(project_id, "map", type(e).__name__, str(e)[:300])
        return
    try:
        await plan_step(project_id, question, sources)
    except Exception as e:  # noqa: BLE001
        await fail_step(project_id, "plan", type(e).__name__, str(e)[:300])


# The run (contracts.md 2 and 5.3). The API owns the clock: the wall-clock cap and the
# no-progress kill are decided here, outside the VM, so the agent cannot talk past them.

HARNESS = Path(__file__).resolve().parents[2] / "harness"
POLL_WINDOW_S = 30
NO_PROGRESS_S = 8 * 60


def _run(s: Session, run_id: str) -> RunRow:
    return s.get(RunRow, run_id)


def split_tracks(plan: dict, max_tracks: int) -> list[list[str]]:
    """Hypothesis ids per parallel track: one hypothesis (with its own experiments) per sandbox,
    dealt round-robin when there are more hypotheses than tracks. Under two tracks, none."""
    hyps = [h["id"] for h in plan.get("hypotheses", [])]
    tested = {e["hypothesis_id"] for e in plan.get("experiments", [])}
    hyps = [h for h in hyps if h in tested]
    n = min(len(hyps), max_tracks)
    if n < 2:
        return []
    return [hyps[i::n] for i in range(n)]


def track_plan(plan: dict, hypothesis_ids: list[str]) -> dict:
    """The plan as one track sees it: only its hypotheses and their experiments, ids unchanged."""
    keep = set(hypothesis_ids)
    return {
        **plan,
        "hypotheses": [h for h in plan["hypotheses"] if h["id"] in keep],
        "experiments": [e for e in plan["experiments"] if e["hypothesis_id"] in keep],
    }


def _track_note(track: str, hypothesis_ids: list[str], others: int) -> str:
    return (
        f"> **You are track {track}**, one of {others + 1} sandboxes working on this question in "
        f"parallel. You test only {', '.join(hypothesis_ids)}; plan.json lists only your "
        "hypotheses and experiments, and the other tracks test the rest. Give verdicts only for "
        "yours.\n\n"
    )


def _bundle(
    project: ProjectRow, gpu_key: str, run: RunRow | None = None, n_tracks: int = 0
) -> bytes:
    """One gzip tar: the harness under harness/, the run's files under work/."""
    files: dict[str, bytes] = {}
    for name in ("ph", "run.sh", "bootstrap.sh", "guard", "settings.json"):
        files[f"harness/{name}"] = (HARNESS / name).read_bytes()
    brief = (HARNESS / "BRIEF.md").read_text().replace("{question}", project.question)
    plan = project.plan
    if run is not None and run.track:
        plan = track_plan(plan, run.hypothesis_ids)
        brief = _track_note(run.track, run.hypothesis_ids, n_tracks - 1) + brief
    files["work/BRIEF.md"] = brief.encode()
    files["work/plan.json"] = json.dumps(plan, indent=1).encode()
    files["work/sources.json"] = json.dumps(project.sources, indent=1).encode()
    for sid, text in (project.papers or {}).items():
        files[f"work/papers/{sid}.md"] = text.encode()
    for f in (HARNESS / "templates").iterdir():
        files[f"work/templates/{f.name}"] = f.read_bytes()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.startswith("harness/") else 0o644
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def gpu_key_file(key: str) -> str:
    """The key as OpenSSH reads it. .env loaders strip the final newline, and without it ssh
    fails with 'Load key ...: error in libcrypto' (found by the end-to-end check on 3 Dec)."""
    return key.strip() + "\n"


@DBOS.step()
async def launch_step(run_id: str) -> str:
    st = get_settings()
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        sid = run.sandbox_id
        if sid is None:
            # Stored before anything else, so a re-run of this step reuses the VM.
            sid = await boat.create({"postharmonic-run": run_id})
            run.sandbox_id = sid
            s.commit()
        project = s.get(ProjectRow, run.project_id)
        n_tracks = (
            len(s.scalars(select(RunRow.id).where(RunRow.parent_id == run.parent_id)).all())
            if run.parent_id
            else 0
        )
        bundle = _bundle(project, st.gpu_ssh_private_key.get_secret_value(), run, n_tracks)
        budget = run.gpu_budget_seconds
        web_token = run.web_token or ""
    code, _ = await boat.exec(sid, "test -e /work/agent.jsonl", timeout=10)
    if code == 0:
        return sid  # already started by an earlier attempt
    await boat.upload(sid, "/tmp/ph.tgz", bundle)
    key_b64 = base64.b64encode(
        gpu_key_file(st.gpu_ssh_private_key.get_secret_value()).encode()
    ).decode()
    code, out = await boat.exec(
        sid,
        "set -e; rm -rf /tmp/ph && mkdir -p /tmp/ph && tar -xzf /tmp/ph.tgz -C /tmp/ph"
        " && cd /tmp/ph/harness && bash bootstrap.sh"
        " && cp -r /tmp/ph/work/. /work/ && chown -R ph:ph /work",
        env={"PH_GPU_KEY_B64": key_b64},
        timeout=180,
    )
    if code != 0:
        raise RuntimeError(f"bootstrap failed ({code}): {out[-300:]}")
    await boat.start_detached(
        sid,
        "/opt/ph/run.sh",
        user="ph",
        env={
            "PH_RUN_ID": run_id,
            "PH_GPU_HOST": st.gpu_host,
            "PH_GPU_KEY": "/home/ph/.ssh/gpu",
            "PH_GPU_BUDGET_S": str(budget),
            "PH_MODEL": st.agent_model,
            "PH_MAX_TURNS": str(st.agent_max_turns),
            "ANTHROPIC_API_KEY": st.anthropic_api_key.get_secret_value(),
            "PH_API_URL": st.public_base_url,
            "PH_RUN_TOKEN": web_token,
            # A track's GPU jobs take its slice of the pool; a single run takes whole GPUs, so it
            # sends no shares at all, as before tracks existed.
            **({"PH_GPU_SHARES": str(max(1, st.gpu_shares // n_tracks))} if n_tracks else {}),
        },
    )
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        run.status = "running"
        run.last_event_at = datetime.now(UTC)
        s.commit()
    return sid


async def _ingest(sid: str, run_id: str, name: str, source: str) -> list[dict]:
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        offset = run.agent_offset if source == "agent" else run.events_offset
    chunk = await boat.read_file(sid, f"/work/{name}", offset)
    lines, used = runlog.split_complete_lines(chunk)
    if not used:
        return []
    events = runlog.parse(lines)
    now = datetime.now(UTC)
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        seq = run.agent_seq if source == "agent" else run.events_seq
        for e in events:
            seq += 1
            s.add(EventRow(run_id=run_id, source=source, seq=seq, ts=now, payload=e))
        if source == "agent":
            run.agent_offset, run.agent_seq = offset + used, seq
        else:
            run.events_offset, run.events_seq = offset + used, seq
        if events:
            run.last_event_at = now
        s.commit()
    return events


@DBOS.step()
async def poll_step(run_id: str) -> dict:
    """Reads new lines for up to POLL_WINDOW_S. Returns done, and the seconds since start and
    since the last job or metric, so the workflow can apply the caps without reading a clock."""
    with Session(get_engine()) as s:
        sid = _run(s, run_id).sandbox_id
    done = False
    deadline = time.monotonic() + POLL_WINDOW_S
    while time.monotonic() < deadline and not done:
        await _ingest(sid, run_id, "agent.jsonl", "agent")
        new = await _ingest(sid, run_id, "events.jsonl", "run")
        done = any(e.get("type") == "done" for e in new)
        if not done:
            await asyncio.sleep(3)
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        rows = s.scalars(
            select(EventRow.payload).where(EventRow.run_id == run_id, EventRow.source == "run")
        ).all()
        exps = runlog.fold(list(rows))
        run.experiments = [x.model_dump(mode="json") for x in exps]
        run.gpu_seconds = sum(x.gpu_seconds for x in exps)
        progress = [
            r
            for r in s.scalars(
                select(EventRow).where(EventRow.run_id == run_id, EventRow.source == "run")
            ).all()
            if r.payload.get("type") in ("experiment", "metric", "heartbeat")
        ]
        last = max((r.ts for r in progress), default=run.started_at)
        if run.parent_id:
            _roll_up(s, run.parent_id)
        s.commit()
        now = datetime.now(UTC)
        return {
            "done": done,
            "elapsed": (now - _aware(run.started_at)).total_seconds(),
            "idle": (now - _aware(last)).total_seconds(),
        }


def _roll_up(s: Session, parent_id: str) -> None:
    """The parent run's experiments, GPU time and last event, summed over its tracks."""
    parent = _run(s, parent_id)
    tracks = s.scalars(select(RunRow).where(RunRow.parent_id == parent_id)).all()
    parent.experiments = [x for t in tracks for x in (t.experiments or [])]
    parent.gpu_seconds = sum(t.gpu_seconds or 0 for t in tracks)
    seen = [t.last_event_at for t in tracks if t.last_event_at]
    if seen:
        parent.last_event_at = max(seen)
    if parent.status == "starting" and any(t.status == "running" for t in tracks):
        parent.status = "running"


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)  # SQLite drops the zone


async def _read_all(sid: str, path: str) -> bytes:
    out, offset = b"", 0
    while True:
        chunk = await boat.read_file(sid, path, offset)
        out += chunk
        offset += len(chunk)
        if len(chunk) < 262144:
            return out


async def _gather(run_id: str, stop_reason: str | None):
    """A run's findings from its VM (or None), the failure to record, and its stored media."""
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        sid, project_id = run.sandbox_id, run.project_id
        recorded = list(
            s.scalars(
                select(EventRow.payload)
                .where(EventRow.run_id == run_id, EventRow.source == "run")
                .order_by(EventRow.id)
            )
        )
    findings, failure = None, None
    try:
        raw_results = await _read_all(sid, "/work/results.json")
        report = (await _read_all(sid, "/work/report.md")).decode(errors="replace")
        jobs = runlog.parse(
            runlog.split_complete_lines(await _read_all(sid, "/work/jobs.jsonl"))[0]
        )
        findings = runlog.findings_from(json.loads(raw_results), report, jobs, recorded)
    except (ValueError, KeyError) as e:
        failure = {
            "stage": "run",
            "service": "harness",
            "message": f"invalid results.json: {str(e)[:200]}",
        }
    try:  # the graph view's terminals; a log that cannot be kept never fails a run
        logged = runlog.parse(
            runlog.split_complete_lines(await _read_all(sid, "/work/jobs.jsonl"))[0]
        )
        with Session(get_engine()) as s:
            r = _run(s, run_id)
            main_id = r.parent_id or run_id
        await joblogs.keep(sid, run_id, main_id, logged)
    except Exception as e:  # noqa: BLE001
        DBOS.logger.warning(f"run {run_id}: job logs not kept: {e!r}")
    videos: list[media.Video] = []
    if findings is not None:
        try:
            videos = await media.collect(sid, jobs)
        except Exception as e:  # noqa: BLE001 - a video that cannot be copied never fails a run
            DBOS.logger.warning(f"run {run_id}: videos not copied: {e!r}")
    if stop_reason:
        failure = {"stage": "run", "service": "harness", "message": stop_reason}
    if findings is not None:
        with Session(get_engine()) as s:
            findings.media = media.store(s, project_id, run_id, videos)
            s.commit()
    return findings, failure


@DBOS.step()
async def finish_step(run_id: str, stop_reason: str | None) -> None:
    findings, failure = await _gather(run_id, stop_reason)
    finished = findings is not None and not stop_reason
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        project_id = run.project_id
        project = s.get(ProjectRow, project_id)
        charge = pricing.charge(run.gpu_seconds, finished, run.credits_reserved)
        ledger.settle(s, run_id, project_id, charge, run.credits_reserved)
        customer = ledger.last_customer(s)
        run.status = "done" if finished else "failed"
        run.ended_at = datetime.now(UTC)
        run.credits_charged = charge
        project.status = "done" if finished else "failed"
        project.failure = failure
        if findings is not None:
            project.findings = findings.model_dump(mode="json")
        s.commit()
    await _consume(run_id, customer, charge)


async def _consume(run_id: str, customer: str | None, charge: int) -> None:
    if customer:
        ref = await creem.consume(customer, charge, f"{run_id}:settle")
        with Session(get_engine()) as s:
            _run(s, run_id).creem_debit_ref = ref
            s.commit()


@DBOS.step()
async def collect_step(run_id: str) -> list[dict]:
    """Copies the run's finished experiments' out/ (weights, metrics) from the GPU box to
    ARTIFACTS_DIR. Reads jobs.jsonl from the VM, so it runs before stop_step. A track's models
    are filed under its parent run, where listings look for them."""
    st = get_settings()
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        sid, dest = run.sandbox_id, run.parent_id or run_id
    jobs = runlog.parse(runlog.split_complete_lines(await _read_all(sid, "/work/jobs.jsonl"))[0])
    return await asyncio.to_thread(
        artifacts.collect_run,
        st.gpu_host,
        st.gpu_ssh_private_key.get_secret_value(),
        run_id,
        jobs,
        st.artifacts_dir,
        dest,
    )


@DBOS.step()
async def stop_step(run_id: str) -> None:
    with Session(get_engine()) as s:
        sid = _run(s, run_id).sandbox_id
    if sid:
        await boat.stop(sid)


async def create_watch(project_id: str) -> None:
    """A Keenable monitor on a short topic; the full question as its query found nothing."""
    with Session(get_engine()) as s:
        project = s.get(ProjectRow, project_id)
        if project.monitor_id:
            return
        question = project.question
    query = await watch_topic(question)
    base = get_settings().public_base_url
    # Keenable delivers only to HTTPS; without it, "check now" polls instead.
    hook = f"{base}/api/webhooks/keenable/{project_id}" if base.startswith("https://") else None
    monitor_id, secret = await keenable.create_monitor(f"postharmonic-{project_id}", query, hook)
    with Session(get_engine()) as s:
        project = s.get(ProjectRow, project_id)
        project.monitor_id, project.monitor_secret = monitor_id, secret
        project.watch_query = query
        s.commit()


@DBOS.step()
async def create_monitor_step(run_id: str) -> None:
    """The watch starts once the run has findings."""
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        if run.status != "done":
            return
        project_id = run.project_id
    await create_watch(project_id)


async def _drive(run_id: str) -> str | None:
    """Starts the run's VM and polls it until done or a cap; returns why it was stopped, if."""
    cap = get_settings().run_cap_seconds
    try:
        await launch_step(run_id)
        while True:
            state = await poll_step(run_id)
            if state["done"]:
                return None
            if state["elapsed"] > cap:
                return f"stopped at the {cap // 60}-minute wall-clock limit"
            if state["idle"] > NO_PROGRESS_S:
                return f"stopped after {NO_PROGRESS_S // 60} minutes without a job or metric"
    except Exception as e:  # noqa: BLE001 - the run still settles and the VM still stops
        return f"run failed: {type(e).__name__}: {str(e)[:200]}"


async def _collect_and_stop(run_id: str) -> None:
    try:
        collected = await collect_step(run_id)
        DBOS.logger.info(f"collected {len(collected)} artifacts for {run_id}")
    except Exception:  # noqa: BLE001 - a failed copy must not fail a finished run or keep the VM up
        DBOS.logger.exception("collecting artifacts failed")
    await stop_step(run_id)


@DBOS.step()
async def tracks_step(run_id: str) -> list[str]:
    """Creates one run per parallel track (idempotent); returns their ids, or [] for one VM."""
    st = get_settings()
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        existing = s.scalars(
            select(RunRow.id).where(RunRow.parent_id == run_id).order_by(RunRow.id)
        ).all()
        if existing:
            return list(existing)
        plan = s.get(ProjectRow, run.project_id).plan or {}
        groups = split_tracks(plan, st.max_tracks)
        minutes = {e["id"]: e.get("est_gpu_minutes", 1) for e in plan.get("experiments", [])}
        total = sum(minutes.values()) or 1
        ids = []
        for i, hyps in enumerate(groups, 1):
            mine = sum(minutes[e["id"]] for e in plan["experiments"] if e["hypothesis_id"] in hyps)
            tid = f"{run_id}t{i}"
            s.add(
                RunRow(
                    id=tid,
                    project_id=run.project_id,
                    parent_id=run_id,
                    track=f"T{i}",
                    hypothesis_ids=hyps,
                    status="starting",
                    # Each track gets the GPU budget in proportion to its experiments' estimates.
                    gpu_budget_seconds=max(60, run.gpu_budget_seconds * mine // total),
                    credits_reserved=0,  # the parent run holds the credits for all tracks
                    web_token=secrets.token_hex(24),
                )
            )
            ids.append(tid)
        s.commit()
        return ids


@DBOS.step()
async def finish_track_step(run_id: str, stop_reason: str | None) -> None:
    findings, failure = await _gather(run_id, stop_reason)
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        run.status = "done" if findings is not None and not stop_reason else "failed"
        run.ended_at = datetime.now(UTC)
        run.findings = findings.model_dump(mode="json") if findings is not None else None
        run.failure = failure["message"][:300] if failure else None
        _roll_up(s, run.parent_id)
        s.commit()


@DBOS.workflow()
async def run_track(run_id: str) -> None:
    """One parallel track: its own VM and agent, from launch to its own findings."""
    stop_reason = await _drive(run_id)
    await finish_track_step(run_id, stop_reason)
    await _collect_and_stop(run_id)


def merge_findings(tracks: list[tuple[str, list[str], dict]]) -> dict:
    """One project's findings from its tracks' (track, hypothesis ids, findings)."""
    merged = {"hypotheses": [], "experiments": [], "next_directions": [], "media": []}
    jobs, metrics, reports = [], [], []
    for track, hyps, f in tracks:
        merged["hypotheses"] += f.get("hypotheses", [])
        merged["experiments"] += f.get("experiments", [])
        merged["media"] += f.get("media", [])
        merged["next_directions"] += [
            d for d in f.get("next_directions", []) if d not in merged["next_directions"]
        ]
        prov = f.get("provenance") or {}
        jobs += prov.get("jobs", [])
        metrics += prov.get("metrics", [])
        reports.append(f"## Track {track}: {', '.join(hyps)}\n\n{f.get('report_md', '').strip()}")
    merged["report_md"] = "\n\n".join(reports)
    merged["provenance"] = {"jobs": jobs, "metrics": metrics}
    return merged


@DBOS.step()
async def merge_step(run_id: str) -> None:
    """Settles the parent run once, over all its tracks, and stores the merged findings."""
    with Session(get_engine()) as s:
        run = _run(s, run_id)
        project = s.get(ProjectRow, run.project_id)
        tracks = s.scalars(
            select(RunRow).where(RunRow.parent_id == run_id).order_by(RunRow.id)
        ).all()
        _roll_up(s, run_id)
        good = [(t.track, t.hypothesis_ids, t.findings) for t in tracks if t.findings]
        failed = [f"{t.track}: {t.failure or 'no findings'}" for t in tracks if not t.findings]
        finished = bool(good)
        charge = pricing.charge(run.gpu_seconds, finished, run.credits_reserved)
        ledger.settle(s, run_id, run.project_id, charge, run.credits_reserved)
        customer = ledger.last_customer(s)
        run.status = "done" if finished else "failed"
        run.ended_at = datetime.now(UTC)
        run.credits_charged = charge
        project.status = run.status
        project.failure = (
            {"stage": "run", "service": "harness", "message": "; ".join(failed)[:500]}
            if failed and not finished
            else None
        )
        if good:
            project.findings = Findings.model_validate(merge_findings(good)).model_dump(mode="json")
        s.commit()
    await _consume(run_id, customer, charge)


@DBOS.workflow()
async def run_project(run_id: str) -> None:
    track_ids = await tracks_step(run_id)
    if track_ids:
        # Every track starts at once, each in its own VM; the parent waits for all of them.
        handles = []
        for tid in track_ids:
            with SetWorkflowID(f"run-{tid}"):
                handles.append(await DBOS.start_workflow_async(run_track, tid))
        for h in handles:
            try:
                await h.get_result()
            except Exception:  # noqa: BLE001 - one failed track must not lose the others
                DBOS.logger.exception(f"track of {run_id} failed")
        await merge_step(run_id)
    else:
        stop_reason = await _drive(run_id)
        await finish_step(run_id, stop_reason)
        await _collect_and_stop(run_id)
    try:
        await create_monitor_step(run_id)
    except Exception:  # noqa: BLE001 - a missing watch must not fail a finished run
        DBOS.logger.exception("creating the Keenable monitor failed")
