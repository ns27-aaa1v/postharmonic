"""The marketplace: models trained by runs, sold through CREEM.

  owner (behind basic auth)  POST /api/projects/{id}/listings   saved model -> CREEM product
                             GET  /api/projects/{id}/listings
  buyer (public)             GET  /api/market/listings[/{id}]
                             POST /api/market/listings/{id}/checkout   CREEM checkout + license
                             GET  /api/market/licenses/{token}         pending | paid
                             GET  /api/market/listings/{id}/download?license=<token>

A license is created `pending` at checkout. CREEM's checkout.completed webhook (routes.py) marks it
`paid` through `mark_paid`, keyed on the checkout id, so a resent webhook changes nothing. Only a
paid license downloads the model: the artifact.tar that collect_step saved under ARTIFACTS_DIR.
"""

import json
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import creem
from app.config import get_settings
from app.db import get_engine
from app.models import LicenseRow, ListingRow, ProjectRow, RunRow
from app.schemas import LicenseOut, Listing, ListingCreate, MarketCheckoutOut, Metric

router = APIRouter(prefix="/api")

# Checkout is public and each call writes a license row and a CREEM checkout. The client address is
# the real one because uvicorn runs with --proxy-headers behind Caddy, which sets X-Forwarded-For.
# ponytail: per-process memory that resets on restart; fine for the one uvicorn process we run.
CHECKOUTS_PER_MINUTE = 5
_checkouts: defaultdict[str, deque[float]] = defaultdict(deque)


def _limit_checkouts(client: str) -> None:
    now = time.monotonic()
    recent = _checkouts[client]
    while recent and now - recent[0] > 60:
        recent.popleft()
    if len(recent) >= CHECKOUTS_PER_MINUTE:
        raise HTTPException(429, "too many checkouts from this address; try again in a minute")
    recent.append(now)


def _out(row: ListingRow, question: str) -> Listing:
    return Listing(
        id=row.id,
        project_id=row.project_id,
        question=question,
        experiment_id=row.experiment_id,
        title=row.title,
        summary=row.summary,
        price_cents=row.price_cents,
        currency=row.currency,
        size=row.size,
        sha256=row.sha256,
        metrics=[Metric.model_validate(m) for m in row.metrics or []],
        created_at=row.created_at,
    )


def _metrics(project: ProjectRow, experiment_id: str) -> list[dict]:
    findings = project.findings or {}
    for x in findings.get("experiments", []):
        if x.get("id") == experiment_id:
            return x.get("metrics", [])
    return []


@router.post("/projects/{project_id}/listings", status_code=201)
async def create_listing(project_id: str, body: ListingCreate) -> Listing:
    st = get_settings()
    with Session(get_engine()) as s:
        project = s.get(ProjectRow, project_id)
        if project is None:
            raise HTTPException(404, f"no project {project_id}")
        run = s.scalar(
            select(RunRow).where(RunRow.project_id == project_id, RunRow.parent_id.is_(None))
        )
        if run is None or run.status != "done":
            raise HTTPException(409, "only a finished run's models can be listed")
        question, metrics, run_id = project.question, _metrics(project, body.experiment_id), run.id
    meta_path = Path(st.artifacts_dir, run_id, body.experiment_id, "artifact.json")
    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, ValueError) as e:
        raise HTTPException(404, f"no saved model for {body.experiment_id} in this run") from e
    product_id = await creem.create_product(
        f"{body.title} ({body.experiment_id})", body.summary, body.price_cents, "EUR"
    )
    row = ListingRow(
        id=secrets.token_hex(6),
        project_id=project_id,
        run_id=run_id,
        experiment_id=body.experiment_id,
        title=body.title,
        summary=body.summary,
        price_cents=body.price_cents,
        currency="EUR",
        creem_product_id=product_id,
        artifact_path=str(meta_path.parent / "artifact.tar"),
        size=int(meta["size"]),
        sha256=meta["sha256"],
        metrics=metrics,
        created_at=datetime.now(UTC),
    )
    with Session(get_engine()) as s:
        s.add(row)
        s.commit()
        s.refresh(row)
        return _out(row, question)


