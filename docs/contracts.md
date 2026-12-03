# postharmonic contracts

These are the interfaces the three lanes build against: web ↔ API, API ↔ infra, the model calls, and the research loop's tools, provenance and citations. Once Task 2 of the plan lands, `api/app/schemas.py` and the generated `openapi.json` are the source of truth for the web contract, and this file names them instead of repeating them. A change to any contract here is announced to the other lanes before it is pushed.

Design: `docs/superpowers/specs/2026-12-03-postharmonic-design.md`. Plan: `docs/superpowers/plans/2026-12-03-postharmonic-api-harness.md`.

## 1. Web ↔ API

| Rule | Value |
|---|---|
| Source of truth | `api/app/schemas.py` → `openapi.json` (committed at the repo root; `just openapi` regenerates it) |
| Client | `@hey-api/openapi-ts`; function names are the handler names (`get_project`, `approve_project`, ...) |
| Fixtures | `SERVE_FIXTURES=true just api` serves one project per state: `fx-mapping`, `fx-planning`, `fx-planned`, `fx-running`, `fx-done`, `fx-failed` |
| Polling | every 2 s while a project is `mapping`, `planning` or `running`; events with `?after=<last seq>` |
| Errors | `{"detail": "<message>"}` for every non-2xx, except 402 (`Shortfall`) and 422 (FastAPI's validation list) |
| IDs | projects 12 hex chars; runs `run-<project id>`; sources `S1`–`S8`; hypotheses `H1`…; experiments `E1`…; jobs `J1`…; metric ids `<experiment>:<name>`, e.g. `E1:exact_match` |
| Times | ISO 8601 with timezone, UTC |
| Credits | integers; prices in cents; packs come from `GET /api/credits`, never hard-coded |

Endpoints and response shapes are in the spec's "API contract" section, with the additions from section 4 below: `Metric` gains `id` and `job_id`, and `Findings` gains `provenance`.

Citations in `report_md`, in `HypothesisVerdict.evidence` and in hypothesis text are plain tokens the web app turns into chips:

- `[S3]` opens source S3's card: title, link, published date, the extracted claim and the verbatim quote.
- `[E1:exact_match]` opens the provenance drawer for that metric: value and baseline, the job's command, its input files with hashes, its exit code and GPU seconds, and the log tail.

`report_md` is rendered as Markdown with raw HTML disabled.

### Marketplace: models sold through CREEM (`api/app/market.py`)

| Who | Endpoint | Result |
|---|---|---|
| Owner (basic auth) | `POST /api/projects/{id}/listings {experiment_id, title, summary, price_cents ≥ 100}` | 201 `Listing`. Needs a finished run and its saved model (`ARTIFACTS_DIR/<run>/<exp>/artifact.json`, written by `collect_step`); creates one one-time CREEM product. 409 before the run is done, 404 without a saved model |
| Owner | `GET /api/projects/{id}/listings` | `Listing[]` |
| Buyer (public) | `GET /api/market/listings`, `GET /api/market/listings/{id}` | `Listing`: title, summary, price, size, sha256, the experiment's measured metrics, the question it came from |
| Buyer | `POST /api/market/listings/{id}/checkout` | `{checkout_url, license}`. The license token is `pending`; CREEM returns the buyer to `/market/{id}?license=<token>` |
| Buyer | `GET /api/market/licenses/{token}` | `{license, listing_id, status: pending \| paid, download_url}`; poll it on the return page until the webhook lands |
| Buyer | `GET /api/market/listings/{id}/download?license=<token>` | the model's `artifact.tar`; 403 unless that license is paid and for that listing |

CREEM's `checkout.completed` webhook (`/api/webhooks/creem`, signature checked) marks the license paid when the product is a listing's, keyed on the checkout id so a resend changes nothing; any other product is a credit pack, as before. Test mode by default (`CREEM_API_BASE=https://test-api.creem.io/v1`, key `creem_test_…`); `infra/creem_products.py` creates the two credit-pack products once and prints `PRICING__PACKS`.

### Compute: `GET /api/compute` (`api/app/compute.py`)

What credits buy and what the GPU pool is doing now, for the compute page and its paywall. `offers[]` lists the research sandbox (per run), a GPU share (a quarter GPU, per share-minute) and a whole GPU-minute, each with its price in credits. `credit_cents` is the euro price of a credit at the best pack. `unlocked` is false while `available_credits` is under `min_run_credits` (one sandbox and one GPU minute): the page then shows the credit packs instead of a start button, and approve answers 402 as before. `pool` is `{gpu, shares_total, shares_busy, reachable, jobs[] {name, state, shares, run_id, experiment_id, elapsed}}`, read from `run-job queue` at most every 5 s; with the GPU box unreachable, `reachable` is false and the rest still answers. `sandboxes_live` counts live VMs.

### Graph view: `GET /api/projects/{id}/graph`

Returns `Graph` (`api/app/graph.py`). Poll it like the project while the run is live; it is built from recorded data only (plan, run events, `jobs.jsonl` provenance, saved artifacts), never from an LLM, so every number in a summary was measured.

| Field | Content |
|---|---|
| `nodes[]` | `{id, kind, label, status, summary, stats}`. Kinds and ids: `project` (`project`), `source` (`S1`…), `sandbox` (`sandbox:T1`, one per research sandbox), `hypothesis` (`H1`…, status = verdict), `experiment` (`E1`…), `job` (`job:J1`…, one per GPU training run), `artifact` (`artifact:E1`, a saved model) |
| `edges[]` | `{source, target, kind}`: project `cites` source, project `asks` hypothesis, hypothesis `tested_by` experiment, project `runs` sandbox, sandbox `runs` experiment, experiment `ran` job, job `produced` artifact. Every edge's ends are in `nodes` |
| `trainings[]` | `TrainingSummary` per GPU job: status, exit code, command, start and end, GPU seconds, metrics with baseline and `delta_pct`, output files and bytes, and `summary`, e.g. "J2 on E1: done after 3m29s GPU; exact_match 0.862 vs baseline 0.412 (+109.2%)" |
| `sandboxes[]` | `SandboxSummary` per sandbox: status, duration, GPU used of budget, jobs total, ok and failed, experiments done, web calls, credits, verdict counts, each experiment's best metric, models saved, and `summary`, e.g. "T1 done after 11m00s: 2 GPU jobs (2 ok, 0 failed), 7.5 of 10 GPU-min; 1 refuted, 1 supported; best E1 exact_match 0.862 vs baseline 0.412 (+109.2%)" |

During a run, jobs come from the live events (start, end, GPU seconds, metrics); once it ends, `jobs.jsonl` fills in exit codes and outputs. A single-sandbox run is `T1`; a run with parallel tracks has one `sandbox` node and one `SandboxSummary` per track, and each experiment hangs off its track's sandbox.

### Parallel tracks: one sandbox per hypothesis

When the approved plan has 2 or more hypotheses with experiments, the run starts one Boat VM per hypothesis at the same time (up to `MAX_TRACKS`, default 3; more hypotheses are dealt round-robin). Each track:

- has its own agent, `plan.json` holding only its hypotheses and experiments (ids unchanged), and a BRIEF that says which track it is;
- gets the GPU budget in proportion to its experiments' `est_gpu_minutes`, and its own `ph web` token and call limit;
- sends GPU jobs for `GPU_SHARES / tracks` quarter-GPU shares (`run … TIMEOUT:SHARES`), so tracks' jobs share the GPU side by side.

The parent run holds the credits once, and settles once over all tracks' GPU time. The project's findings are the tracks' findings merged: every verdict, experiment and job, with the report in one section per track. A failed track does not fail the run if another finished. `run.tracks[]` is `{id, hypothesis_ids, status, started_at, ended_at, gpu_seconds, gpu_budget_seconds, web_calls, experiments, failure}`, and every event carries `track` (`T1`…, or null for a single-sandbox run).

## 2. API ↔ infra

### Environment

One `.env` per environment, read by the API. Infra owns the values; nobody commits them.

| Variable | Used by | Notes |
|---|---|---|
| `DATABASE_URL` | API, DBOS | Postgres 16; DBOS uses the `dbos` schema in the same database |
| `PUBLIC_BASE_URL` | API | `https://<host>`; checkout return URLs and webhook URLs are built from it |
| `VERDA_INFERENCE_KEY` | API | Both models enabled in the same Verda project |
| `KEENABLE_API_KEY` | API only | Never sent to a VM |
| `JOB_TOKEN_SECRET` | API (signs job tokens), GPU box (`/opt/ph/job.secret`, mode 400, owner `ph`) | Never sent to a VM; the VM receives only signed tokens |
| `CREEM_API_KEY`, `CREEM_WEBHOOK_SECRET`, `CREEM_CUSTOMER_ID` | API | Test mode |
| `CREEM_CREDITS_API` | API | `true` only if the CREEM spike passed |
| `PRICING__PACKS` | API | JSON list with each pack's `creem_product_id` |
| `BOAT_API_KEY`, `BOAT_BASE_SNAPSHOT` | API | Empty snapshot means `bootstrap.sh` runs at launch |
| `ANTHROPIC_API_KEY`, `AGENT_MODEL` | API → VM | An event key with a spend limit. The kit's `.env` calls it `ANTHROPIC_KEY`; rename it |
| `GPU_HOST`, `GPU_SSH_PRIVATE_KEY` | API → VM | `ph@<ip>`; the key as raw OpenSSH PEM in double quotes (the API base64-encodes it for the VM itself; a base64 value would be encoded twice and ssh refuses it), reaching only the forced command |
| `ARTIFACTS_DIR` | API | Default `/srv/artifacts`, mounted from the host: after each run `collect_step` copies every finished experiment's `out/` there as `<run_id>/<exp_id>/artifact.tar` + `artifact.json` |
| `SERVE_FIXTURES`, `DBOS_ENABLED` | API | Development switches |

`VERDA_CLIENT_ID` and `VERDA_CLIENT_SECRET` are used only by infra's setup scripts, never by the API.

### CPU host

| Item | Contract |
|---|---|
| Public URL | `https://<ip-with-dashes>.sslip.io`, for example `https://203-0-113-7.sslip.io`. There is no domain: sslip.io resolves the name to the IP inside it, and Caddy gets a Let's Encrypt certificate for it. If the host's IP changes, `PUBLIC_BASE_URL` and the CREEM and Keenable webhook URLs change with it. |
| Provisioning | The infra lane's choice (Pulumi with Docker, or a script). The unit it deploys is `infra/compose.yaml`. |
| Services | `db` (postgres:16), `api` (uvicorn, one worker, port 8000 inside the network), `caddy` (80, 443) |
| Routes | `/api/webhooks/*` → api with no auth; `/api/runs/*` → api with no basic auth (`ph web` and, with the pivot, the rest of the run gateway; the run's bearer token is the credential, contracts 4.5; responses are flushed at once for the LLM gateway's SSE); `/api/market/*` and the web paths `/market`, `/market/*`, `/listings/*`, `/assets/*`, `/favicon.ico` → public (downloads need a license key); `/api/*` → api behind basic auth; everything else → the web build in `/srv/web` behind basic auth, falling back to `index.html` |
| Health | `GET /api/health` → `{"status": "ok"}` |
| Deploy the API | `docker compose up -d --build api` |
| Deploy the web | `pnpm build` locally, then `rsync -a --delete dist/ <host>:/srv/web/` |

### GPU box

Reached only as `ph@<GPU_HOST>`, whose `authorized_keys` line is `command="/opt/ph/run-job",no-port-forwarding,no-pty,no-agent-forwarding <key>`.

| Command (`SSH_ORIGINAL_COMMAND`) | stdin | stdout | Exit |
|---|---|---|---|
| `run <run_id> <exp_id> <timeout_s>[:<shares>] -- <cmd...>` (shares 1-99: a parallel track's slice; none: the whole node) | tar of the experiment directory, without `out/` | the job's stdout and stderr, streamed | the job's code; 124 on timeout; 2 on bad usage |
| `fetch <run_id> <exp_id>` | nothing | tar of `/data/exp/<run_id>/<exp_id>/out/` | 0 |
| `job <token> -- <cmd...>` (pivot, multi-track) | tar of the experiment directory | the job's output, streamed (after any wait in the Slurm queue) | the job's code; 124 on timeout; 3 if the token is refused |
| `put <run_id> <name>` (pivot) | tar of a dataset, at most 200 MB | nothing | 0; 4 if it exists, escapes or is too big |
| `get <run_id> <name>` (pivot) | nothing | tar of `/data/shared/<run_id>/<name>/` | 0; 5 if there is no such dataset |
| `queue` (pivot) | nothing | one JSON line per ph job in Slurm: `{slurm_id, name: ph-<run>-<exp>[-<job>], state: pending \| running, gres, nodes, elapsed, where}` | 0 |

- **Slurm places and queues every job** (`infra/gpu/slurm-setup.sh`; a Verda cluster's Slurm image at scale). A share is a quarter GPU, a Slurm `shard`: 1–3 shares pack onto one GPU, 4 is a whole GPU, up to 4 × GPUs per node on one node; more than a node takes whole nodes (`--exclusive`, a multiple of the node's shares), one container per node with `PH_NNODES`, `PH_NODE_RANK` and `PH_MASTER_ADDR` for `torchrun`. `run-job` never asks Slurm for `gres/gpu`: Slurm 23.11 does not keep it exclusive with `shard`. The API does not place jobs: it checks the run's quota and budget, then mints the token.
- `job` runs in the Slurm allocation on its devices (`--gpus "device=$CUDA_VISIBLE_DEVICES"`) with `PH_MEM_FRACTION` (shares/4, at most 1), `PH_SHARES`, `PH_JOB_ID`, `PH_RUN_ID` and `PH_SHARED` set. Mounts: its experiment directory (read-write), `/data/hf`, `/data/tmp`, `/data/cache` (read-only) and `/data/shared/<run_id>` (read-only). The job applies `torch.cuda.set_per_process_memory_fraction(float(os.environ["PH_MEM_FRACTION"]))` itself.
- Job token: `<payload>.<sig>`. The payload is base64url (no padding) of JSON `{"job", "run", "exp", "shares": int ≥ 1, "timeout": ≤3600, "exp_at": unix}`. The sig is base64url HMAC-SHA256 of the payload string under `JOB_TOKEN_SECRET`, the same value as `/opt/ph/job.secret` on the box. The reference minting code is `mint()` in `infra/gpu/test_run_job.py`.
- `put` extracts with Python's `data` filter into a temporary directory and renames it into place, so a dataset is either complete or absent; datasets are immutable.
- Listings: `infra/gpu/collect.py` (or its `collect()`) on the CPU host copies a model (`fetch`) or a dataset (`get`) to `/srv/artifacts/<listing_id>/artifact.tar` with `artifact.json {kind, run, name, size, sha256}`. It refuses past 500 MB and never leaves a partial file.
- IDs match `[A-Za-z0-9_-]{1,64}`.
- `run` unpacks into `/data/exp/<run_id>/<exp_id>/`, queues in Slurm for every GPU of one node (it waits for share jobs and they wait for it), and runs `<cmd>` with that directory as the working directory inside `halo:hopper-1.3.0`, with `/data` mounted and `HF_HOME=/data/hf`.
- The box holds the image, a warm `/data/hf` cache with `Qwen/Qwen3-0.6B` and `fancyzhx/ag_news`, the tokenized TinyStories slice in `/data/cache/tinystories/` (only with `PH_PREP_TINYSTORIES=1`), and one secret: `/opt/ph/job.secret`, readable only by `ph`, which can verify job tokens but grants nothing else.
- Ready means `docker run --rm --gpus all halo:hopper-1.3.0 nvidia-smi` succeeds and the Halo smoke job from the runbook has passed.

### Boat base VM

| Item | Contract |
|---|---|
| User | `ph`, non-root, home `/home/ph`; Claude Code refuses to skip permission prompts as root |
| Paths | `/work` owned by `ph`; `/opt/ph/ph` and `/opt/ph/run.sh`; `/usr/local/bin/ph` → `/opt/ph/ph` |
| Keys | `/home/ph/.ssh/gpu` (mode 600), and `known_hosts` holding the GPU box's host key |
| Tools on PATH for `ph` | `claude`, `pi`, `python3`, `ssh`, `tar`, `godot`, `ffmpeg`, `uv`, `node` |
| Research toolchain | `infra/sandbox/research-tools.sh`: `/opt/ph/venv` (first on PATH) with MuJoCo, Gymnasium[mujoco], dm_control, CPU torch, numpy, scipy, pandas, scikit-learn, matplotlib, h5py, imageio[ffmpeg], jupyterlab; Godot 4.7.2 headless at `/opt/godot/godot`; pi 1.7.0 |
| Rendering | No GPU: `MUJOCO_GL=osmesa`, `PYOPENGL_PLATFORM=osmesa` in `/etc/environment` and `/etc/profile.d/ph-research.sh`; Godot runs `--headless`; `xvfb-run` for anything that needs a display |
| Ready means | `infra/sandbox/smoke.py` passes as `ph` (MuJoCo render, Hopper rollout video, dm_control, torch, Godot script, harnesses) |
| Saved as | the Boat snapshot named in `BOAT_BASE_SNAPSHOT`: `bootstrap.sh`, then `research-tools.sh` |

The API sets these variables when it starts `run.sh`: `PH_RUN_ID`, `PH_WORK=/work`, `PH_GPU_HOST`, `PH_GPU_KEY=/home/ph/.ssh/gpu`, `PH_GPU_BUDGET_S`, `PH_MODEL`, `PH_MAX_TURNS`, `ANTHROPIC_API_KEY`. It uploads `/work/plan.json`, `/work/sources.json`, `/work/BRIEF.md` and `/work/templates/` before the start.

### CREEM store

- Two one-time products: `starter` at 1000 cents for 100 credits, and `lab` at 4500 cents for 500 credits. Their product ids go into `PRICING__PACKS`.
- Webhook URL `https://<host>/api/webhooks/creem`, with its secret in `CREEM_WEBHOOK_SECRET`. The payment event grants credits; the CREEM spike records its exact type and fields in `docs/research/2026-12-03-spike-results.md`.
- One demo customer, whose id goes into `CREEM_CUSTOMER_ID`.

### Keenable

Each project's monitor posts to `https://<host>/api/webhooks/keenable/{project_id}`, signed with a secret that Keenable returns once, when the monitor is created. The API stores that secret on the project.

## 3. Model calls

Every model output is validated against a Pydantic model before it is stored. A Verda 429 is retried once after its `Retry-After`.

| Role | Runs in | Model | Settings | Timeout | On failure |
|---|---|---|---|---|---|
| Query writer | API | Verda `deepseek-4-1-flash-1017` | `max_tokens` 500, output `list[str]` | 20 s | Use the question itself as the only query |
| Source extraction | Keenable fetch | none: `content.schema` with `claim`, `method`, `key_numbers`, `quote` | live read allowed | 20 s per URL | Drop that source; fewer than 3 sources fails the project at stage `map` |
| Planner | API | Verda `kimi-k3-1-pro` | `reasoning_effort` low, `max_tokens` 4000, output `PlanDraft` | 60 s | Regenerate once, then fail the project at stage `plan` |
| Hit triage | API | Verda `deepseek-4-1-flash-1017` | one sentence | 20 s | Leave the note empty |
| Executor | Boat VM | Claude Code with `AGENT_MODEL` | `--max-turns` 60; web tools disallowed | 25-minute run cap | The run fails; any valid partial results are shown |

## 4. Research loop

### 4.1 Planning, in the API

A fixed pipeline, not a tool-calling agent, so its latency is predictable:

1. `write_queries(question) -> list[str]` (3 queries).
2. `keenable_search(query, max_results=8, mode="pro") -> list[SearchHit]` for each query; URLs deduplicated in rank order, top 8 kept.
3. `keenable_fetch(url, schema) -> Extract | Error` for each URL, concurrently.
4. Sources numbered `S1`–`S8` in rank order and written to `sources.json`.
5. `make_plan(question, sources) -> PlanDraft`.

`PlanDraft` validation rejects a plan when an experiment references an unknown hypothesis, when hypothesis text cites an `[S#]` that is not in the map, or when the estimated GPU minutes total more than 10.

### 4.2 Execution, in the VM: the agent's tools

The agent has Claude Code's file and shell tools (Read, Write, Edit, Bash, Glob, Grep), confined to `/work` by the brief. Web tools are disallowed (`--disallowedTools WebFetch,WebSearch`): the agent works from the map, so every literature claim traces to a source the user saw. Everything that produces evidence goes through `ph`:

| Command | Does | Records |
|---|---|---|
| `ph sources [S3]` | Prints the map, or one source with its quote | nothing |
| `ph run <exp> -- <cmd...>` | Runs a CPU command in `/work/exp/<exp>/`, output to `run-J<n>.log` | a job record, and experiment events |
| `ph gpu <exp> -- <cmd...>` | Runs a GPU job through `run-job` under the remaining budget, then fetches `out/` | a job record, experiment events, heartbeats, GPU seconds |
| `ph metric <exp> <name> <value> --from <path> [--baseline <v>]` | Records a measured number. `<path>` must be a file under `/work/exp/<exp>/` written by a job; its hash is recorded | a metric event with the metric's id, job id and artifact hash |
| `ph note <text>` | A progress line for the live log | a step event |
| `ph event <type> <message> [--key value]...` | Low-level event, used by `run.sh` | an event |
| `ph finish` | Checks `results.json` and `report.md` against section 4.4. On failure it prints every problem and exits 1, so the agent fixes them and runs it again. On success it records `finished` | a `finished` event |

`run.sh` always ends with a `done` event carrying Claude Code's exit code. The API finishes the run on `done`; findings count as valid only if a `finished` event came before it, and the API re-runs the checks in 4.4 itself.

### 4.3 Provenance

Two append-only files in `/work`, written only by `ph`:

`jobs.jsonl`, one line per `ph run` or `ph gpu`:

```json
{"job_id": "J2", "experiment_id": "E1", "kind": "gpu",
 "command": "halo launch sft config.yaml",
 "inputs": [{"path": "config.yaml", "sha256": "9f2c…", "bytes": 1204},
            {"path": "data/train.jsonl", "sha256": null, "bytes": 1893340}],
 "started_at": "2026-12-03T15:02:11Z", "ended_at": "2026-12-03T15:05:40Z",
 "exit_code": 0, "gpu_seconds": 209.4,
 "log_path": "exp/E1/gpu-J2.log",
 "outputs": [{"path": "out/score.json", "sha256": "41aa…", "bytes": 512}]}
```

Inputs are every file in the experiment directory except `out/`, hashed when under 1 MB and recorded by size above that. Outputs are the files under `out/` after the job.

Metric events in `events.jsonl`:

```json
{"ts": "…", "type": "metric", "id": "E1:exact_match", "experiment_id": "E1",
 "name": "exact_match", "value": 0.862, "baseline": 0.412, "job_id": "J2",
 "artifact": {"path": "out/score.json", "sha256": "41aa…"}, "message": "exact match 0.862 vs 0.412"}
```

`job_id` is the job whose outputs contain the artifact, so every number traces to the command, the inputs and the log that produced it.

At settle the API stores `Findings.provenance = {"jobs": [...], "metrics": [...]}`, with each job's last 40 log lines, and each `Metric` in the findings carries `id` and `job_id`.

### 4.4 Citations and the checks `ph finish` runs

Two citation forms, in `report.md` and in `results.json` evidence:

- `[S3]`: a literature source from the map.
- `[E1:exact_match]`: one of postharmonic's own measurements.

`ph finish` fails, listing every problem, unless all of these hold:

1. `results.json` parses and has `experiments`, `hypotheses` and `next_directions` in the shape below.
2. Every `[S#]` in `report.md` and `results.json` is in `sources.json`.
3. Every `[E#:name]` is a recorded metric.
4. Every hypothesis in the plan has a verdict whose evidence cites at least one `[E#:name]`, or the verdict is `inconclusive` with a reason.
5. Every metric value in `results.json` equals the recorded metric with the same id: no number appears that no job produced.
6. Every paragraph of `report.md` that contains a decimal number or a percentage contains at least one citation.

`results.json`:

```json
{"experiments": [{"id": "E1", "status": "done", "gpu_seconds": 209.4,
                  "metrics": [{"id": "E1:exact_match", "name": "exact_match", "value": 0.862, "baseline": 0.412}]}],
 "hypotheses": [{"id": "H1", "verdict": "supported",
                 "evidence": "Exact match rose from 0.412 to 0.862 [E1:exact_match], in line with [S2]."}],
 "next_directions": ["Test r=16 against r=64 with three seeds each."]}
```

### 4.5 Web access from the VM: `ph web`

The agent has no WebFetch or WebSearch. It reaches the web only through `ph web`, which goes through the API. The Keenable key never enters the VM, and every call is a job in `jobs.jsonl`.

| Command | Writes | Prints |
|---|---|---|
| `ph web search QUERY [--as-of DATE] [--n N]` | `/work/web/W<k>.json`: the response below | one line per result: title, URL, published and acquired dates |
| `ph web fetch URL [--as-of DATE]` | `/work/web/W<k>.md`: the page text | the path, character count, acquired date and status |

`DATE` is `YYYY-MM-DD` or RFC 3339. With `--as-of`, Keenable's Time Machine answers with the web as it was at that date: search returns pages acquired before it, and fetch returns the snapshot of the page at it. Without it, search and fetch are the live ones. `--n` is 1 to 10, default 8.

Each call is recorded as a job with `kind: "web"`, `command` the full `ph web ...` line, no inputs, the written file as its one output with its sha256, `gpu_seconds: 0` and `exit_code` 0, or 1 on an error. A dataset the agent builds from these files with `ph run` lists them as inputs, so its rows trace to dated snapshots. Web results are not sources: they are not cited as `[S#]`, and numbers still come only from `ph metric`.

Transport. `ph` reads `PH_API_URL` and `PH_RUN_TOKEN` from the environment, which the API sets at launch:

```
POST {PH_API_URL}/api/runs/{PH_RUN_ID}/web/search   {"query": "...", "as_of": "2025-06-01T00:00:00Z" | null, "max_results": 8}
  200 {"as_of": ... | null, "results": [{"title", "url", "snippet", "published_at", "acquired_at"}]}
POST {PH_API_URL}/api/runs/{PH_RUN_ID}/web/fetch    {"url": "...", "as_of": ... | null}
  200 {"url", "status": "ok" | "not_captured" | "no_content" | "failed", "title", "acquired_at", "published_at",
       "content", "truncated", "total_chars"}
Authorization: Bearer {PH_RUN_TOKEN}
  401  bad token, or the run is no longer running
  429  the run has made 30 web calls
  422  as_of in the future, or a malformed body
  502  Keenable failed; {"detail": "<Keenable's message>"}
```

Content is capped at 200,000 characters. The route sits outside basic auth in Caddy and is protected by the run token alone.

## 5. Agent behaviour and limits

The direction below was agreed on 3 December. Details are settled in a later brainstorm, and this section changes then. The rule behind all of it: the model saying it is done never ends a run. A check written in code does.

### 5.1 Reading the paper, not the abstract

In the map stage (API):

- Each search hit is resolved to full text before fetching: `arxiv.org/abs/<id>` and `arxiv.org/pdf/<id>` become `arxiv.org/html/<id>`, falling back to the PDF URL when the HTML version does not exist.
- The raw text Keenable returns in `content` is stored as the paper, `papers/S3.md`. The extraction in `structured` is kept separately and never replaces it.
- Each source records `fetched_url`, `chars`, `sha256`, `sections_found` (any of Abstract, Introduction, Method, Results, Limitations, Conclusion found as headings) and `read_depth`: `full` when the text exceeds 15,000 characters, or exceeds 8,000 with a Method or Results heading; otherwise `abstract`. arXiv abstract pages measure 1,500 to 3,000 characters.
- The extracted `quote` must appear in the stored text after whitespace normalisation. If it does not, `quote_verified` is false and the page shows that. An `abstract` source cannot be the only support for a number in a hypothesis.

In the VM, `/work/papers/S#.md` holds each paper's full text, and `ph sources` lists every source with its `read_depth`.

### 5.2 Staying on the intent

- The plan carries `intent`: the question restated in one sentence, plus what result would answer it. The user approves it with the plan.
- Each map source gets a relevance score from the cheap model against the intent. Sources below the threshold are dropped, and the drop is logged with its reason.
- The agent pursues only the planned hypotheses, with the metric and threshold fixed in the plan. `ph propose <exp> "<why>"` allows at most one unplanned experiment, inside the budget; it is recorded as a `deviation` event and labelled "unplanned" in the UI.

### 5.3 Limits, enforced by the harness

| Limit | Value | Enforced by |
|---|---|---|
| GPU time | `gpu_budget_seconds` from the approved credits | `ph gpu`: the remaining budget is the remote `timeout` |
| GPU jobs at once | 4 × GPUs (one per share); `run` takes a whole node | Slurm, through `run-job` |
| CPU job time | 10 minutes | `ph run` |
| Jobs per experiment | 3 | `ph run`, `ph gpu` |
| Identical failing command | refused after 2 identical failures | `ph run`, `ph gpu` |
| Agent turns | 60 | `claude --max-turns` |
| Wall clock | 25 minutes | API stops the VM and settles |
| No progress (no new job or metric) | 8 minutes | API stops the VM and settles |
| Concurrent runs | 2 | approve returns 409 |
| Keenable / Verda request rate | 4 in flight / 60 a minute | API semaphores |

`plan.json` carries these as a `limits` object, and the plan screen shows them next to the price. The run screen shows usage against each limit. The agent's dollar cost from Claude Code's `result` line is stored with the run.

### 5.4 More checks in `ph finish`

These join the six in 4.4:

7. Every `[S#]` cited in `report.md` is a paper the agent opened: `agent.jsonl` holds a Read tool call on `/work/papers/S#.md`, or a `ph sources S#` command.
8. Every passage in quotation marks followed by a citation `[S#]` appears in that paper's stored text after whitespace normalisation.
9. Each verdict's evidence cites the metric named in the plan for that hypothesis.
