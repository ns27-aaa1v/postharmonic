import asyncio
import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from dbos import DBOS, SetWorkflowID
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from keenable.webhooks import WebhookVerificationError, verify_webhook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import fixtures, graph, ledger, llm, market
from app.clients import boat, creem, keenable
from app.config import get_settings
from app.db import get_engine
from app.models import EventRow, MediaRow, ProjectRow, RunRow, WatchHitRow, WebhookEventRow
from app.schemas import (
    CheckoutOut,
    CheckoutRequest,
    Credits,
    DesktopOut,
    Event,
    Graph,
    LedgerEntry,
    NewProject,
    PackOut,
    Plan,
    Project,
    ProjectSummary,
    Run,
    RunExperiment,
    RunTrack,
    Shortfall,
    Watch,
    WatchHit,
)
from app.workflows import prepare_project, run_project

# contracts.md 5.3: two runs share the one GPU box and the Boat account.
MAX_CONCURRENT_RUNS = 2
WATCH_POLLS = 7  # 3 s apart
WATCH_SEARCH_DAYS = 14

router = APIRouter(prefix="/api")


def _fixtures() -> bool:
    return get_settings().serve_fixtures


def _not_built() -> HTTPException:
    return HTTPException(501, "not built yet; run with SERVE_FIXTURES=true")


def _fixture(project_id: str) -> Project:
    if project_id not in fixtures.PROJECTS:
        raise HTTPException(404, f"no project {project_id}")
    return fixtures.PROJECTS[project_id]


def _row(s: Session, project_id: str) -> ProjectRow:
    row = s.get(ProjectRow, project_id)
    if row is None:
        raise HTTPException(404, f"no project {project_id}")
    return row


def main_run(s: Session, project_id: str) -> RunRow | None:
    """The project's run; with parallel tracks, the parent of the tracks' runs."""
    return s.scalar(
        select(RunRow).where(RunRow.project_id == project_id, RunRow.parent_id.is_(None))
    )


def _tracks(s: Session, run: RunRow) -> list[RunTrack]:
    rows = s.scalars(select(RunRow).where(RunRow.parent_id == run.id).order_by(RunRow.id))
    return [
        RunTrack(
            id=t.track,
            hypothesis_ids=t.hypothesis_ids or [],
            status=t.status,
            started_at=t.started_at,
            ended_at=t.ended_at,
            gpu_seconds=t.gpu_seconds,
            gpu_budget_seconds=t.gpu_budget_seconds,
            web_calls=t.web_calls,
            experiments=[RunExperiment.model_validate(x) for x in (t.experiments or [])],
            failure=t.failure,
        )
        for t in rows
    ]


def _project_out(s: Session, row: ProjectRow) -> Project:
    st = get_settings()
    run = main_run(s, row.id)
    hits = list(s.scalars(select(WatchHitRow).where(WatchHitRow.project_id == row.id)))
    run_out = None
    if run is not None:
        last = run.last_event_at or run.started_at
        if last.tzinfo is None:  # SQLite drops the zone
            last = last.replace(tzinfo=UTC)
        run_out = Run(
            status=run.status,
            started_at=run.started_at,
            ended_at=run.ended_at,
            last_event_at=run.last_event_at,
            stalled=run.status == "running"
            and (datetime.now(UTC) - last).total_seconds() > st.stall_seconds,
            gpu_seconds=run.gpu_seconds,
            gpu_budget_seconds=run.gpu_budget_seconds,
            credits_reserved=run.credits_reserved,
            credits_charged=run.credits_charged,
            experiments=[RunExperiment.model_validate(x) for x in (run.experiments or [])],
            tracks=_tracks(s, run),
        )
    return Project(
        id=row.id,
        question=row.question,
        status=row.status,
        created_at=row.created_at,
        failure=row.failure,
        parent_id=row.parent_id,
        origin_hit_id=row.origin_hit_id,
        sources=row.sources or [],
        plan=row.plan,
        run=run_out,
        findings=row.findings,
        watch=Watch(
            status="active" if row.monitor_id else "off",
            last_checked_at=row.watch_checked_at,
            hits=[WatchHit.model_validate(h, from_attributes=True) for h in hits],
        ),
    )