@router.get("/projects/{project_id}/listings")
def project_listings(project_id: str) -> list[Listing]:
    with Session(get_engine()) as s:
        project = s.get(ProjectRow, project_id)
        if project is None:
            raise HTTPException(404, f"no project {project_id}")
        rows = s.scalars(select(ListingRow).where(ListingRow.project_id == project_id))
        return [_out(r, project.question) for r in rows]


@router.get("/market/listings")
def market_listings() -> list[Listing]:
    if get_settings().serve_fixtures:
        return []
    with Session(get_engine()) as s:
        rows = s.execute(
            select(ListingRow, ProjectRow.question)
            .join(ProjectRow, ProjectRow.id == ListingRow.project_id)
            .order_by(ListingRow.created_at.desc())
        )
        return [_out(r, q) for r, q in rows]


def _listing(s: Session, listing_id: str) -> ListingRow:
    row = s.get(ListingRow, listing_id)
    if row is None:
        raise HTTPException(404, f"no listing {listing_id}")
    return row


@router.get("/market/listings/{listing_id}")
def market_listing(listing_id: str) -> Listing:
    with Session(get_engine()) as s:
        row = _listing(s, listing_id)
        return _out(row, s.get(ProjectRow, row.project_id).question)


@router.post("/market/listings/{listing_id}/checkout")
async def market_checkout(listing_id: str, request: Request) -> MarketCheckoutOut:
    _limit_checkouts(request.client.host if request.client else "")
    st = get_settings()
    token = secrets.token_urlsafe(24)
    with Session(get_engine()) as s:
        product_id = _listing(s, listing_id).creem_product_id
        s.add(LicenseRow(token=token, listing_id=listing_id, created_at=datetime.now(UTC)))
        s.commit()
    success = f"{st.public_base_url}/market/{listing_id}?license={token}"
    url = await creem.create_product_checkout(
        product_id, success, request_id=token, metadata={"license": token}
    )
    return MarketCheckoutOut(checkout_url=url, license=token)


def _download_url(listing_id: str, token: str) -> str:
    return f"/api/market/listings/{listing_id}/download?license={token}"


@router.get("/market/licenses/{token}")
def market_license(token: str) -> LicenseOut:
    with Session(get_engine()) as s:
        lic = s.get(LicenseRow, token)
        if lic is None:
            raise HTTPException(404, "no such license")
        paid = lic.status == "paid"
        return LicenseOut(
            license=token,
            listing_id=lic.listing_id,
            status=lic.status,
            download_url=_download_url(lic.listing_id, token) if paid else None,
        )


@router.get("/market/listings/{listing_id}/download")
def market_download(listing_id: str, license: str) -> FileResponse:
    with Session(get_engine()) as s:
        lic = s.get(LicenseRow, license)
        if lic is None or lic.listing_id != listing_id or lic.status != "paid":
            raise HTTPException(403, "no paid license for this listing")
        row = _listing(s, listing_id)
        path, name = Path(row.artifact_path), f"{row.title[:60]}-{row.experiment_id}.tar"
    if not path.is_file():
        raise HTTPException(410, "the model file is missing on this host")
    return FileResponse(path, media_type="application/x-tar", filename=name)


def mark_paid(s: Session, obj: dict) -> str | None:
    """Handles a checkout.completed for a listing; returns a status, or None if it is not one."""
    product_id = (obj.get("product") or {}).get("id")
    listing = s.scalar(select(ListingRow).where(ListingRow.creem_product_id == product_id))
    if listing is None:
        return None
    if s.scalar(select(LicenseRow).where(LicenseRow.creem_checkout_id == obj["id"])):
        return "duplicate"
    token = obj.get("request_id") or (obj.get("metadata") or {}).get("license")
    lic = s.get(LicenseRow, token) if token else None
    if lic is None or lic.listing_id != listing.id:
        return "unknown license"
    lic.status, lic.paid_at = "paid", datetime.now(UTC)
    lic.creem_checkout_id = obj["id"]
    lic.creem_customer = (obj.get("customer") or {}).get("id")
    s.commit()
    return "licensed"
