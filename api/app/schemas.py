"""The web contract. `openapi.json` is generated from these models; see docs/contracts.md."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProjectStatus = Literal["mapping", "planning", "planned", "running", "done", "failed"]
RunStatus = Literal["starting", "running", "done", "failed"]
ExperimentStatus = Literal["pending", "running", "done", "failed"]
Verdict = Literal["supported", "refuted", "inconclusive"]


class Failure(BaseModel):
    stage: str
    service: str
    message: str


class Source(BaseModel):
    id: str  # "S1".."S8"; the report cites these
    url: str
    title: str
    published_at: datetime | None = None
    claim: str
    method: str
    key_numbers: str
    quote: str
    # What was actually read (contracts.md 5.1): the URL fetched, the text's size and hash,
    # the section headings found, and whether the quote appears in that text.
    fetched_url: str | None = None
    chars: int = 0
    sha256: str | None = None
    sections_found: list[str] = []
    read_depth: Literal["full", "abstract"] = "abstract"
    quote_verified: bool = False
    relevance: int | None = None  # 0-10 against the plan's intent


class Hypothesis(BaseModel):
    id: str
    text: str


class PlannedExperiment(BaseModel):
    id: str
    hypothesis_id: str
    title: str
    measures: str
    est_gpu_minutes: int = Field(ge=0, le=20)


class Limits(BaseModel):
    """contracts.md 5.3: shown with the price, enforced by the harness."""

    gpu_budget_seconds: int
    cpu_job_seconds: int = 600
    jobs_per_experiment: int = 3
    identical_failures: int = 2
    agent_turns: int = 60
    wall_clock_seconds: int = 25 * 60
    no_progress_seconds: int = 8 * 60


class Plan(BaseModel):
    intent: str
    hypotheses: list[Hypothesis]
    experiments: list[PlannedExperiment]
    est_credits: int
    reserve_credits: int
    limits: Limits


class Metric(BaseModel):
    id: str | None = None  # "E1:exact_match"
    name: str
    value: float
    baseline: float | None = None
    job_id: str | None = None


class RunExperiment(BaseModel):
    id: str
    status: ExperimentStatus
    gpu_seconds: float = 0
    metrics: list[Metric] = []


class Run(BaseModel):
    status: RunStatus
    started_at: datetime
    ended_at: datetime | None = None
    last_event_at: datetime | None = None
    stalled: bool = False
    gpu_seconds: float = 0
    gpu_budget_seconds: int
    credits_reserved: int
    credits_charged: int | None = None
    experiments: list[RunExperiment] = []


class HypothesisVerdict(BaseModel):
    id: str
    verdict: Verdict
    evidence: str


class ExperimentResult(BaseModel):
    id: str
    metrics: list[Metric]


class JobFile(BaseModel):
    path: str
    sha256: str | None = None  # None for files of 1 MB or more
    bytes: int


class Job(BaseModel):
    job_id: str
    experiment_id: str
    kind: Literal["cpu", "gpu", "web"]
    command: str
    inputs: list[JobFile]
    started_at: datetime
    ended_at: datetime
    exit_code: int
    gpu_seconds: float
    log_path: str
    outputs: list[JobFile]
    log_tail: list[str] = []


class Provenance(BaseModel):
    jobs: list[Job]
    metrics: list[Metric]


class Media(BaseModel):
    """A video an experiment rendered; url is served by the API behind the site's login."""

    experiment_id: str
    name: str
    url: str
    sha256: str
    bytes: int
    job_id: str | None  # the job whose outputs list this sha256


class Findings(BaseModel):
    hypotheses: list[HypothesisVerdict]
    experiments: list[ExperimentResult]
    report_md: str
    next_directions: list[str]
    provenance: Provenance | None = None
    media: list[Media] = []


class WatchHit(BaseModel):
    id: str
    url: str
    title: str
    published_at: datetime | None = None
    relevance_note: str
    follow_up_project_id: str | None = None
    # "search": not from the monitor but a Keenable search for papers published in the last
    # WATCH_SEARCH_DAYS days, used when the monitor has nothing new.
    found_by: Literal["monitor", "search"] = "monitor"


class Watch(BaseModel):
    status: Literal["off", "active", "checking"]
    last_checked_at: datetime | None = None
    hits: list[WatchHit] = []


class ProjectSummary(BaseModel):
    id: str
    question: str
    status: ProjectStatus
    created_at: datetime


class Project(ProjectSummary):
    failure: Failure | None = None
    parent_id: str | None = None
    origin_hit_id: str | None = None
    sources: list[Source] = []
    plan: Plan | None = None
    run: Run | None = None
    findings: Findings | None = None
    watch: Watch = Watch(status="off")


class Event(BaseModel):
    seq: int
    ts: datetime
    source: Literal["agent", "run", "web"]  # web: the API's own log of ph web calls
    type: str
    message: str
    experiment_id: str | None = None
    status: str | None = None
    name: str | None = None
    value: float | None = None
    gpu_seconds: float | None = None


class LedgerEntry(BaseModel):
    id: int
    ts: datetime
    kind: Literal["grant", "hold", "release", "charge"]
    credits: int
    project_id: str | None = None
    creem_ref: str | None = None


class PackOut(BaseModel):
    id: str
    credits: int
    price_cents: int


class Credits(BaseModel):
    balance: int
    held: int
    available: int
    ledger: list[LedgerEntry]
    packs: list[PackOut]


class Shortfall(BaseModel):
    required: int
    available: int
    shortfall: int
    suggested_pack: str


class NewProject(BaseModel):
    question: str = Field(min_length=10, max_length=500)


class CheckoutRequest(BaseModel):
    pack: str
    project_id: str | None = None


class CheckoutOut(BaseModel):
    checkout_url: str


class DesktopOut(BaseModel):
    url: str