async def start_prepare(project_id: str, question: str) -> None:
    if not get_settings().dbos_enabled:
        return
    with SetWorkflowID(f"prepare-{project_id}"):
        await DBOS.start_workflow_async(prepare_project, project_id, question)


@router.post("/projects", status_code=201)
async def create_project(body: NewProject) -> Project:
    if _fixtures():
        return fixtures.PROJECTS["fx-mapping"].model_copy(update={"question": body.question})
    pid = uuid4().hex[:12]
    with Session(get_engine()) as s:
        row = ProjectRow(id=pid, question=body.question.strip(), status="mapping", sources=[])
        s.add(row)
        s.commit()
        out = _project_out(s, row)
    await start_prepare(pid, out.question)
    return out


@router.get("/projects")
def list_projects() -> list[ProjectSummary]:
    if _fixtures():
        return [ProjectSummary.model_validate(p.model_dump()) for p in fixtures.PROJECTS.values()]
    with Session(get_engine()) as s:
        rows = s.scalars(select(ProjectRow).order_by(ProjectRow.created_at.desc()))
        return [ProjectSummary.model_validate(r, from_attributes=True) for r in rows]


@router.get(
    "/projects/{project_id}/media/{experiment_id}/{name}",
    response_class=Response,
    responses={200: {"content": {"video/mp4": {}}}, 206: {"content": {"video/mp4": {}}}},
)
def get_media(
    project_id: str, experiment_id: str, name: str, range: str | None = Header(None)
) -> Response:
    """A video the run rendered. Answers byte ranges, which browsers use to seek in <video>."""
    with Session(get_engine()) as s:
        data = s.scalar(
            select(MediaRow.content).where(
                MediaRow.project_id == project_id,
                MediaRow.experiment_id == experiment_id,
                MediaRow.name == name,
            )
        )
    if data is None:
        raise HTTPException(404, f"no video {experiment_id}/{name} in project {project_id}")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"}
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", range or "")
    if not m or not (m[1] or m[2]):
        return Response(data, media_type="video/mp4", headers=headers)
    size = len(data)
    start = int(m[1]) if m[1] else max(0, size - int(m[2]))
    end = min(int(m[2]), size - 1) if m[1] and m[2] else size - 1
    if start >= size or start > end:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(data[start : end + 1], 206, media_type="video/mp4", headers=headers)


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> Project:
    if _fixtures():
        return _fixture(project_id)
    with Session(get_engine()) as s:
        return _project_out(s, _row(s, project_id))


@router.post(
    "/projects/{project_id}/approve",
    responses={402: {"model": Shortfall, "description": "Not enough credits"}},
)
async def approve_project(project_id: str) -> Project:
    if _fixtures():
        return _fixture(project_id).model_copy(
            update={"status": "running", "run": fixtures.RUN_RUNNING}
        )
    st = get_settings()
    with Session(get_engine()) as s:
        row = _row(s, project_id)
        if row.status in ("running", "done"):
            return _project_out(s, row)  # a second approve, e.g. a double click
        if row.status != "planned" or not row.plan:
            raise HTTPException(409, f"project is {row.status}, not planned")
        running = s.scalar(
            select(func.count())
            .select_from(RunRow)
            .where(RunRow.status.in_(("starting", "running")), RunRow.parent_id.is_(None))
        )
        if running >= MAX_CONCURRENT_RUNS:
            raise HTTPException(409, f"{running} runs are in progress; try again when one ends")
        plan = Plan.model_validate(row.plan)
        available = ledger.totals(s)[2]
        if available < plan.reserve_credits:
            packs = sorted(st.pricing.packs, key=lambda p: p.credits)
            short = plan.reserve_credits - available
            pack = next((p for p in packs if p.credits >= short), packs[-1] if packs else None)
            shortfall = Shortfall(
                required=plan.reserve_credits,
                available=available,
                shortfall=short,
                suggested_pack=pack.id if pack else "",
            )
            return JSONResponse(shortfall.model_dump(), status_code=402)
        run_id = uuid4().hex[:12]
        s.add(
            RunRow(
                id=run_id,
                project_id=row.id,
                status="starting",
                gpu_budget_seconds=plan.limits.gpu_budget_seconds,
                credits_reserved=plan.reserve_credits,
                web_token=secrets.token_hex(24),
            )
        )
        s.flush()
        ledger.hold(s, run_id, row.id, plan.reserve_credits)
        row.status = "running"
        s.commit()
        out = _project_out(s, row)
    if st.dbos_enabled:
        with SetWorkflowID(f"run-{run_id}"):
            await DBOS.start_workflow_async(run_project, run_id)
    return out


