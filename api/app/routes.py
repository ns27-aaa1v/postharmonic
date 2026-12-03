import json
from datetime import UTC, datetime
from uuid import uuid4

from dbos import DBOS, SetWorkflowID
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import fixtures, ledger
from app.clients import boat, creem
from app.config import get_settings
from app.db import get_engine
from app.models import EventRow, ProjectRow, RunRow, WatchHitRow, WebhookEventRow
from app.schemas import (
    CheckoutOut,
    CheckoutRequest,
    Credits,
    DesktopOut,
    Event,
    LedgerEntry,
    NewProject,
    PackOut,
    Plan,
    Project,
    ProjectSummary,
    Run,
    RunExperiment,
    Shortfall,
    Watch,
    WatchHit,
)
from app.workflows import prepare_project, run_project

# contracts.md 5.3: two runs share the one GPU box and the Boat account.
MAX_CONCURRENT_RUNS = 2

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


def _project_out(s: Session, row: ProjectRow) -> Project:
    st = get_settings()
    run = s.scalar(select(RunRow).where(RunRow.project_id == row.id))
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
        if row.status != "planned" or not row.plan:
            raise HTTPException(409, f"project is {row.status}, not planned")
        running = s.scalar(
            select(func.count())
            .select_from(RunRow)
            .where(RunRow.status.in_(("starting", "running")))
        )
        if running >= MAX_CONCURRENT_RUNS:
            raise HTTPException(409, f"{running} runs are in progress; try again when one ends")
        plan = Plan.model_validate(row.plan)
        available = ledger.totals(s)[2]
        if available < plan.reserve_credits:
            packs = sorted(st.pricing.packs, key=lambda p: p.credits)
            short = plan.reserve_credits - available
            pack = next((p for p in packs if p.credits >= short), packs[-1] if packs else None)
            raise HTTPException(
                402,
                Shortfall(
                    required=plan.reserve_credits,
                    available=available,
                    shortfall=short,
                    suggested_pack=pack.id if pack else "",
                ).model_dump(),
            )
        run_id = uuid4().hex[:12]
        s.add(
            RunRow(
                id=run_id,
                project_id=row.id,
                status="starting",
                gpu_budget_seconds=plan.limits.gpu_budget_seconds,
                credits_reserved=plan.reserve_credits,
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
                )
            )
        return out


@router.post("/projects/{project_id}/watch/check")
async def check_watch(project_id: str) -> Project:
    if _fixtures():
        return _fixture(project_id)
    raise _not_built()


@router.post("/watch-hits/{hit_id}/follow-up", status_code=201)
async def start_follow_up(hit_id: str) -> Project:
    if _fixtures():
        return fixtures.PROJECTS["fx-mapping"].model_copy(
            update={"id": "fx-follow-up", "parent_id": "fx-done", "origin_hit_id": hit_id}
        )
    raise _not_built()


@router.get("/projects/{project_id}/desktop")
async def get_desktop(project_id: str) -> DesktopOut:
    if _fixtures():
        _fixture(project_id)
        return DesktopOut(url="about:blank")
    with Session(get_engine()) as s:
        _row(s, project_id)
        run = s.scalar(select(RunRow).where(RunRow.project_id == project_id))
        sid = run.sandbox_id if run and run.status in ("starting", "running") else None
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
    raise _not_built()
