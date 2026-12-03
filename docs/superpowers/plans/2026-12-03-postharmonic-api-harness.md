# postharmonic API and harness implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The API and run harness for postharmonic: ask, map, plan, approve with CREEM credits, a run of parallel agent tracks (one Boat VM each) that search through Keenable, build models from scratch or simulate in MuJoCo, and train on a shared GPU share pool; findings; a CREEM marketplace for the models and datasets; and a Keenable watch. By 16:30 on 3 December 2026.

**Architecture:** One FastAPI process (one uvicorn worker) on Postgres, with DBOS workflows for mapping, planning, runs (a parent with one child per track), and GPU job scheduling. Agents run in Boat VMs under a pluggable harness (pi or Claude Code) and reach Keenable, the board, the job scheduler and their LLM only through gateways on the API with a run-scoped token. GPU jobs go over SSH to a Verda box through a forced command that checks a job token. Contract first: response models and fixtures are served before any handler is real, so the web lane starts at once.

**Tech Stack:** Python 3.13, uv, FastAPI, SQLAlchemy 2, psycopg 3, Postgres 16, pydantic-settings, Pydantic AI (OpenAI-compatible provider on Verda Inference), DBOS 3.7.0, `keenable` SDK, httpx (CREEM and Boat REST, LLM passthrough), `cryptography` (Fernet), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-03-postharmonic-design.md` (revised 12:40 for the pivot). Halo commands: `docs/research/2026-12-03-halo-runbook.md`.

> **Pivot, 12:40.** Tasks 1 to 10 below were written for the single-agent design. Read the section "Pivot delta" first: it says what changes in each task. Where a task's code conflicts with the delta or the spec, the spec wins.

## Global Constraints

- Submission 18:00; repos public by 17:30; feature freeze 16:30.
- Pricing: 1 credit = €0.10; packs 100 credits for €10 (1000 cents) and 500 credits for €45 (4500 cents); 5 credits per track; 0.5 credits per GPU share-minute (a share is ¼ H100); 1 credit per 10 Keenable calls; platform inference per million tokens per model (BYOK free); `reserve = ceil(1.2 × (5 × tracks + 0.5 × est_share_minutes + ceil(est_searches / 10) + inference_credits(est_tokens))) + spawn_allowance`; settle `5 × finished_tracks + ceil(0.5 × share_minutes) + ceil(searches / 10) + inference_credits(tokens)`; rounding once at settle; credits are integers; a charge never exceeds the hold.
- Project states: `mapping → planning → planned → running → done`, any to `failed`; `stalled` is a track flag.
- Tracks: at most 4 live and 6 per run; only `run_project` spawns them. GPU quota at most 16 shares per run.
- Run cap 25 minutes wall clock; stall flag after 5 minutes without an event; heartbeat every 30 seconds during GPU jobs.
- Webhooks verify signatures on the raw body before parsing and deduplicate on the event id.
- Credits are granted only from the server-side pack table; licenses only for known products from verified webhooks.
- No service or LLM key ever enters a VM. VMs hold `PH_RUN_TOKEN` (one per track) and per-job tokens only.
- Operation IDs are the handler function names (the web client is named after them).
- One uvicorn worker. No `--workers`.
- No product code was written before today; kit files enter as fresh commits, credited in the README.

## Review Focus

1. Approve pressed twice, or retried by the network: one hold, one run. Test in Task 4 (`test_hold_is_idempotent`) and Task 9 (`test_approve_twice_starts_one_run`).
2. A CREEM or Keenable webhook delivered twice, or before the checkout redirect returns: credits granted once; the return page waits. Test in Task 5 (`test_duplicate_creem_event_grants_once`).
3. The agent leaves a half-written or malformed line in `events.jsonl`: the poller skips garbage, never parses a partial line, and resumes from the right offset. Test in Task 8 (`test_split_complete_lines_*`).
4. A GPU job starts with little budget left: it is cut off at the remaining budget, and a job with none left is refused. Test in Task 7 (`test_gpu_refuses_when_budget_spent`, `test_remaining_budget`).
5. An empty or 5,000-character question: rejected with 422 before any paid call. Test in Task 2 (`test_question_length_is_validated`).
6. Two placements race for the same GPU share, or a VM dies mid-job: no share is double-booked, and the stale-job sweep frees it. Test in Task 8b (`test_no_double_booking`, `test_stale_job_freed`).
7. The API restarts while a proposal is being accepted: exactly one track is spawned. Test in Task 8 (`test_accept_spawns_once_across_restart`).
8. An agent asks the LLM gateway for anything after its budget or its run has ended, or tries to read a key: 402 or 401, and no key in any response or log. Test in Task 8c (`test_gateway_never_echoes_key`, `test_gateway_402_at_budget`).
9. A listing webhook delivered twice: one license. Test in Task 9 (`test_duplicate_listing_event_one_license`).

---

## Pivot delta (12:40)

The spec is the source of truth. Per task:

| Task | Change |
|---|---|
| 1 Kit setup | Add `cryptography` to the API deps. Settings gain `JOB_TOKEN_SECRET`, `FERNET_KEY`, `API_PUBLIC_URL`, the platform model price table |
| 2 Contract | Models and fixtures for: `plan.tracks[]`, `gpu_quota_shares`; `run.tracks[]` with `jobs[]`, spend fields, `proposals[]`, `agent`; sources `arch_spec`, `found_by`; board posts; artifacts; listings; `GET /api/gpus`, `/api/agent-models`, `/api/provider-keys`; per-track event cursor. Fixture states add a running project with 3 tracks, packed jobs, a pending proposal, and a done project with a published listing |
| 3 Spikes | Replace with the spike list in the spec (DBOS child workflows and `send`/`recv`; CREEM products and licenses; Boat 4 VMs and outbound HTTPS; pi + Kimi and Claude Code through a stub gateway; 4× H100, MPS packing, MIG) |
| 4 Pricing and ledger | New formulas above; ledger kinds add `sale` and `fee`; tests for each term, failed tracks, rounding once, spawn allowance top-up |
| 5 CREEM and webhooks | Add CREEM product creation and listing checkout; the webhook routes by product to a credit grant or a license; license validation (or own token). Keenable webhook unchanged |
| 6 Map and plan | Fetch prompt adds `arch_spec`; the planner emits tracks, kinds, `depends_on`, estimates and `gpu_quota_shares` with a reason; validation caps tracks at 4 and shares at 16, regenerates once |
| 7 Harness and GPU | `ph` keeps the built `web search` and `web fetch` (contracts 4.5) and gains `post`, `board`, `wait-data`, `propose`, `gpu --shares --async`, `wait`, `put-data`, `publish`, all over HTTPS to `/api/runs/{run}/…` with `PH_RUN_TOKEN`; the in-VM budget logic is removed (the scheduler owns it). `run.sh` dispatches to `harness/agents/{claude-code,pi}/start.sh`. `BRIEF.md` per kind with the share-size table and "launch jobs, not tracks". `run-job` verifies job tokens, pins `--gpus` and `PH_MEM_FRACTION`, adds `put`, drops the global lock. Templates `arch/`, `sim/`, `posttrain/` |
| 8 Launcher, poller, workflows | `run_project` becomes a parent that starts child `run_track` workflows and runs the proposal loop (`DBOS.recv_async`, `review_proposal`, code guards, spawn); then `synthesize`, `collect_artifacts`, `settle`, `create_monitor`. The poller works per track |
| 8b (new) GPU jobs | Slurm places and queues jobs (infra, done: `run-job job`, `queue`). API: a `gpu_jobs` table; quota and budget check, then mint the job token `{job, run, exp, shares, timeout, exp_at}` (reference `mint()` in `infra/gpu/test_run_job.py`); `/api/runs/{run}/jobs*`; `GET /api/gpus` from `run-job queue`. No placement code |
| 8c (new) Gateways | Extend the built `ph web` route family (`api/app/web_proxy.py`): a token per track instead of per run, `ceil(web_calls / 10)` credits at settle, and `/api/runs/{run}/board`, `/proposals`, `/jobs*`, `/publish` with the same token; the LLM gateway at `/api/runs/{run}/llm/…` (OpenAI- and Anthropic-shaped, SSE passthrough, usage metering, 402); provider keys with Fernet |
| 9 Approve, watch, follow-up | Approve takes `agent` and `spawn_allowance_credits`; proposal approve and reject; manual add track; artifact publish; `/api/market/*` |
| 10 End to end | The demo in the spec: golden arch run, agent comparison, sim run, money path with publish, buy and download |

---

## Amendments from `docs/contracts.md`

The contracts doc came after the tasks below were written. Where they differ, the contracts doc wins, and these changes apply:

- **Task 2:** `Metric` gains `id: str | None = None` (`"E1:exact_match"`) and `job_id: str | None = None`. Add `JobInput(path: str, sha256: str | None, bytes: int)`, `Job(job_id, experiment_id, kind: Literal["cpu", "gpu"], command, inputs: list[JobInput], started_at, ended_at, exit_code: int, gpu_seconds: float, log_path, outputs: list[JobInput], log_tail: list[str] = [])` and `Provenance(jobs: list[Job], metrics: list[Metric])`; `Findings` gains `provenance: Provenance | None = None`. Fixtures `fx-done` carry provenance for every metric, and the report cites `[E1:exact_match]` as well as `[S2]`.
- **Task 6:** `PlanDraft` also rejects hypothesis text citing an `[S#]` not in the sources passed in (validate in `make_plan` after the call, regenerate once), and a total `est_gpu_minutes` above 10. `map_step` fails the project at stage `map` with fewer than 3 sources. The launcher (Task 8) uploads the sources as `/work/sources.json`.
- **Task 7:** add Task 7b below. `run.sh` passes `--disallowedTools WebFetch,WebSearch`. `BRIEF.md` documents the `ph` commands in the contracts doc's table 4.2, the citation forms, and that the run is complete only after `ph finish` succeeds.
- **Task 8:** `finish_step` reads `/work/jobs.jsonl` and the metric events, attaches each job's last 40 log lines, stores `Findings.provenance`, and treats findings as valid only when a `finished` event precedes `done`. It re-runs the 4.4 checks with `harness/ph`'s `check_results` logic ported into `app/runlog.py` (same rules, same messages).

## File map (this repo)

| Path | Responsibility |
|---|---|
| `api/app/config.py` | Settings: database, Verda, Keenable, CREEM, Boat, GPU host, pricing |
| `api/app/db.py` | Engine, session, `Base` (from the kit) |
| `api/app/schemas.py` | Every response and request model of the API contract |
| `api/app/fixtures.py` | One fixture project per state, for the web lane |
| `api/app/models.py` | SQLAlchemy tables |
| `api/app/pricing.py` | Pure pricing arithmetic |
| `api/app/ledger.py` | Credit ledger operations |
| `api/app/clients/keenable.py` | Keenable search, fetch, monitors |
| `api/app/clients/creem.py` | CREEM checkout, signature check, credits calls |
| `api/app/clients/boat.py` | Boat REST: create or fork, exec, detached command, stop |
| `api/app/llm.py` | Pydantic AI agents on Verda Inference: queries, plan, triage |
| `api/app/runlog.py` | Pure log parsing: complete lines, event folding |
| `api/app/workflows.py` | DBOS workflows `prepare_project` and `run_project` and their steps |
| `api/app/routes.py` | All `/api` handlers |
| `api/app/main.py` | App, lifespan (create tables, DBOS launch), routers |
| `harness/ph` | In-VM helper: `event`, `gpu`, `filter-agent` |
| `harness/run.sh` | Starts Claude Code, filters its stream, always writes `done` |
| `harness/BRIEF.md` | The researcher's instructions, filled from the plan |
| `harness/bootstrap.sh` | VM setup when no snapshot exists |
| `harness/templates/` | `prep_agnews.py`, `config.yaml`, `score.py` from the Halo runbook |
| `infra/gpu/run-job` | GPU box forced command: `run` and `fetch` |
| `openapi.json` | Committed contract for the web repo |

---

### Task 1: Carry the kit setup into both repos

**Files:**
- Create in `postharmonic`: `api/pyproject.toml`, `api/app/__init__.py`, `api/app/config.py`, `api/app/db.py`, `api/app/main.py`, `api/tests/conftest.py`, `api/tests/test_health.py`, `api/.env.example`, `infra/compose.yaml`, `justfile`, `.gitignore` additions
- Create in `postharmonic-web`: everything under the kit's `web/` except `src/routes/kit.tsx`, `src/routes/evals/`, `src/components/evals/`, `src/components/pass-rate.tsx`, `src/client/`, `openapi.json`
- Modify: both READMEs (credit the kit)

**Interfaces:**
- Produces: `app.config.get_settings()`, `app.db.Base`, `app.db.get_engine()`, `app.db.get_session()`; `just api`, `just db`, `just openapi`.

- [ ] **Step 1: Copy the API skeleton.** From `~/Projects/hackathons/ns27/api` copy `app/__init__.py`, `app/db.py` unchanged, `tests/conftest.py` with the env-var list changed to `("APP_ENV", "DATABASE_URL")`. Do not copy `app/evals/` or its tests.

- [ ] **Step 2: Write `api/pyproject.toml`.**

```toml
[project]
name = "postharmonic-api"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "dbos==3.7.0",
    "fastapi>=0.165.0",
    "httpx>=0.29.0",
    "keenable>=0.3.0",
    "psycopg[binary]>=3.3.9",
    "pydantic-ai-slim[openai]>=2.75.0",
    "pydantic-settings>=2.16.3",
    "sqlalchemy>=2.1.9",
    "uvicorn[standard]>=0.54.0",
]

[dependency-groups]
dev = ["pytest>=9.2.0", "pytest-asyncio>=1.3.0", "ruff>=0.17.6"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
asyncio_mode = "auto"

[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]
```

Run: `cd api && uv sync`. Expected: resolves and installs.

- [ ] **Step 3: Write `api/app/config.py`.**

```python
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Pack(BaseModel):
    id: str
    credits: int
    price_cents: int
    creem_product_id: str = ""


class Pricing(BaseModel):
    base_credits: int = 10
    gpu_minute_credits: int = 2
    hold_factor: float = 1.2
    packs: list[Pack] = Field(
        default_factory=lambda: [
            Pack(id="starter", credits=100, price_cents=1000),
            Pack(id="lab", credits=500, price_cents=4500),
        ]
    )


class Settings(BaseSettings):
    """Read from the environment, then `.env`. Nested groups use `__`: `PRICING__BASE_CREDITS`."""

    model_config = SettingsConfigDict(env_file=".env", env_nested_delimiter="__", extra="ignore")

    app_env: Literal["dev", "demo"] = "dev"
    serve_fixtures: bool = False
    dbos_enabled: bool = True  # tests turn it off: they run on SQLite without workflows
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://postharmonic:postharmonic@localhost:54329/postharmonic"
    )
    public_base_url: str = "http://localhost:8000"

    verda_inference_base_url: str = "https://inference.verda.com/v1"
    verda_inference_key: SecretStr = SecretStr("")
    planner_model: str = "kimi-k3-1-pro"
    cheap_model: str = "deepseek-4-1-flash-1017"

    keenable_api_key: SecretStr = SecretStr("")

    creem_api_base: str = "https://test-api.creem.io/v1"
    creem_api_key: SecretStr = SecretStr("")
    creem_webhook_secret: SecretStr = SecretStr("")
    creem_customer_id: str = ""
    creem_credits_api: bool = False  # set by the CREEM spike

    boat_api_base: str = "https://boat.dev/api/v1"
    boat_api_key: SecretStr = SecretStr("")
    boat_base_snapshot: str = ""  # empty: run harness/bootstrap.sh at launch
    anthropic_api_key: SecretStr = SecretStr("")
    agent_model: str = "claude-sonnet-5-5"
    agent_max_turns: int = 60

    gpu_host: str = ""
    gpu_ssh_private_key: SecretStr = SecretStr("")

    run_cap_seconds: int = 25 * 60
    stall_seconds: int = 5 * 60
    pricing: Pricing = Field(default_factory=Pricing)

    @field_validator("database_url", mode="before")
    @classmethod
    def _use_installed_driver(cls, value: object) -> object:
        # Hosts inject postgres:// or postgresql://, which SQLAlchemy maps to psycopg2.
        if isinstance(value, str):
            for prefix in ("postgres://", "postgresql://"):
                if value.startswith(prefix):
                    return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
```

- [ ] **Step 4: Write `api/app/main.py` with the health route and the kit's operation-id rule.**

```python
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from app.db import Base, get_engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # No migrations today: tables are created on start.
    Base.metadata.create_all(get_engine())
    yield


def _operation_id(route: APIRoute) -> str:
    # The web client names its functions after operation IDs.
    return route.name


app = FastAPI(title="postharmonic", lifespan=lifespan, generate_unique_id_function=_operation_id)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 5: Write `api/tests/test_health.py`, run it.**

```python
from fastapi.testclient import TestClient

from app.main import app


def test_health(database):
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
```

Run: `cd api && uv run pytest -q`. Expected: 1 passed.

- [ ] **Step 6: Write `infra/compose.yaml`** as the kit's, with service `db`, user, password and database all `postharmonic`, port `127.0.0.1:54329:5432`.

- [ ] **Step 7: Write the `justfile`.**

```just
set dotenv-load
set dotenv-filename := "api/.env"

default:
    @just --list

# Start Postgres and wait until it accepts connections.
db:
    docker compose -f infra/compose.yaml up -d --wait

# Run the API on :8000. One worker: DBOS and settlement assume a single process.
api: db
    cd api && uv run uvicorn app.main:app --reload

# Write openapi.json for the web repo. Commit it after every endpoint change.
openapi:
    cd api && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=1))" > ../openapi.json

test:
    cd api && uv run ruff check . && uv run pytest -q
```

- [ ] **Step 8: Copy the web kit into `postharmonic-web`** (excluding the files listed above), point `openapi-ts.config.ts` at `../postharmonic/openapi.json`, remove the `/kit` and `/evals` links from `src/components/shell/nav.ts`. Run: `pnpm install && pnpm build`. Expected: build succeeds. If pnpm refuses a package under 24 hours old, wait or pin the previous version; do not override the check.

- [ ] **Step 9: Credit the kit** in both READMEs under Credits: "Setup adapted from the team's pre-event starter kit (FastAPI, Postgres compose, justfile; React shell, tokens and vendored shadcn primitives)."

- [ ] **Step 10: Commit both repos** (`git commit -s`), push.

---

### Task 2: Response models, fixtures and the contract endpoints

**Files:**
- Create: `api/app/schemas.py`, `api/app/fixtures.py`, `api/app/routes.py`, `api/tests/test_contract.py`, `openapi.json`
- Modify: `api/app/main.py` (include router)

**Interfaces:**
- Consumes: `get_settings()` (Task 1).
- Produces: every model below by these exact names; `routes.router`; fixture ids `fx-mapping`, `fx-planning`, `fx-planned`, `fx-running`, `fx-done`, `fx-failed`.

- [ ] **Step 1: Write `api/app/schemas.py`.**

```python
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


class Hypothesis(BaseModel):
    id: str  # "H1"
    text: str


class PlannedExperiment(BaseModel):
    id: str  # "E1"
    hypothesis_id: str
    title: str
    measures: str
    est_gpu_minutes: int = Field(ge=0, le=20)


class Plan(BaseModel):
    hypotheses: list[Hypothesis]
    experiments: list[PlannedExperiment]
    est_credits: int
    reserve_credits: int


class Metric(BaseModel):
    name: str
    value: float
    baseline: float | None = None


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


class Findings(BaseModel):
    hypotheses: list[HypothesisVerdict]
    experiments: list[ExperimentResult]
    report_md: str
    next_directions: list[str]


class WatchHit(BaseModel):
    id: str
    url: str
    title: str
    published_at: datetime | None = None
    relevance_note: str
    follow_up_project_id: str | None = None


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
    source: Literal["agent", "run"]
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
```

- [ ] **Step 2: Write `api/app/fixtures.py`.** One `Project` per state, built from the demo question and realistic values: 8 sources with ids `S1`–`S8` (real-looking arXiv titles about LoRA rank, marked `"title": "[fixture] ..."`), plan with H1 ("LoRA SFT beats the base model on exact match") and H2 ("r=64 beats r=8 by more than 2 points"), experiments E1 (r=8, est 3 min) and E2 (r=64, est 4 min); `fx-running` with E1 done (`metrics=[Metric(name="exact_match", value=0.86, baseline=0.41)]`) and E2 running; `fx-done` with findings, a 6-paragraph `report_md` citing `[S2]` and `[S5]`, and a watch with one hit; `fx-failed` with `Failure(stage="map", service="keenable", message="fetch timed out after 20 s")`. Also `FIXTURE_EVENTS: list[Event]` (30 events mixing `source="agent"` tool calls and `source="run"` experiment events) and `FIXTURE_CREDITS: Credits` (grant 100, hold 29, release 29, charge 22).

- [ ] **Step 3: Write the failing contract test `api/tests/test_contract.py`.**

```python
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import Credits, Event, Project


@pytest.fixture
def client(database, monkeypatch):
    monkeypatch.setenv("SERVE_FIXTURES", "true")
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize(
    "pid", ["fx-mapping", "fx-planning", "fx-planned", "fx-running", "fx-done", "fx-failed"]
)
def test_fixture_projects_match_the_contract(client, pid):
    body = client.get(f"/api/projects/{pid}").json()
    assert Project.model_validate(body).id == pid


def test_events_after_seq(client):
    events = [Event.model_validate(e) for e in client.get("/api/projects/fx-running/events?after=10").json()]
    assert events and all(e.seq > 10 for e in events)


def test_credits_carry_packs(client):
    assert {p.id for p in Credits.model_validate(client.get("/api/credits").json()).packs} == {"starter", "lab"}


def test_question_length_is_validated(client):
    assert client.post("/api/projects", json={"question": ""}).status_code == 422
    assert client.post("/api/projects", json={"question": "x" * 5000}).status_code == 422
```

Run: `uv run pytest tests/test_contract.py -q`. Expected: FAIL (404s).

- [ ] **Step 4: Write `api/app/routes.py` serving fixtures when `serve_fixtures` is on.** Every endpoint in the spec's contract table exists now with its final signature and response model. Each handler starts with `if get_settings().serve_fixtures: return <fixture>`; the database branch raises `HTTPException(501)` until later tasks fill it. Handler names (operation ids): `create_project`, `list_projects`, `get_project`, `approve_project`, `list_events`, `check_watch`, `start_follow_up`, `get_credits`, `create_checkout`, `creem_webhook`, `keenable_webhook`, `get_desktop`. Include the router in `main.py`.

- [ ] **Step 5: Run the tests.** Run: `uv run pytest -q`. Expected: all pass.

- [ ] **Step 6: Write and commit `openapi.json`.** Run: `just openapi`. Commit `api/` and `openapi.json`, push, and tell the web lane the contract is live (`SERVE_FIXTURES=true just api`).

---

### Task 3: Spikes (each 30 minutes at most; scripts kept as smoke tests)

**Files:**
- Create: `api/scripts/spike_dbos.py`, `api/scripts/spike_creem.py`, `api/scripts/spike_boat.py`, `api/scripts/spike_map.py`, `api/scripts/spike_monitor.py`, `docs/research/2026-12-03-spike-results.md`

Each spike writes its measured facts (endpoint paths, field names, timings, failures) into `spike-results.md`, because later tasks read them from there. These five are independent and can run in parallel.

- [ ] **Step 1: DBOS.** `spike_dbos.py` starts a FastAPI app with `DBOS(config={"name": "spike", "system_database_url": <database_url>})`, `DBOS.launch()` in the lifespan, and an async workflow with `step_a` → `await DBOS.sleep_async(20)` → `step_b`, each step appending to a file. Start it with workflow id `spike-1`, kill the process during the sleep, restart, and confirm `step_b` runs once and `step_a` does not re-run. Record: works or not. If not, Task 8 and Task 9 run workflows as asyncio tasks with the same steps.

- [ ] **Step 2: CREEM.** With `CREEM_API_KEY` (or a keyless sandbox from `POST https://test-api.creem.io/v1/sandboxes` with header `User-Agent: postharmonic-spike/0.1`): create the two products (one-time, 1000 and 4500 cents), create a checkout for one with `success_url`, pay with card `4111 1111 1111 1111`, receive the webhook through `creem listen --forward-to http://localhost:8000/api/webhooks/creem`, and record the event type and payload fields (event id, checkout id, product id, customer id). Then find CREEM's customer-credits endpoints in `https://docs.creem.io/llms.txt` and try grant, consume and balance for that customer. Record the paths and bodies, and set `creem_credits_api` to true only if all three work in test mode.

- [ ] **Step 3: Boat.** Using `https://docs.boat.dev/openapi/boat-v1.yaml`: create a sandbox (`POST /sandboxes` `{"ttlSeconds": 3600}`), and if a base snapshot exists, fork it instead (record the fork endpoint). Upload a file by `POST /sandboxes/{id}/commands` with `printf %s <base64> | base64 -d > /work/x`. Check which user commands run as and create a non-root user if needed. Start `claude -p "print hello and exit" --output-format stream-json --verbose --dangerously-skip-permissions` as that user with `"detached": true` and `ANTHROPIC_API_KEY` in its env, then read its output with `GET /commands/{pid}` by offset and read `/work/x` from a byte offset with `tail -c +N`. Record each path, the request and response fields, and the time to boot.

- [ ] **Step 4: Map timing.** With Pydantic AI on Verda Inference: `cheap_model` writes 3 queries for the demo question; Keenable `POST /v1/search` (mode `pro`, `max_results` 8) for each; 8 concurrent `POST /v1/fetch` calls with `content.schema` asking for `{claim, method, key_numbers, quote}` (fall back to `content.prompt` if the schema form fails); then `planner_model` with `reasoning_effort` low produces a `Plan`. Record each stage's latency and whether the schema extraction works.

- [ ] **Step 5: Keenable Monitors.** Create a search monitor with no schedule and no webhook through the SDK (`Keenable().monitors.create(name=..., search={"query": ...})`), `trigger` it, read `results`, trigger again within 10 minutes. Record whether the second trigger is allowed and whether a fresh monitor reports results.

- [ ] **Step 6: Commit** the scripts and `spike-results.md`.

---

### Task 4: Tables, pricing and the ledger

**Files:**
- Create: `api/app/models.py`, `api/app/pricing.py`, `api/app/ledger.py`, `api/tests/test_pricing.py`, `api/tests/test_ledger.py`

**Interfaces:**
- Produces: `pricing.reserve_credits(est_gpu_minutes: int) -> int`, `pricing.gpu_budget_seconds(reserve: int) -> int`, `pricing.charge(gpu_seconds: float, finished: bool, reserve: int) -> int`; `ledger.totals(s) -> tuple[int, int, int]` (balance, held, available), `ledger.grant(s, credits, key, creem_ref) -> bool`, `ledger.hold(s, run_id, project_id, credits) -> bool`, `ledger.settle(s, run_id, project_id, charge, held) -> bool`, `ledger.entries(s) -> list[models.LedgerRow]`; tables `ProjectRow`, `RunRow`, `EventRow`, `WatchHitRow`, `LedgerRow`, `WebhookEventRow`.

- [ ] **Step 1: Write the failing tests.**

```python
# api/tests/test_pricing.py
from app import pricing


def test_reserve_rounds_up_with_headroom():
    assert pricing.reserve_credits(7) == 29  # ceil(1.2 * (10 + 14)) = ceil(28.8)


def test_budget_from_reserve():
    assert pricing.gpu_budget_seconds(29) == 570  # (29 - 10) / 2 * 60


def test_finished_run_charge_rounds_gpu_minutes_up():
    assert pricing.charge(gpu_seconds=361, finished=True, reserve=29) == 10 + 2 * 7


def test_failed_run_pays_gpu_only():
    assert pricing.charge(gpu_seconds=60, finished=False, reserve=29) == 2


def test_charge_never_exceeds_hold():
    assert pricing.charge(gpu_seconds=3600, finished=True, reserve=29) == 29
```

```python
# api/tests/test_ledger.py
from sqlalchemy.orm import Session

from app import ledger
from app.db import Base, get_engine


def _session():
    Base.metadata.create_all(get_engine())
    return Session(get_engine())


def test_grant_hold_settle(database):
    with _session() as s:
        assert ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        assert ledger.hold(s, "run1", "p1", 29)
        assert ledger.totals(s) == (100, 29, 71)
        assert ledger.settle(s, "run1", "p1", charge=24, held=29)
        assert ledger.totals(s) == (76, 0, 76)


def test_hold_is_idempotent(database):
    with _session() as s:
        ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        assert ledger.hold(s, "run1", "p1", 29)
        assert not ledger.hold(s, "run1", "p1", 29)
        assert ledger.totals(s) == (100, 29, 71)


def test_settle_is_idempotent(database):
    with _session() as s:
        ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        ledger.hold(s, "run1", "p1", 29)
        assert ledger.settle(s, "run1", "p1", charge=24, held=29)
        assert not ledger.settle(s, "run1", "p1", charge=24, held=29)
        assert ledger.totals(s) == (76, 0, 76)
```

Run: `uv run pytest tests/test_pricing.py tests/test_ledger.py -q`. Expected: FAIL (modules missing).

- [ ] **Step 2: Write `api/app/pricing.py`.**

```python
import math

from app.config import get_settings


def _p():
    return get_settings().pricing


def reserve_credits(est_gpu_minutes: int) -> int:
    p = _p()
    return math.ceil(p.hold_factor * (p.base_credits + p.gpu_minute_credits * est_gpu_minutes))


def gpu_budget_seconds(reserve: int) -> int:
    p = _p()
    return int((reserve - p.base_credits) / p.gpu_minute_credits * 60)


def charge(gpu_seconds: float, finished: bool, reserve: int) -> int:
    p = _p()
    gpu = p.gpu_minute_credits * math.ceil(gpu_seconds / 60)
    return min(reserve, (p.base_credits if finished else 0) + gpu)
```

- [ ] **Step 3: Write `api/app/models.py`.**

```python
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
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
    origin_hit_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    findings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    monitor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    monitor_secret: Mapped[str | None] = mapped_column(String(128), nullable=True)
    watch_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class RunRow(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), unique=True)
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


class WebhookEventRow(Base):
    __tablename__ = "webhook_events"
    id: Mapped[str] = mapped_column(String(128), primary_key=True)  # "<provider>:<event id>"
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
```

- [ ] **Step 4: Write `api/app/ledger.py`.**

```python
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import LedgerRow


def _add(s: Session, key: str, kind: str, credits: int, project_id=None, creem_ref=None) -> bool:
    # ponytail: check-then-insert is safe with one worker; use ON CONFLICT if that changes.
    if s.scalar(select(LedgerRow.id).where(LedgerRow.key == key)) is not None:
        return False
    s.add(LedgerRow(key=key, kind=kind, credits=credits, project_id=project_id, creem_ref=creem_ref))
    s.commit()
    return True


def totals(s: Session) -> tuple[int, int, int]:
    sums = dict(s.execute(select(LedgerRow.kind, func.sum(LedgerRow.credits)).group_by(LedgerRow.kind)).all())
    balance = sums.get("grant", 0) - sums.get("charge", 0)
    held = sums.get("hold", 0) - sums.get("release", 0)
    return balance, held, balance - held


def grant(s: Session, credits: int, key: str, creem_ref: str | None) -> bool:
    return _add(s, f"grant:{key}", "grant", credits, creem_ref=creem_ref)


def hold(s: Session, run_id: str, project_id: str, credits: int) -> bool:
    return _add(s, f"{run_id}:hold", "hold", credits, project_id)


def settle(s: Session, run_id: str, project_id: str, charge: int, held: int) -> bool:
    if not _add(s, f"{run_id}:charge", "charge", charge, project_id):
        return False
    _add(s, f"{run_id}:release", "release", held, project_id)
    return True


def entries(s: Session) -> list[LedgerRow]:
    return list(s.scalars(select(LedgerRow).order_by(LedgerRow.id.desc())))
```

- [ ] **Step 5: Run the tests.** Run: `uv run pytest tests/test_pricing.py tests/test_ledger.py -q`. Expected: all pass.

- [ ] **Step 6: Commit.**

---

### Task 5: CREEM checkout and webhook, Keenable webhook verification

**Files:**
- Create: `api/app/clients/__init__.py`, `api/app/clients/creem.py`, `api/tests/test_webhooks.py`
- Modify: `api/app/routes.py` (`get_credits`, `create_checkout`, `creem_webhook`, `keenable_webhook`)

**Interfaces:**
- Consumes: `ledger.grant/totals/entries` (Task 4); CREEM payload field names from `spike-results.md` (Task 3 step 2).
- Produces: `creem.verify(raw: bytes, signature: str, secret: str) -> bool`, `async creem.create_checkout(pack: Pack, success_url: str) -> str`, `async creem.consume(credits: int, key: str) -> None` (no-op unless `creem_credits_api`).

- [ ] **Step 1: Write the failing tests.**

```python
# api/tests/test_webhooks.py
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.clients import creem
from app.main import app

SECRET = "whsec_test"


def _sign(body: bytes) -> str:
    return hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def test_verify_accepts_valid_and_rejects_tampered():
    body = b'{"id":"evt_1"}'
    assert creem.verify(body, _sign(body), SECRET)
    assert not creem.verify(body + b" ", _sign(body), SECRET)


def _paid_event(event_id: str, product_id: str) -> bytes:
    # Field names: replace with the ones recorded in spike-results.md if they differ.
    return json.dumps({
        "id": event_id,
        "eventType": "checkout.completed",
        "object": {"id": "chk_1", "product": {"id": product_id}, "customer": {"id": "cus_1"}},
    }).encode()


def test_duplicate_creem_event_grants_once(database, monkeypatch):
    monkeypatch.setenv("CREEM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("PRICING__PACKS", json.dumps([{"id": "starter", "credits": 100, "price_cents": 1000, "creem_product_id": "prod_1"}]))
    with TestClient(app) as client:
        body = _paid_event("evt_1", "prod_1")
        for _ in range(2):
            r = client.post("/api/webhooks/creem", content=body, headers={"creem-signature": _sign(body)})
            assert r.status_code == 200
        assert client.get("/api/credits").json()["available"] == 100


def test_unknown_product_grants_nothing(database, monkeypatch):
    monkeypatch.setenv("CREEM_WEBHOOK_SECRET", SECRET)
    with TestClient(app) as client:
        body = _paid_event("evt_2", "prod_unknown")
        client.post("/api/webhooks/creem", content=body, headers={"creem-signature": _sign(body)})
        assert client.get("/api/credits").json()["available"] == 0


def test_bad_signature_is_401(database, monkeypatch):
    monkeypatch.setenv("CREEM_WEBHOOK_SECRET", SECRET)
    with TestClient(app) as client:
        r = client.post("/api/webhooks/creem", content=b"{}", headers={"creem-signature": "00"})
        assert r.status_code == 401
```

Run: expected FAIL.

- [ ] **Step 2: Write `api/app/clients/creem.py`.**

```python
import hashlib
import hmac

import httpx

from app.config import Pack, get_settings

_UA = {"User-Agent": "postharmonic/0.1"}  # CREEM refuses Python's default user agent


def verify(raw: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def _client() -> httpx.AsyncClient:
    st = get_settings()
    return httpx.AsyncClient(
        base_url=st.creem_api_base,
        headers={**_UA, "x-api-key": st.creem_api_key.get_secret_value()},
        timeout=15,
    )


async def create_checkout(pack: Pack, success_url: str) -> str:
    body = {"product_id": pack.creem_product_id, "success_url": success_url}
    if get_settings().creem_customer_id:
        body["customer"] = {"id": get_settings().creem_customer_id}
    async with _client() as c:
        r = await c.post("/checkouts", json=body)
        r.raise_for_status()
        return r.json()["checkout_url"]


async def consume(credits: int, key: str) -> None:
    """Debit CREEM customer credits at settle. Path and body come from the CREEM spike."""
    st = get_settings()
    if not st.creem_credits_api:
        return
    async with _client() as c:
        r = await c.post(
            "/credits/consume",  # replace with the path recorded in spike-results.md
            json={"customer_id": st.creem_customer_id, "amount": credits},
            headers={"Idempotency-Key": key},
        )
        r.raise_for_status()
```

- [ ] **Step 3: Implement the four routes.** `creem_webhook(request: Request)` reads `raw = await request.body()`, returns 401 unless `creem.verify(raw, request.headers.get("creem-signature", ""), secret)`, parses JSON, skips the event when `WebhookEventRow(id=f"creem:{event_id}")` exists, otherwise stores it and, for the paid event type, finds the pack whose `creem_product_id` matches the product id and calls `ledger.grant(s, pack.credits, key=checkout_id, creem_ref=checkout_id)`. Unknown products grant nothing. `get_credits` returns `Credits` from `ledger.totals`, `ledger.entries` and the settings packs. `create_checkout` looks up the pack (404 if unknown) and returns `CheckoutOut(checkout_url=await creem.create_checkout(pack, f"{public_base_url}/credits/return?project={project_id or ''}"))`. `keenable_webhook(project_id, request)` loads the project's `monitor_secret`, verifies with Keenable's `verify_webhook(raw, request.headers, secret)` (401 on failure), dedups on `keenable:{event id}`, and stores a `WatchHitRow` from `data.result` with an empty `relevance_note` (triage happens in Task 9).

- [ ] **Step 4: Run all tests.** Expected: pass.

- [ ] **Step 5: Commit, `just openapi`, push.**

---

### Task 6: Map and plan (`prepare_project`)

**Files:**
- Create: `api/app/clients/keenable.py`, `api/app/llm.py`, `api/app/workflows.py` (first half), `api/tests/test_plan_validation.py`
- Modify: `api/app/main.py` (DBOS launch in lifespan), `api/app/routes.py` (`create_project`, `list_projects`, `get_project` database branch)

**Interfaces:**
- Consumes: spike timings and extraction form (Task 3 step 4); `pricing.reserve_credits` (Task 4).
- Produces: `async keenable.search(query: str, n: int) -> list[dict]`, `async keenable.fetch(urls: list[str], prompt: str, schema: dict | None) -> list[dict]`; `llm.write_queries(question) -> list[str]`, `llm.make_plan(question, sources: list[Source]) -> PlanDraft`; `workflows.prepare_project(project_id: str)`; `workflows.to_plan(draft: PlanDraft) -> Plan`.

- [ ] **Step 1: Write the failing test.**

```python
# api/tests/test_plan_validation.py
import pytest
from pydantic import ValidationError

from app.llm import PlanDraft
from app.workflows import to_plan

DRAFT = {
    "hypotheses": [{"id": "H1", "text": "LoRA beats base"}],
    "experiments": [
        {"id": "E1", "hypothesis_id": "H1", "title": "r=8", "measures": "exact match", "est_gpu_minutes": 3},
        {"id": "E2", "hypothesis_id": "H1", "title": "r=64", "measures": "exact match", "est_gpu_minutes": 4},
    ],
}


def test_plan_prices_from_estimates():
    plan = to_plan(PlanDraft.model_validate(DRAFT))
    assert plan.reserve_credits == 29 and plan.est_credits == 24


def test_experiment_must_reference_a_hypothesis():
    bad = {**DRAFT, "experiments": [{**DRAFT["experiments"][0], "hypothesis_id": "H9"}]}
    with pytest.raises(ValidationError):
        PlanDraft.model_validate(bad)
```

- [ ] **Step 2: Write `api/app/llm.py`.**

```python
from pydantic import BaseModel, model_validator
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from app.config import get_settings
from app.schemas import Hypothesis, PlannedExperiment, Source


class PlanDraft(BaseModel):
    hypotheses: list[Hypothesis]
    experiments: list[PlannedExperiment]

    @model_validator(mode="after")
    def _experiments_reference_hypotheses(self):
        ids = {h.id for h in self.hypotheses}
        if not self.experiments or any(e.hypothesis_id not in ids for e in self.experiments):
            raise ValueError("every experiment must reference a hypothesis")
        return self


def _model(name: str) -> OpenAIChatModel:
    st = get_settings()
    provider = OpenAIProvider(
        base_url=st.verda_inference_base_url, api_key=st.verda_inference_key.get_secret_value()
    )
    return OpenAIChatModel(name, provider=provider)


_LOW = {"openai_reasoning_effort": "low", "max_tokens": 4000, "timeout": 60}

PLANNER_RULES = """You plan ML experiments that run on one H100 in under 10 GPU-minutes in total.
Experiments are LoRA SFT runs on Qwen/Qwen3-0.6B or small CPU analyses, compared against a baseline.
Write 1-3 hypotheses and 2-3 experiments. Cite sources by id (S1..S8) in hypothesis text.
est_gpu_minutes is an honest estimate per experiment; their sum must be at most 10."""


async def write_queries(question: str) -> list[str]:
    agent = Agent(_model(get_settings().cheap_model), output_type=list[str],
                  instructions="Write exactly 3 web search queries that find the research most relevant to the question.")
    return (await agent.run(question, model_settings=_LOW)).output[:3]


async def make_plan(question: str, sources: list[Source]) -> PlanDraft:
    agent = Agent(_model(get_settings().planner_model), output_type=PlanDraft, instructions=PLANNER_RULES)
    context = "\n".join(f"[{s.id}] {s.title}: {s.claim} ({s.key_numbers})" for s in sources)
    return (await agent.run(f"Question: {question}\n\nSources:\n{context}", model_settings=_LOW)).output


async def triage(question: str, title: str, snippet: str) -> str:
    agent = Agent(_model(get_settings().cheap_model), output_type=str,
                  instructions="In one sentence, say how this new result bears on the research question, or say it is unrelated.")
    return (await agent.run(f"Question: {question}\nNew result: {title}\n{snippet}", model_settings=_LOW)).output
```

- [ ] **Step 3: Write `api/app/clients/keenable.py`** with httpx against `https://api.keenable.ai`, header `X-API-Key`, timeout 20 s: `search` posts `/v1/search` `{"query", "mode": "pro", "max_results": n}` and returns `results`; `fetch` posts `/v1/fetch` `{"urls", "content": {"prompt", "schema"?}}` and returns `results` (each has `content` or `error`). Monitors use the SDK in Task 9.

- [ ] **Step 4: Write the first half of `api/app/workflows.py`.**

```python
import asyncio
import math

from dbos import DBOS
from sqlalchemy.orm import Session

from app import pricing
from app.clients import keenable
from app.db import get_engine
from app.llm import PlanDraft, make_plan, write_queries
from app.models import ProjectRow
from app.schemas import Plan, Source

EXTRACT_PROMPT = "Extract the paper's main claim, its method, its key numbers, and one verbatim quote that supports the claim."
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("claim", "method", "key_numbers", "quote")},
    "required": ["claim", "method", "key_numbers", "quote"],
}


def to_plan(draft: PlanDraft) -> Plan:
    minutes = sum(e.est_gpu_minutes for e in draft.experiments)
    p = pricing._p()
    return Plan(
        hypotheses=draft.hypotheses,
        experiments=draft.experiments,
        est_credits=p.base_credits + p.gpu_minute_credits * minutes,
        reserve_credits=pricing.reserve_credits(minutes),
    )


def _update(project_id: str, **fields) -> None:
    with Session(get_engine()) as s:
        row = s.get(ProjectRow, project_id)
        for k, v in fields.items():
            setattr(row, k, v)
        s.commit()


@DBOS.step()
async def map_step(project_id: str, question: str) -> list[dict]:
    queries = await write_queries(question)
    hits = [h for q in queries for h in await keenable.search(q, 8)]
    urls = list(dict.fromkeys(h["url"] for h in hits))[:8]
    fetched = await asyncio.gather(*(keenable.fetch([u], EXTRACT_PROMPT, EXTRACT_SCHEMA) for u in urls))
    by_url = {h["url"]: h for h in hits}
    sources = []
    for i, (url, res) in enumerate(zip(urls, fetched, strict=True), start=1):
        r = res[0]
        if "error" in r:
            continue
        fields = r["content"] if isinstance(r["content"], dict) else {"claim": r["content"][:400], "method": "", "key_numbers": "", "quote": ""}
        sources.append(Source(id=f"S{i}", url=url, title=r.get("title") or by_url[url].get("title", url),
                              published_at=by_url[url].get("published_at"), **fields).model_dump(mode="json"))
    _update(project_id, sources=sources, status="planning")
    return sources


@DBOS.step()
async def plan_step(project_id: str, question: str, sources: list[dict]) -> dict:
    srcs = [Source.model_validate(s) for s in sources]
    try:
        draft = await make_plan(question, srcs)
    except Exception:
        draft = await make_plan(question, srcs)  # one regeneration, then the workflow fails the project
    plan = to_plan(draft).model_dump(mode="json")
    _update(project_id, plan=plan, status="planned")
    return plan


@DBOS.workflow()
async def prepare_project(project_id: str, question: str) -> None:
    try:
        sources = await map_step(project_id, question)
        await plan_step(project_id, question, sources)
    except Exception as e:  # noqa: BLE001 - every failure is shown on the page
        await fail_step(project_id, "prepare", type(e).__name__, str(e)[:300])


@DBOS.step()
async def fail_step(project_id: str, stage: str, service: str, message: str) -> None:
    _update(project_id, status="failed", failure={"stage": stage, "service": service, "message": message})
```

If the DBOS spike failed, drop the decorators and start `prepare_project` with `asyncio.create_task`.

- [ ] **Step 5: Launch DBOS in the lifespan.** In `main.py`: before `app` is created, `DBOS(config={"name": "postharmonic", "system_database_url": get_settings().database_url.get_secret_value()})`; in the lifespan after `create_all`, `DBOS.launch()`; after `yield`, `DBOS.destroy()`. Skip all three when `dbos_enabled` is false, and add `monkeypatch.setenv("DBOS_ENABLED", "false")` to the `isolated_settings` fixture in `tests/conftest.py`, so unit tests run on SQLite without workflows.

- [ ] **Step 6: Database branch of `create_project`, `list_projects`, `get_project`.** `create_project` inserts `ProjectRow(id=uuid4().hex[:12], status="mapping")`, then `await DBOS.start_workflow_async(prepare_project, id, question)` under `SetWorkflowID(f"prepare-{id}")`, and returns the project. `get_project` builds `Project` from the row, its run (Task 8) and its hits.

- [ ] **Step 7: Run tests, then the demo question end to end against real services.** Run: `uv run pytest -q`, then `just api` and `curl -X POST localhost:8000/api/projects -d '{"question": "..."}' -H 'content-type: application/json'`, poll `GET /api/projects/{id}` until `planned`. Expected: 6–8 sources and a plan, under the timing recorded in the spike.

- [ ] **Step 8: Commit, `just openapi`, push.**

---

### Task 7: In-VM harness and the GPU forced command

**Files:**
- Create: `harness/ph`, `harness/run.sh`, `harness/BRIEF.md`, `harness/bootstrap.sh`, `harness/templates/` (`prep_agnews.py`, `config.yaml`, `score.py` from the Halo runbook), `harness/test_ph.py`, `infra/gpu/run-job`

**Interfaces:**
- Produces: `ph event <type> <message> [--key value]...`; `ph gpu <experiment_id> -- <command...>` (exit 3 when no budget); `ph filter-agent` (stdin stream-json → stdout filtered lines); env `PH_WORK` (default `/work`), `PH_RUN_ID`, `PH_GPU_HOST`, `PH_GPU_KEY`, `PH_GPU_BUDGET_S`; GPU box commands `run <run_id> <exp_id> <timeout_s> -- <cmd>` (stdin: tar of the experiment dir) and `fetch <run_id> <exp_id>` (stdout: tar of `out/`).

- [ ] **Step 1: Write the failing tests `harness/test_ph.py`** (run with `python3 -m pytest harness -q`; `ph` is imported by path).

```python
import importlib.machinery
import importlib.util
import json
import pathlib

HERE = pathlib.Path(__file__).parent
_loader = importlib.machinery.SourceFileLoader("ph", str(HERE / "ph"))
_spec = importlib.util.spec_from_loader("ph", _loader)
ph = importlib.util.module_from_spec(_spec)
_loader.exec_module(ph)


def test_event_appends_one_valid_line(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    ph.main(["event", "metric", "exact match", "--experiment_id", "E1", "--name", "exact_match", "--value", "0.86"])
    line = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])
    assert line["type"] == "metric" and line["value"] == 0.86 and line["experiment_id"] == "E1"


def test_remaining_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    monkeypatch.setenv("PH_GPU_BUDGET_S", "570")
    (tmp_path / ".gpu_used").write_text("500.5")
    assert ph.remaining_budget() == 69


def test_gpu_refuses_when_budget_spent(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    monkeypatch.setenv("PH_GPU_BUDGET_S", "570")
    (tmp_path / ".gpu_used").write_text("570")
    assert ph.main(["gpu", "E1", "--", "true"]) == 3
    assert json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])["type"] == "error"


def test_filter_agent_keeps_text_and_truncated_tool_calls():
    lines = [
        json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Planning E1"}]}}),
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "x" * 900}}]}}),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "huge"}]}}),
        json.dumps({"type": "result", "total_cost_usd": 0.42, "num_turns": 12}),
    ]
    out = [json.loads(o) for o in ph.filter_lines(lines)]
    assert [o["type"] for o in out] == ["text", "tool", "result"]
    assert len(out[1]["message"]) <= 520 and out[2]["cost_usd"] == 0.42
```

Run: `python3 -m pytest harness -q`. Expected: FAIL.

- [ ] **Step 2: Write `harness/ph`** (stdlib only, executable, `#!/usr/bin/env python3`).

```python
#!/usr/bin/env python3
"""postharmonic in-VM helper. See docs/superpowers/specs/2026-12-03-postharmonic-design.md, Run harness."""

import fcntl
import json
import os
import pathlib
import shlex
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime


def _work() -> pathlib.Path:
    return pathlib.Path(os.environ.get("PH_WORK", "/work"))


def _now() -> str:
    return datetime.now(UTC).isoformat()


def emit(type_: str, message: str, **fields) -> None:
    line = json.dumps({"ts": _now(), "type": type_, "message": message, **fields})
    with open(_work() / "events.jsonl", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)  # ph gpu's heartbeat thread and the agent write concurrently
        f.write(line + "\n")


def _coerce(v: str):
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return v


def _used() -> float:
    p = _work() / ".gpu_used"
    return float(p.read_text()) if p.exists() else 0.0


def remaining_budget() -> int:
    return int(float(os.environ.get("PH_GPU_BUDGET_S", "0")) - _used())


def _add_used(seconds: float) -> None:
    (_work() / ".gpu_used").write_text(str(_used() + seconds))


def gpu(exp_id: str, cmd: list[str]) -> int:
    left = remaining_budget()
    if left <= 0:
        emit("error", "GPU budget spent; job refused", experiment_id=exp_id)
        return 3
    host, key, run_id = os.environ["PH_GPU_HOST"], os.environ["PH_GPU_KEY"], os.environ["PH_RUN_ID"]
    ssh = ["ssh", "-i", key, "-o", "StrictHostKeyChecking=accept-new", "-o", "BatchMode=yes", host]
    exp_dir = _work() / "exp" / exp_id
    emit("experiment", f"GPU job started: {' '.join(cmd)[:200]}", experiment_id=exp_id, status="running")
    start = time.monotonic()
    stop = threading.Event()

    def heartbeat():
        while not stop.wait(30):
            emit("heartbeat", "GPU job running", experiment_id=exp_id, gpu_seconds=round(_used() + time.monotonic() - start, 1))

    threading.Thread(target=heartbeat, daemon=True).start()
    remote = f"run {run_id} {exp_id} {left} -- {shlex.join(cmd)}"
    with open(exp_dir / "gpu.log", "w") as log:
        tar = subprocess.Popen(["tar", "-C", str(exp_dir), "--exclude", "out", "-cf", "-", "."], stdout=subprocess.PIPE)
        code = subprocess.call([*ssh, remote], stdin=tar.stdout, stdout=log, stderr=subprocess.STDOUT)
        tar.wait()
    stop.set()
    took = time.monotonic() - start
    _add_used(took)
    (exp_dir / "out").mkdir(exist_ok=True)
    fetch = subprocess.Popen([*ssh, f"fetch {run_id} {exp_id}"], stdout=subprocess.PIPE)
    subprocess.call(["tar", "-C", str(exp_dir / "out"), "-xf", "-"], stdin=fetch.stdout)
    fetch.wait()
    status = "done" if code == 0 else "failed"
    tail = (exp_dir / "gpu.log").read_text()[-600:]
    emit("experiment", f"GPU job {status} (exit {code})" + ("" if code == 0 else f": {tail}"),
         experiment_id=exp_id, status=status, gpu_seconds=round(took, 1))
    return code


def filter_lines(lines):
    for raw in lines:
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if msg.get("type") == "assistant":
            for part in msg.get("message", {}).get("content", []):
                if part.get("type") == "text" and part.get("text", "").strip():
                    yield json.dumps({"ts": _now(), "type": "text", "message": part["text"][:2000]})
                elif part.get("type") == "tool_use":
                    detail = json.dumps(part.get("input", {}))[:500]
                    yield json.dumps({"ts": _now(), "type": "tool", "name": part.get("name"), "message": detail})
        elif msg.get("type") == "result":
            yield json.dumps({"ts": _now(), "type": "result", "message": "agent finished",
                              "cost_usd": msg.get("total_cost_usd"), "turns": msg.get("num_turns")})


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: ph event|gpu|filter-agent ...", file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "event":
        type_, message, extra = rest[0], rest[1], rest[2:]
        fields = {extra[i].lstrip("-"): _coerce(extra[i + 1]) for i in range(0, len(extra) - 1, 2)}
        emit(type_, message, **fields)
        return 0
    if cmd == "gpu":
        exp_id, sep = rest[0], rest.index("--")
        return gpu(exp_id, rest[sep + 1:])
    if cmd == "filter-agent":
        for out in filter_lines(sys.stdin):
            print(out, flush=True)
        return 0
    print(f"unknown command {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

- [ ] **Step 3: Run the tests.** Run: `python3 -m pytest harness -q`. Expected: pass.

- [ ] **Step 4: Write `harness/run.sh`.**

```bash
#!/usr/bin/env bash
# Started detached by the API as the non-root user. Always ends with a done line,
# so the API learns the run ended even when Claude Code crashes or forgets.
set -u
cd "${PH_WORK:-/work}"
claude -p "$(cat BRIEF.md)" --output-format stream-json --verbose \
  --model "$PH_MODEL" --max-turns "$PH_MAX_TURNS" --dangerously-skip-permissions \
  2>> agent.err | ph filter-agent >> agent.jsonl
code=${PIPESTATUS[0]}
ph event done "agent exited" --code "$code"
```

- [ ] **Step 5: Write `harness/BRIEF.md`** as a template with `{question}`, `{plan_json}`, `{sources}` placeholders filled by the launcher. It tells the agent, in this order: you are an autonomous ML researcher running the plan below; work in `/work`; for each experiment create `/work/exp/<id>/`, copy files from `/work/templates/` and change only the named fields (`lora_r`, `lora_alpha`, `output_dir`, sample counts); every GPU job goes through `ph gpu <id> -- bash -lc "<command>"`, never `ssh`; record each metric with `ph event metric "<text>" --experiment_id <id> --name <metric> --value <v>`; if a GPU job fails, read `/work/exp/<id>/gpu.log`, fix and retry once, then mark it failed with `ph event experiment "<reason>" --experiment_id <id> --status failed`; at the end write `/work/results.json` in exactly the shape given (shown inline as JSON with `experiments[] {id, status, metrics[] {name, value, baseline}, gpu_seconds}`, `hypotheses[] {id, verdict, evidence}`, `next_directions[]`) and `/work/report.md` citing sources as `[S3]`; do not browse the web; stop when both files are written.

- [ ] **Step 6: Write `harness/bootstrap.sh`** (run as root by the launcher when no snapshot exists): create user `ph` if absent, `mkdir -p /work /opt/ph`, install `ph` and `run.sh` into `/opt/ph` and symlink `ph` into `/usr/local/bin`, write the GPU key from `$PH_GPU_KEY_B64` to `/home/ph/.ssh/gpu` with mode 600, `chown -R ph /work /home/ph`, check `claude --version`.

- [ ] **Step 7: Write `infra/gpu/run-job`** (Python stdlib, installed at `/opt/ph/run-job`, used as `command="/opt/ph/run-job",no-port-forwarding,no-pty` in the GPU box's `authorized_keys`).

```python
#!/usr/bin/env python3
"""SSH forced command on the GPU box. The VM's key can run `run` or `fetch` and nothing else."""

import fcntl
import os
import pathlib
import re
import shlex
import subprocess
import sys

IMAGE = os.environ.get("PH_IMAGE", "halo:hopper-1.3.0")
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def main() -> int:
    args = shlex.split(os.environ.get("SSH_ORIGINAL_COMMAND", ""))
    if len(args) >= 3 and args[0] in ("run", "fetch") and SAFE.match(args[1]) and SAFE.match(args[2]):
        d = pathlib.Path("/data/exp") / args[1] / args[2]
    else:
        print("usage: run RUN EXP TIMEOUT -- CMD | fetch RUN EXP", file=sys.stderr)
        return 2
    if args[0] == "fetch":
        (d / "out").mkdir(parents=True, exist_ok=True)
        return subprocess.call(["tar", "-C", str(d / "out"), "-cf", "-", "."])
    timeout, cmd = int(args[3]), args[args.index("--") + 1:]
    d.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(["tar", "-C", str(d), "-xf", "-"], stdin=sys.stdin)
    with open("/data/gpu.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one job at a time on the one GPU
        return subprocess.call([
            "timeout", str(timeout), "docker", "run", "--rm", "--gpus", "all", "--shm-size=16g",
            "-e", "HF_HOME=/data/hf", "-e", "HF_DATASETS_CACHE=/data/hf/datasets", "-e", "TMPDIR=/data/tmp",
            "-v", "/data:/data", "-w", str(d), IMAGE, "bash", "-lc", shlex.join(cmd),
        ], stdout=sys.stdout, stderr=subprocess.STDOUT)


if __name__ == "__main__":
    sys.exit(main())
```

The waiting time on the lock counts against the job's budget, because `ph` measures wall time. Accepted: one run at a time in the demo.

- [ ] **Step 8: Copy the Halo runbook's `prep_agnews.py`, `config.yaml` and `score.py` into `harness/templates/`**, with `output_dir` and `dataset` paths relative to the experiment directory (`./out`, `./data/train.jsonl`), because `run-job` runs in `/data/exp/<run>/<exp>`. Hand `run-job` and the templates to the infra lane, and run the demo sequence once through `ph gpu` from a Boat VM.

- [ ] **Step 9: Commit.**

---

### Task 7b: Provenance and citation tools in `ph`

**Files:**
- Modify: `harness/ph`, `harness/test_ph.py`

**Interfaces:**
- Consumes: `emit`, `gpu` from Task 7.
- Produces: `ph sources [S#]`, `ph run <exp> -- <cmd>`, `ph metric <exp> <name> <value> --from <path> [--baseline v]`, `ph note <text>`, `ph finish`; `/work/jobs.jsonl`; metric events with `id`, `job_id`, `artifact`; `check_results(work: Path) -> list[str]` (empty means valid).

- [ ] **Step 1: Write the failing tests** (append to `harness/test_ph.py`).

```python
def _job(tmp_path, exp="E1", out_name="score.json", payload='{"exact": 0.862}'):
    exp_dir = tmp_path / "exp" / exp
    (exp_dir / "out").mkdir(parents=True, exist_ok=True)
    (exp_dir / "make.sh").write_text(f"echo '{payload}' > out/{out_name}\n")
    assert ph.main(["run", exp, "--", "bash", "make.sh"]) == 0


def _base(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    (tmp_path / "sources.json").write_text(json.dumps([{"id": "S2", "title": "t", "url": "u", "quote": "q"}]))
    (tmp_path / "plan.json").write_text(json.dumps({"hypotheses": [{"id": "H1", "text": "x"}]}))


def test_run_records_a_job_with_hashed_inputs_and_outputs(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    job = json.loads((tmp_path / "jobs.jsonl").read_text().splitlines()[-1])
    assert job["job_id"] == "J1" and job["exit_code"] == 0 and job["kind"] == "cpu"
    assert [i["path"] for i in job["inputs"]] == ["make.sh"] and job["inputs"][0]["sha256"]
    assert [o["path"] for o in job["outputs"]] == ["out/score.json"]


def test_metric_requires_an_artifact_a_job_produced(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    (tmp_path / "exp" / "E1" / "out" / "forged.json").write_text("{}")
    assert ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/forged.json"]) == 1
    assert ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/score.json", "--baseline", "0.412"]) == 0
    m = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])
    assert (m["id"], m["job_id"], m["baseline"]) == ("E1:exact_match", "J1", 0.412)


def _results(value=0.862, cite="[E1:exact_match]"):
    return {"experiments": [{"id": "E1", "status": "done", "gpu_seconds": 0,
                             "metrics": [{"id": "E1:exact_match", "name": "exact_match", "value": value, "baseline": 0.412}]}],
            "hypotheses": [{"id": "H1", "verdict": "supported", "evidence": f"Rose to 0.862 {cite}, as [S2] found."}],
            "next_directions": ["more seeds"]}


def test_finish_passes_a_cited_consistent_result(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/score.json"])
    (tmp_path / "results.json").write_text(json.dumps(_results()))
    (tmp_path / "report.md").write_text("# Result\n\nExact match reached 0.862 [E1:exact_match].\n")
    assert ph.check_results(tmp_path) == []
    assert ph.main(["finish"]) == 0


def test_finish_lists_every_problem(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/score.json"])
    (tmp_path / "results.json").write_text(json.dumps(_results(value=0.9, cite="[E9:made_up]")))
    (tmp_path / "report.md").write_text("Accuracy went up 12.5% overall.\n\nSee [S7].\n")
    problems = "\n".join(ph.check_results(tmp_path))
    for needle in ("[S7]", "[E9:made_up]", "0.9", "paragraph 1"):
        assert needle in problems
    assert ph.main(["finish"]) == 1
```

Run: `python3 -m pytest harness -q`. Expected: the new tests FAIL.

- [ ] **Step 2: Add the commands to `harness/ph`.**

```python
import hashlib
import re

CITE_S = re.compile(r"\[(S\d+)\]")
CITE_E = re.compile(r"\[(E\d+:[A-Za-z0-9_.-]+)\]")
NUMBER = re.compile(r"\d+\.\d+|\d+(?:\.\d+)?\s?%")


def _sha(p: pathlib.Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.stat().st_size < 1_000_000 else None


def _manifest(root: pathlib.Path, base: pathlib.Path, skip_out: bool) -> list[dict]:
    if not root.exists():
        return []
    files = sorted(p for p in root.rglob("*") if p.is_file())
    return [{"path": str(p.relative_to(base)), "sha256": _sha(p), "bytes": p.stat().st_size}
            for p in files if not (skip_out and p.relative_to(base).parts[0] == "out")
            and not p.name.startswith(("run-J", "gpu-J"))]


def _jobs() -> list[dict]:
    p = _work() / "jobs.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _append_job(rec: dict) -> None:
    with open(_work() / "jobs.jsonl", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(rec) + "\n")


def _next_job_id() -> str:
    return f"J{len(_jobs()) + 1}"


def run_cpu(exp_id: str, cmd: list[str]) -> int:
    exp_dir = _work() / "exp" / exp_id
    (exp_dir / "out").mkdir(parents=True, exist_ok=True)
    job_id = _next_job_id()
    inputs = _manifest(exp_dir, exp_dir, skip_out=True)
    started = _now()
    emit("experiment", f"{job_id} started: {' '.join(cmd)[:200]}", experiment_id=exp_id, status="running")
    with open(exp_dir / f"run-{job_id}.log", "w") as log:
        code = subprocess.call(cmd, cwd=exp_dir, stdout=log, stderr=subprocess.STDOUT)
    _append_job({"job_id": job_id, "experiment_id": exp_id, "kind": "cpu", "command": shlex.join(cmd),
                 "inputs": inputs, "started_at": started, "ended_at": _now(), "exit_code": code,
                 "gpu_seconds": 0, "log_path": f"exp/{exp_id}/run-{job_id}.log",
                 "outputs": _manifest(exp_dir / "out", exp_dir, skip_out=False)})
    emit("step", f"{job_id} exited {code}", experiment_id=exp_id)
    return code


def metric(exp_id: str, name: str, value: float, from_path: str, baseline: float | None) -> int:
    exp_dir = _work() / "exp" / exp_id
    art = (exp_dir / from_path).resolve()
    if not art.is_file() or exp_dir.resolve() not in art.parents:
        print(f"ph metric: {from_path} is not a file under exp/{exp_id}/", file=sys.stderr)
        return 1
    rel, sha = str(art.relative_to(exp_dir.resolve())), _sha(art)
    producers = [j for j in _jobs() if j["experiment_id"] == exp_id and j["exit_code"] == 0
                 and any(o["path"] == rel and o["sha256"] == sha for o in j["outputs"])]
    if not producers:
        print(f"ph metric: no successful ph job of {exp_id} produced {rel}; run the command through ph run or ph gpu",
              file=sys.stderr)
        return 1
    emit("metric", f"{name} {value}" + ("" if baseline is None else f" vs {baseline}"),
         id=f"{exp_id}:{name}", experiment_id=exp_id, name=name, value=value, baseline=baseline,
         job_id=producers[-1]["job_id"], artifact={"path": rel, "sha256": sha})
    return 0


def _metrics(work: pathlib.Path) -> dict[str, dict]:
    p = work / "events.jsonl"
    events = [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []
    return {e["id"]: e for e in events if e.get("type") == "metric"}


def check_results(work: pathlib.Path) -> list[str]:
    problems: list[str] = []
    try:
        results = json.loads((work / "results.json").read_text())
        exps, hyps = results["experiments"], results["hypotheses"]
        assert isinstance(results["next_directions"], list)
    except Exception as e:  # noqa: BLE001 - any shape problem is reported to the agent
        return [f"results.json is missing or malformed: {e}"]
    report = (work / "report.md").read_text() if (work / "report.md").exists() else ""
    if not report.strip():
        problems.append("report.md is missing or empty")
    sources = {s["id"] for s in json.loads((work / "sources.json").read_text())}
    recorded = _metrics(work)
    text = report + "\n" + json.dumps(hyps)
    problems += [f"[{s}] is not a source in sources.json" for s in sorted(set(CITE_S.findall(text)) - sources)]
    problems += [f"[{m}] is not a recorded metric (use ph metric)" for m in sorted(set(CITE_E.findall(text)) - recorded.keys())]
    for x in exps:
        for m in x.get("metrics", []):
            rec = recorded.get(m.get("id") or f"{x['id']}:{m.get('name')}")
            if rec is None or abs(float(rec["value"]) - float(m["value"])) > 1e-9:
                problems.append(f"metric {m.get('id')} = {m.get('value')} in results.json does not match a recorded metric")
    planned = {h["id"] for h in json.loads((work / "plan.json").read_text())["hypotheses"]}
    verdicts = {h["id"]: h for h in hyps}
    for hid in sorted(planned):
        h = verdicts.get(hid)
        if h is None:
            problems.append(f"hypothesis {hid} has no verdict")
        elif h["verdict"] != "inconclusive" and not CITE_E.search(h.get("evidence", "")):
            problems.append(f"hypothesis {hid} is {h['verdict']} but its evidence cites no [E#:metric]")
    for i, para in enumerate(p for p in report.split("\n\n") if p.strip()):
        if NUMBER.search(para) and not (CITE_S.search(para) or CITE_E.search(para)):
            problems.append(f"report.md paragraph {i + 1} states a number without a citation")
    return problems


def finish() -> int:
    problems = check_results(_work())
    if problems:
        print("ph finish: fix these, then run ph finish again:\n- " + "\n- ".join(problems), file=sys.stderr)
        return 1
    emit("finished", "results and report passed the provenance and citation checks")
    return 0


def sources(which: str | None) -> int:
    for s in json.loads((_work() / "sources.json").read_text()):
        if which in (None, s["id"]):
            print(json.dumps(s, indent=1 if which else None))
    return 0
```

In `gpu()`, take `job_id = _next_job_id()` at the start, write the log to `gpu-{job_id}.log`, record `inputs` before the job and `outputs` after the fetch with `_manifest`, and `_append_job` a record with `kind="gpu"` and the measured `gpu_seconds`.

Extend `main()`:

```python
    if cmd == "run":
        sep = rest.index("--")
        return run_cpu(rest[0], rest[sep + 1:])
    if cmd == "metric":
        exp_id, name, value, opts = rest[0], rest[1], float(rest[2]), rest[3:]
        o = {opts[i].lstrip("-"): opts[i + 1] for i in range(0, len(opts) - 1, 2)}
        return metric(exp_id, name, value, o["from"], float(o["baseline"]) if "baseline" in o else None)
    if cmd == "note":
        emit("step", " ".join(rest))
        return 0
    if cmd == "finish":
        return finish()
    if cmd == "sources":
        return sources(rest[0] if rest else None)
```

- [ ] **Step 3: Run the tests.** Run: `python3 -m pytest harness -q`. Expected: all pass.

- [ ] **Step 4: Commit.**

---

### Task 8: Launcher, poller and the run workflow

**Files:**
- Create: `api/app/clients/boat.py`, `api/app/runlog.py`, `api/tests/test_runlog.py`
- Modify: `api/app/workflows.py` (run workflow), `api/app/routes.py` (`list_events`, `get_desktop`)

**Interfaces:**
- Consumes: Boat paths from `spike-results.md`; `pricing.gpu_budget_seconds` (Task 4); harness files (Task 7).
- Produces: `boat.create(snapshot: str | None) -> str`, `boat.exec(sid: str, command: str, env: dict | None = None, timeout: int = 30) -> str`, `boat.start_detached(sid: str, command: str, env: dict, user: str) -> str`, `boat.stop(sid: str)`, `boat.desktop_url(sid: str) -> str`; `runlog.split_complete_lines(chunk: bytes) -> tuple[list[bytes], int]`, `runlog.parse(lines: list[bytes]) -> list[dict]`, `runlog.fold(events: list[dict]) -> list[RunExperiment]`; `workflows.run_project(run_id: str)`.

- [ ] **Step 1: Write the failing tests.**

```python
# api/tests/test_runlog.py
from app.runlog import fold, parse, split_complete_lines


def test_split_complete_lines_keeps_partial_tail():
    lines, used = split_complete_lines(b'{"a":1}\n{"b":2}\n{"c":')
    assert lines == [b'{"a":1}', b'{"b":2}'] and used == 16


def test_split_complete_lines_empty_and_no_newline():
    assert split_complete_lines(b"") == ([], 0)
    assert split_complete_lines(b'{"half"') == ([], 0)


def test_parse_skips_garbage():
    assert parse([b'{"type":"step","message":"x"}', b"not json", b"[1,2]"]) == [{"type": "step", "message": "x"}]


def test_fold_tracks_status_metrics_and_gpu():
    events = [
        {"type": "experiment", "experiment_id": "E1", "status": "running"},
        {"type": "heartbeat", "experiment_id": "E1", "gpu_seconds": 30},
        {"type": "metric", "experiment_id": "E1", "name": "exact_match", "value": 0.86},
        {"type": "experiment", "experiment_id": "E1", "status": "done", "gpu_seconds": 95.5},
        {"type": "experiment", "experiment_id": "E2", "status": "running"},
    ]
    e1, e2 = fold(events)
    assert (e1.id, e1.status, e1.gpu_seconds, e1.metrics[0].value) == ("E1", "done", 95.5, 0.86)
    assert (e2.id, e2.status) == ("E2", "running")
```

- [ ] **Step 2: Write `api/app/runlog.py`.**

```python
import json

from app.schemas import Metric, RunExperiment


def split_complete_lines(chunk: bytes) -> tuple[list[bytes], int]:
    end = chunk.rfind(b"\n")
    if end < 0:
        return [], 0
    return [ln for ln in chunk[:end].split(b"\n") if ln.strip()], end + 1


def parse(lines: list[bytes]) -> list[dict]:
    out = []
    for ln in lines:
        try:
            obj = json.loads(ln)
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def fold(events: list[dict]) -> list[RunExperiment]:
    exps: dict[str, RunExperiment] = {}
    for e in events:
        eid = e.get("experiment_id")
        if not eid:
            continue
        x = exps.setdefault(eid, RunExperiment(id=eid, status="pending"))
        if e.get("type") == "experiment" and e.get("status") in ("running", "done", "failed"):
            x.status = e["status"]
        if e.get("type") in ("experiment", "heartbeat") and e.get("gpu_seconds") is not None:
            x.gpu_seconds = float(e["gpu_seconds"])
        if e.get("type") == "metric" and e.get("name") and e.get("value") is not None:
            x.metrics = [m for m in x.metrics if m.name != e["name"]] + [
                Metric(name=e["name"], value=float(e["value"]), baseline=e.get("baseline"))
            ]
    return list(exps.values())
```

- [ ] **Step 3: Write `api/app/clients/boat.py`** with httpx (`Authorization: Bearer`, timeout 40 s) using the paths recorded in the Boat spike. `exec` runs a non-detached command and returns its stdout; `start_detached` sends `"detached": true` and returns the pid; `create` forks `boat_base_snapshot` when set, otherwise creates with `{"ttlSeconds": 3600}`.

- [ ] **Step 4: Add the run workflow to `workflows.py`.** Steps, each safe to re-run:
  - `launch_step(run_id)`: create the VM (store `sandbox_id` on the run before anything else, so a re-run reuses it); if no snapshot, upload and run `bootstrap.sh`; upload `plan.json`, `BRIEF.md` (filled), `templates/` as base64; `start_detached(sid, "/opt/ph/run.sh", env={PH_RUN_ID, PH_GPU_HOST, PH_GPU_KEY="/home/ph/.ssh/gpu", PH_GPU_BUDGET_S, PH_MODEL, PH_MAX_TURNS, ANTHROPIC_API_KEY}, user="ph")`.
  - `poll_step(run_id) -> bool`: for up to 30 seconds, every 3 seconds, `exec(sid, f"tail -c +{offset + 1} /work/{name} | head -c 262144")` for `agent.jsonl` and `events.jsonl`; `split_complete_lines`, `parse`, insert `EventRow`s with `seq` continuing from the stored seq (the unique constraint makes a re-run harmless), advance offsets and seqs, set `last_event_at`, sum `gpu_seconds` from finished experiments plus the latest heartbeat; return True once a `done` event is stored.
  - `finish_step(run_id)`: read `/work/results.json` and `/work/report.md`; validate results into `Findings` (on failure: project `failed`, `failure.message` "invalid results.json", `report_md` kept raw); compute `pricing.charge(gpu_seconds, finished, reserve)`; `ledger.settle(...)`; `await creem.consume(charge, f"{run_id}:settle")`; set run `done`/`failed`, `ended_at`, `credits_charged`; set the project's findings and status.
  - `stop_step(run_id)`: `boat.stop(sid)`.
  - Workflow `run_project(run_id)`: `launch_step`; loop `poll_step` until it returns True or `DBOS.now()`-based elapsed time passes `run_cap_seconds` (read the clock inside a step, not in the workflow); then `finish_step`, `stop_step`, and `create_monitor_step` (Task 9).

- [ ] **Step 5: `list_events` and `get_desktop`.** `list_events(project_id, after: int = 0)` returns events of the project's run with `seq > after`, ordered, limit 500, mapping `EventRow.payload` into `Event` with `source`. `get_desktop` calls `boat.desktop_url(sid)` and returns `DesktopOut`.

- [ ] **Step 6: Run tests; then one real run from `curl`** against a planned project with the GPU box up. Expected: events stream into `/api/projects/{id}/events`, the run ends `done`, credits settle.

- [ ] **Step 7: Commit, `just openapi`, push.**

---

### Task 9: Approve, watch, follow-up, stall flag

**Files:**
- Modify: `api/app/routes.py` (`approve_project`, `check_watch`, `start_follow_up`), `api/app/workflows.py` (`create_monitor_step`), `api/app/clients/keenable.py` (monitors)
- Create: `api/tests/test_approve.py`

**Interfaces:**
- Consumes: `ledger.hold/totals`, `pricing.gpu_budget_seconds`, `run_project` (Task 8), `llm.triage` (Task 6).
- Produces: the remaining contract endpoints with real data.

- [ ] **Step 1: Write the failing tests** (DBOS start is monkeypatched so no workflow runs).

```python
# api/tests/test_approve.py
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import ledger, routes
from app.db import get_engine
from app.main import app
from app.models import ProjectRow, RunRow

PLAN = {"hypotheses": [{"id": "H1", "text": "t"}],
        "experiments": [{"id": "E1", "hypothesis_id": "H1", "title": "r8", "measures": "em", "est_gpu_minutes": 7}],
        "est_credits": 24, "reserve_credits": 29}


def _planned(client) -> str:
    with Session(get_engine()) as s:
        s.add(ProjectRow(id="p1", question="Does LoRA rank matter?", status="planned", plan=PLAN, sources=[]))
        s.commit()
    return "p1"


def test_short_balance_returns_402_with_pack(database, monkeypatch):
    monkeypatch.setattr(routes, "start_run", lambda run_id: None)
    with TestClient(app) as client:
        r = client.post(f"/api/projects/{_planned(client)}/approve")
        assert r.status_code == 402
        assert r.json() == {"required": 29, "available": 0, "shortfall": 29, "suggested_pack": "starter"}


def test_approve_twice_starts_one_run(database, monkeypatch):
    started = []
    monkeypatch.setattr(routes, "start_run", started.append)
    with TestClient(app) as client:
        pid = _planned(client)
        with Session(get_engine()) as s:
            ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        assert client.post(f"/api/projects/{pid}/approve").status_code == 200
        assert client.post(f"/api/projects/{pid}/approve").status_code == 200
        with Session(get_engine()) as s:
            assert s.query(RunRow).count() == 1 and ledger.totals(s) == (100, 29, 71)
        assert len(started) == 1
```

- [ ] **Step 2: Implement `approve_project`.** If the project is `running` or `done`, return it unchanged (second approve). If not `planned`, 409. `required = plan.reserve_credits`; if `available < required`, return 402 with `Shortfall` (`suggested_pack` = the smallest pack with `credits >= shortfall`, else the largest). Otherwise insert `RunRow(id=f"run-{project_id}", gpu_budget_seconds=pricing.gpu_budget_seconds(required), credits_reserved=required, status="starting")`, `ledger.hold(...)`, set the project `running`, and call `start_run(run_id)`, a module-level function that does `DBOS.start_workflow_async(run_project, run_id)` under `SetWorkflowID(run_id)`.

- [ ] **Step 3: Monitors.** `create_monitor_step(project_id)`: `Keenable().monitors.create(name=project_id, search={"query": question}, webhook={"url": f"{public_base_url}/api/webhooks/keenable/{project_id}", "events": ["monitor.result.found"]})` when `public_base_url` is HTTPS, otherwise without the webhook; store `monitor_id` and the returned webhook secret. `check_watch` runs `monitors.trigger(monitor_id)`, waits up to 20 seconds polling `monitors.results(monitor_id, limit=10)`, upserts `WatchHitRow`s, fills `relevance_note` with `llm.triage` for hits that lack one, and sets `watch_checked_at`.

- [ ] **Step 4: `start_follow_up(hit_id)`.** Create a project with `question = f"{parent.question} Follow-up given: {hit.title}"`, `parent_id`, `origin_hit_id`; set the hit's `follow_up_project_id`; start `prepare_project`; return the new project.

- [ ] **Step 5: Stall flag.** In `get_project`, `run.stalled = status == "running" and now - (last_event_at or started_at) > stall_seconds`.

- [ ] **Step 6: Run all tests, commit, `just openapi`, push.**

---

### Task 10: End to end, golden runs, demo prep

- [ ] **Step 1: Run the whole path through the web app** with real services on the Verda host: ask the demo question, approve on a short account (402, checkout, test card, return page, approve), watch the run, read findings, check the watch. Fix only what blocks the path.
- [ ] **Step 2: Start golden runs** as soon as Step 1 passes once. Keep the best; never edit one by hand. Read Claude Code's reported cost from the `result` line and set `PRICING__BASE_CREDITS` from it.
- [ ] **Step 3: Trigger the golden project's watch** so a hit with a relevance note is stored before the pitch.
- [ ] **Step 4: README:** what it is, how to run it (`just api`, `.env` keys), Credits (every API, library and component source, Halo's licence terms), the Docker-is-root note for the GPU box, and the Verda write-up section.
- [ ] **Step 5: Secret scan** (`git log -p | grep -iE 'keen_|creem_|boat_|sk-ant|BEGIN .*PRIVATE'` must print nothing) in both repos, then make both public.

---

## Other lanes (owners plan these in their own sessions, from the spec)

**Web (Abhinav, `postharmonic-web`).** Starts from Task 1 step 8 and the fixtures from Task 2 (`SERVE_FIXTURES=true just api`). Screens: projects list and ask box; project page with map, plan and price, approve (and the 402 pack offer), run (agent log from `source="agent"` events, experiment cards from `run.experiments`, GPU and credits counters), findings (verdicts, bar chart of metric against baseline, report rendered without raw HTML), watch (hits, start follow-up); credits page and `/credits/return?project=` which polls `/api/credits` until the grant lands, then approves. Every screen has loading, empty and error states. Done when every fixture state renders and the contract client is regenerated from the latest `openapi.json`.

**Infra (Ashutosh, `postharmonic/infra`).** In spike order: confirm the Verda code pays for instances; H100 from `ubuntu-24.04-cuda-13.0-open-docker` with a 200 GB OS volume, the Halo pull, `uvx whitehalo doctor`, `/data/{hf,tmp,exp}`, `run-job` at `/opt/ph/run-job` with the forced-command key (Task 7 step 7), the demo model and dataset pre-cached; SSH from a Boat VM; CPU host with compose (Postgres, API image, Caddy with basic auth except `/api/webhooks/*`, HTTPS via an IP-based hostname); the Boat base snapshot (Claude Code, `ph`, `run.sh`, user `ph`, GPU key); CREEM store, products (ids into `PRICING__PACKS`), webhook URL; the Verda write-up and Discord post. Done when `ph gpu` from a Boat VM runs the Halo smoke job and the API answers on HTTPS.