@router.get("/projects/{project_id}/events")
def list_events(project_id: str, after: int = 0) -> list[Event]:
    if _fixtures():
        _fixture(project_id)
        return [e for e in fixtures.EVENTS if e.seq > after]
    with Session(get_engine()) as s:
        _row(s, project_id)
        track_of = dict(
            s.execute(select(RunRow.id, RunRow.track).where(RunRow.project_id == project_id)).all()
        )
        rows = s.scalars(
            select(EventRow)
            .join(RunRow, RunRow.id == EventRow.run_id)
            .where(RunRow.project_id == project_id, EventRow.id > after)
            .order_by(EventRow.id)
            .limit(500)
        )
        out = []
        for r in rows:
            p = r.payload
            out.append(
                Event(
                    seq=r.id,
                    ts=r.ts,
                    source=r.source,
                    type=str(p.get("type", "")),
                    message=str(p.get("message") or p.get("text") or p.get("type", "")),
                    experiment_id=p.get("experiment_id"),
                    status=p.get("status"),
                    name=p.get("name"),
                    value=p.get("value") if isinstance(p.get("value"), int | float) else None,
                    gpu_seconds=p.get("gpu_seconds"),
                    track=track_of.get(r.run_id),
                )
            )
        return out


@router.get("/projects/{project_id}/graph")
def get_graph(project_id: str) -> Graph:
    """The project as a graph: sources, hypotheses, the sandbox, experiments, GPU jobs and saved
    models, with a recorded-data summary for every training run and every sandbox."""
    if _fixtures():
        project = _fixture(project_id)
        events = [e.model_dump(mode="json") for e in fixtures.EVENTS] if project.run else []
        return graph.build(project, events, [])
    with Session(get_engine()) as s:
        project = _project_out(s, _row(s, project_id))
        run = main_run(s, project_id)
        if run is None:
            return graph.build(project, [], [])
        runs = s.scalars(select(RunRow).where(RunRow.project_id == project_id)).all()
        rows = s.scalars(
            select(EventRow).where(EventRow.run_id.in_([r.id for r in runs])).order_by(EventRow.id)
        )
        events = [{**r.payload, "ts": r.ts} for r in rows]
        found = graph.read_artifacts(get_settings().artifacts_dir, run.id)
        return graph.build(project, events, found, web_calls=sum(r.web_calls for r in runs))


