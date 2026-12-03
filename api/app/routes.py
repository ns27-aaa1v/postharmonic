import json
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.orm import Session

from app import fixtures, ledger
from app.clients import creem
from app.config import get_settings
from app.db import get_engine
from app.models import WebhookEventRow
from app.schemas import (
    CheckoutOut,
    CheckoutRequest,
    Credits,
    DesktopOut,
    Event,
    LedgerEntry,
    NewProject,
    PackOut,
    Project,
    ProjectSummary,
    Shortfall,
)

router = APIRouter(prefix="/api")


def _fixtures() -> bool:
    return get_settings().serve_fixtures


def _not_built() -> HTTPException:
    return HTTPException(501, "not built yet; run with SERVE_FIXTURES=true")


def _fixture(project_id: str) -> Project:
    if project_id not in fixtures.PROJECTS:
        raise HTTPException(404, f"no project {project_id}")
    return fixtures.PROJECTS[project_id]


@router.post("/projects", status_code=201)
async def create_project(body: NewProject) -> Project:
    if _fixtures():
        return fixtures.PROJECTS["fx-mapping"].model_copy(update={"question": body.question})
    raise _not_built()


@router.get("/projects")
def list_projects() -> list[ProjectSummary]:
    if _fixtures():
        return [ProjectSummary.model_validate(p.model_dump()) for p in fixtures.PROJECTS.values()]
    raise _not_built()


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> Project:
    if _fixtures():
        return _fixture(project_id)
    raise _not_built()


@router.post(
    "/projects/{project_id}/approve",
    responses={402: {"model": Shortfall, "description": "Not enough credits"}},
)
async def approve_project(project_id: str) -> Project:
    if _fixtures():
        return _fixture(project_id).model_copy(
            update={"status": "running", "run": fixtures.RUN_RUNNING}
        )
    raise _not_built()


@router.get("/projects/{project_id}/events")
def list_events(project_id: str, after: int = 0) -> list[Event]:
    if _fixtures():
        _fixture(project_id)
        return [e for e in fixtures.EVENTS if e.seq > after]
    raise _not_built()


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
    raise _not_built()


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
