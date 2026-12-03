from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def now() -> datetime:
    return datetime.now(UTC)


class ProjectRow(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    failure: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Hit ids are "<project id>:<24 hex>", 37 characters; main.py widens existing tables.
    origin_hit_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    papers: Mapped[dict] = mapped_column(JSON, default=dict)  # source id -> full text read
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    findings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    monitor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    monitor_secret: Mapped[str | None] = mapped_column(String(128), nullable=True)
    watch_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    watch_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class RunRow(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # One main run per project (parent_id None); with parallel tracks, one more run per track,
    # each in its own sandbox VM, under the same project.
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    track: Mapped[str | None] = mapped_column(String(8), nullable=True)  # T1, T2, ...
    hypothesis_ids: Mapped[list] = mapped_column(JSON, default=list)  # a track's hypotheses
    findings: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # a track's own findings
    failure: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    sandbox_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_offset: Mapped[int] = mapped_column(Integer, default=0)
    events_offset: Mapped[int] = mapped_column(Integer, default=0)
    agent_seq: Mapped[int] = mapped_column(Integer, default=0)
    events_seq: Mapped[int] = mapped_column(Integer, default=0)
    gpu_seconds: Mapped[float] = mapped_column(Float, default=0)
    gpu_budget_seconds: Mapped[int] = mapped_column(Integer)
    credits_reserved: Mapped[int] = mapped_column(Integer)
    credits_charged: Mapped[int | None] = mapped_column(Integer, nullable=True)
    creem_debit_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    experiments: Mapped[list] = mapped_column(JSON, default=list)  # folded from events
    web_token: Mapped[str | None] = mapped_column(String(64), nullable=True)  # ph web's bearer
    web_calls: Mapped[int] = mapped_column(Integer, default=0)
    agent_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EventRow(Base):
    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("run_id", "source", "seq"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    source: Mapped[str] = mapped_column(String(8))  # agent | run
    seq: Mapped[int] = mapped_column(Integer)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSON)


class WatchHitRow(Base):
    __tablename__ = "watch_hits"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # Keenable result or event id
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    relevance_note: Mapped[str] = mapped_column(Text, default="")
    found_by: Mapped[str] = mapped_column(String(8), default="monitor")  # monitor | search
    follow_up_project_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class LedgerRow(Base):
    __tablename__ = "ledger"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(128), unique=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    kind: Mapped[str] = mapped_column(String(8))
    credits: Mapped[int] = mapped_column(Integer)
    project_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    creem_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    creem_customer: Mapped[str | None] = mapped_column(String(64), nullable=True)


class WebhookEventRow(Base):
    __tablename__ = "webhook_events"
    id: Mapped[str] = mapped_column(String(128), primary_key=True)  # "<provider>:<event id>"
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MediaRow(Base):
    """A video a run rendered, copied off its VM at settle; the VM is deleted afterwards."""

    __tablename__ = "media"
    id: Mapped[str] = mapped_column(String(300), primary_key=True)  # "<run>/<experiment>/<name>"
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str] = mapped_column(String(32))
    experiment_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class ListingRow(Base):
    """A model a run trained, for sale through CREEM: one CREEM product per listing."""

    __tablename__ = "listings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str] = mapped_column(String(32))
    experiment_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    price_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    creem_product_id: Mapped[str] = mapped_column(String(64), unique=True)
    artifact_path: Mapped[str] = mapped_column(Text)  # artifact.tar under ARTIFACTS_DIR
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    metrics: Mapped[list] = mapped_column(JSON, default=list)  # the experiment's measured metrics
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LicenseRow(Base):
    """One purchase of a listing. The token is the buyer's download credential."""

    __tablename__ = "licenses"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id"), index=True)
    status: Mapped[str] = mapped_column(String(8), default="pending")  # pending | paid
    creem_checkout_id: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    creem_customer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