@router.post("/projects/{project_id}/watch/check")
async def check_watch(project_id: str) -> Project:
    if _fixtures():
        return _fixture(project_id)
    with Session(get_engine()) as s:
        row = _row(s, project_id)
        monitor_id, question, watch_query = row.monitor_id, row.question, row.watch_query
        mapped = {src.get("url") for src in row.sources or []}
    if not monitor_id:
        raise HTTPException(409, "this project has no watch; it starts when a run finishes")
    await keenable.trigger(monitor_id)
    # A fresh monitor can take seconds to find anything (monitor spike), so wait a little.
    found: list = []
    for _ in range(WATCH_POLLS):
        found = await keenable.results(monitor_id, limit=10)
        if found:
            break
        await asyncio.sleep(3)
    if found:
        await store_hits(project_id, question, found)
    else:
        # Monitors report only what appears after they were made, so a new watch is empty.
        since = (datetime.now(UTC) - timedelta(days=WATCH_SEARCH_DAYS)).isoformat(
            timespec="seconds"
        )
        recent = await keenable.search(watch_query or question, 8, published_after=since)
        recent = [
            SimpleNamespace(
                id=None,
                text=r.get("snippet"),
                **{k: r.get(k) for k in ("url", "title", "published_at")},
            )
            for r in recent
            if r.get("url") not in mapped
        ]
        await store_hits(project_id, question, recent, found_by="search")
    with Session(get_engine()) as s:
        row = _row(s, project_id)
        row.watch_checked_at = datetime.now(UTC)
        s.commit()
        return _project_out(s, row)


def _hit_id(project_id: str, result) -> str:
    key = result.id or hashlib.sha256(result.url.encode()).hexdigest()[:24]
    return f"{project_id}:{key}"[:64]


async def store_hits(
    project_id: str, question: str, results: list, found_by: str = "monitor"
) -> None:
    """Upserts Keenable monitor results as hits; only new hits pay for a triage call."""
    with Session(get_engine()) as s:
        new = [r for r in results if r.url and s.get(WatchHitRow, _hit_id(project_id, r)) is None]
    notes = await asyncio.gather(
        *(
            llm.triage(
                question,
                r.title or r.url,
                getattr(r, "text", None) or getattr(r, "summary", None) or "",
            )
            for r in new
        ),
        return_exceptions=True,
    )
    with Session(get_engine()) as s:
        for r, note in zip(new, notes, strict=True):
            hid = _hit_id(project_id, r)
            if s.get(WatchHitRow, hid) is not None:
                continue
            published = None
            if r.published_at:
                try:
                    published = datetime.fromisoformat(r.published_at.replace("Z", "+00:00"))
                except ValueError:
                    published = None
            s.add(
                WatchHitRow(
                    id=hid,
                    project_id=project_id,
                    url=r.url,
                    title=r.title or r.url,
                    published_at=published,
                    relevance_note=note if isinstance(note, str) else "",
                    found_by=found_by,
                )
            )
        s.commit()


@router.post("/watch-hits/{hit_id}/follow-up", status_code=201)
async def start_follow_up(hit_id: str) -> Project:
    if _fixtures():
        return fixtures.PROJECTS["fx-mapping"].model_copy(
            update={"id": "fx-follow-up", "parent_id": "fx-done", "origin_hit_id": hit_id}
        )
    with Session(get_engine()) as s:
        hit = s.get(WatchHitRow, hit_id)
        if hit is None:
            raise HTTPException(404, f"no watch hit {hit_id}")
        if hit.follow_up_project_id:
            return _project_out(s, _row(s, hit.follow_up_project_id))
        parent = _row(s, hit.project_id)
        pid = uuid4().hex[:12]
        child = ProjectRow(
            id=pid,
            question=f"{parent.question} Follow-up given: {hit.title}",
            status="mapping",
            sources=[],
            parent_id=parent.id,
            origin_hit_id=hit.id,
        )
        s.add(child)
        hit.follow_up_project_id = pid
        s.commit()
        out = _project_out(s, child)
    await start_prepare(pid, out.question)
    return out


@router.get("/projects/{project_id}/desktop")
async def get_desktop(project_id: str) -> DesktopOut:
    if _fixtures():
        _fixture(project_id)
        return DesktopOut(url="about:blank")
    with Session(get_engine()) as s:
        _row(s, project_id)
        live = s.scalars(
            select(RunRow).where(
                RunRow.project_id == project_id,
                RunRow.status.in_(("starting", "running")),
                RunRow.sandbox_id.is_not(None),
            )
        ).all()
        sid = live[0].sandbox_id if live else None  # with tracks, the first live track's VM
    url = await boat.desktop_url(sid) if sid else None
    if not url:
        raise HTTPException(404, "no live desktop for this project")
    return DesktopOut(url=url)


@router.get("/credits")
def get_credits() -> Credits:
    if _fixtures():
        return fixtures.CREDITS
    with Session(get_engine()) as s:
        balance, held, available = ledger.totals(s)
        rows = ledger.entries(s)
        return Credits(
            balance=balance,
            held=held,
            available=available,
            ledger=[LedgerEntry.model_validate(r, from_attributes=True) for r in rows],
            packs=[PackOut.model_validate(p.model_dump()) for p in get_settings().pricing.packs],
        )


@router.post("/credits/checkout")
async def create_checkout(body: CheckoutRequest) -> CheckoutOut:
    if _fixtures():
        return CheckoutOut(checkout_url=f"/credits/return?project={body.project_id or ''}")
    st = get_settings()
    pack = next((p for p in st.pricing.packs if p.id == body.pack), None)
    if pack is None:
        raise HTTPException(404, f"no pack {body.pack}")
    success = f"{st.public_base_url}/credits/return?project={body.project_id or ''}"
    url = await creem.create_checkout(pack, success, request_id=uuid4().hex)
    return CheckoutOut(checkout_url=url)


@router.post("/webhooks/creem", include_in_schema=False)
async def creem_webhook(request: Request) -> dict[str, str]:
    raw = await request.body()
    secret = get_settings().creem_webhook_secret.get_secret_value()
    if not creem.verify(raw, request.headers.get("creem-signature", ""), secret):
        raise HTTPException(401, "bad signature")
    event = json.loads(raw)
    with Session(get_engine()) as s:
        if s.get(WebhookEventRow, f"creem:{event['id']}"):
            return {"status": "duplicate"}
        s.add(WebhookEventRow(id=f"creem:{event['id']}"))
        s.commit()
        if event.get("eventType") != "checkout.completed":
            return {"status": "ignored"}
        obj = event["object"]
        sold = market.mark_paid(s, obj)  # a marketplace listing, not a credit pack
        if sold is not None:
            return {"status": sold}
        product_id = (obj.get("product") or {}).get("id")
        pack = next(
            (p for p in get_settings().pricing.packs if p.creem_product_id == product_id), None
        )
        if pack is None:
            return {"status": "unknown product"}
        # Keyed on the checkout id, because a dashboard resend arrives with a new event id.
        ledger.grant(
            s,
            pack.credits,
            key=obj["id"],
            creem_ref=obj["id"],
            creem_customer=(obj.get("customer") or {}).get("id"),
        )
    return {"status": "granted"}


@router.post("/webhooks/keenable/{project_id}", include_in_schema=False)
async def keenable_webhook(project_id: str, request: Request) -> dict[str, str]:
    raw = await request.body()
    with Session(get_engine()) as s:
        row = s.get(ProjectRow, project_id)
        secret, question = (row.monitor_secret, row.question) if row else (None, "")
    if not secret:
        raise HTTPException(404, "no watch with a webhook for this project")
    try:
        event = verify_webhook(raw, request.headers, secret)
    except WebhookVerificationError as e:
        raise HTTPException(401, "bad signature") from e
    with Session(get_engine()) as s:
        if s.get(WebhookEventRow, f"keenable:{event.id}"):
            return {"status": "duplicate"}
        s.add(WebhookEventRow(id=f"keenable:{event.id}"))
        s.commit()
    if event.type == "monitor.result.found" and event.data.result is not None:
        await store_hits(project_id, question, [event.data.result])
        return {"status": "stored"}
    return {"status": "ignored"}
