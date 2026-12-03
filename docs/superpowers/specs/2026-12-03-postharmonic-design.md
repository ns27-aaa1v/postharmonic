# postharmonic: design

Date: 3 December 2026. Submission deadline 18:00 today (public repo, 2-minute YouTube video, short description). Event facts are in `docs/research/2026-12-03-event-and-apis.md`.

Revised at 12:40: a pivot from one agent post-training an existing model to parallel agent sandboxes that build models from the ground up. The earlier version is in git history (`8767e21`).

## What it is

postharmonic is a research platform that starts from the infrastructure, not from a finished model. Someone asks a research question. The platform maps what is already known, with sources, and proposes a priced plan. Once they approve it, several agent sandboxes run in parallel and coordinate. They search the web through Keenable, implement the architecture a paper proposes from the transformer block up, or run physics simulations in MuJoCo to curate a dataset, and they train on a shared GPU pool. The user gets findings with numbers and citations. A model or dataset the run produced can be sold behind a CREEM paywall.

Three ideas carry the product:

1. **Ground-up research.** Instead of looking for a Hugging Face checkpoint that uses a new transformer variant, an agent builds the variant and trains it against a baseline at equal parameters and tokens. Physical-AI questions run as simulations in CPU sandboxes.
2. **Keenable is the agents' research tool.** The upfront map and every search and read an agent makes during its run go through Keenable.
3. **CREEM is the payment layer for agents and what they make.** Every GPU share-minute, Keenable call and platform inference token is paid from CREEM credits held at approve. Models and datasets are sold as CREEM products.

Target: the main track (Keenable × CREEM), with the Verda challenge alongside. The Boat challenge is not a target; see Out of scope.

## System

```mermaid
flowchart TB
  R[Researcher browser] -->|ask, approve, publish| W[postharmonic-web]
  B[Buyer browser] -->|browse, buy, download| W
  W -->|/api| API

  subgraph CPU[Verda CPU instance, Caddy HTTPS]
    API[FastAPI + DBOS<br/>prepare_project, run_project, run_track x N,<br/>job scheduler, run gateway /api/runs, LLM gateway, market]
    PG[(Postgres 16<br/>projects, tracks, jobs, board, ledger,<br/>listings, licenses, dbos)]
    ART[/srv/artifacts/]
    API --- PG
    API --- ART
  end

  API -->|search, fetch, monitors| K[Keenable]
  K -->|monitor webhook| API
  API -->|plan, synthesis, cards, triage<br/>+ platform agents| VI[Verda Inference<br/>Kimi K3.1 Pro, DeepSeek V4.1 Flash]
  API -->|BYOK agents| BY[Anthropic or any<br/>OpenAI-compatible endpoint]
  API -->|checkout, credits, products, licenses| C[CREEM]
  C -->|webhook| API
  API -->|fork, upload, run, stop| BOAT

  subgraph BOAT[Boat: one VM per track]
    T1[Track T1<br/>agent harness + ph]
    T2[Track T2<br/>agent harness + ph]
    T3[Track T3<br/>agent harness + ph + MuJoCo]
  end

  T1 & T2 & T3 -->|HTTPS /api/runs + run token:<br/>ph web, board, jobs, LLM, publish| API
  T1 & T2 & T3 -->|ssh forced command + job token| GPU

  subgraph GPU[Verda GPU pool: 1 warm box, more booted on demand, 4 shares per GPU]
    RJ[run-job: run, fetch, put]
    D[/data/cache, /data/shared, /data/out/]
  end
  GPU -->|rsync artifacts| ART
```

| Service | Role |
|---|---|
| Verda CPU | API, Postgres, web build, artifact store, public HTTPS for webhooks and the run gateway (`/api/runs/*`) |
| Verda GPU pool | Starts with one warm GPU (4 shares, ¼ GPU each); the autoscaler boots more boxes of whatever type is in stock when the queue backs up. Shares are leased per job. Shared datasets and outputs |
| Verda Inference | Every control-plane LLM call, and the research agents when the user picks the platform model |
| Boat | One VM per track: the agent researches, writes code, simulates and dispatches GPU jobs |
| Agent harness | pi on OpenAI-compatible models (platform Verda models or the user's own), or Claude Code with the user's Claude key. Built-in web tools are off |
| Keenable | The map, live agent search and fetch, and Monitors after a run |
| CREEM | Credit packs, metered consumption of agent spend, and the marketplace for models and datasets |

No key for Keenable, CREEM, Boat, Verda or any LLM provider enters a VM. VMs hold a run-scoped token for the API and a job token for each GPU job.

## Model routing

| When | Call | Model | Runs in |
|---|---|---|---|
| Map | Write 3 search queries from the question | DeepSeek V4.1 Flash (Verda) | API |
| Map | Extract claim, method, numbers and `arch_spec` per page | Keenable fetch `content.prompt` | Keenable |
| Plan | Hypotheses, tracks, GPU quota, estimates, as JSON | Kimi K3.1 Pro, `reasoning_effort: low` (Verda) | API |
| Run | Each track's researcher | The user's choice (below) | Boat VM through the LLM gateway |
| Mid-run | Coordinator: judge each proposal for a new track | Kimi K3.1 Pro (Verda) | API |
| After run | Synthesis across tracks: verdicts, metrics, report with citations | Kimi K3.1 Pro (Verda) | API |
| After run | Model and dataset cards | DeepSeek V4.1 Flash (Verda) | API |
| Watch | Relevance note per monitor hit | DeepSeek V4.1 Flash (Verda) | API |

Control-plane calls go through one Pydantic AI client with typed outputs and are free to the user.

## The path the demo shows

1. **Ask.** The user types a question.
2. **Map** (target under 20 seconds). Verda writes 3 queries, Keenable search returns candidates, and 8 concurrent Keenable fetches with `content.prompt` extract each source's claim, method, key numbers and, for architecture papers, `arch_spec`. Sources appear as they land.
3. **Plan.** The planner returns hypotheses, 1 to 4 tracks (each with its kind, experiments and estimates), the GPU quota in shares with a one-line reason, and the price. The user picks the agent model. Mapping and planning are free.
4. **Approve.** If credits cover the reserve, the hold is placed and the run starts. If not, approve returns 402 and the page offers the smallest pack that covers the shortfall; CREEM checkout opens, the test card pays, the return page waits for the grant and approves again.
5. **Run.** One lane per track: VM status, the live agent log, its `ph web` calls, its GPU jobs (queued, running, done) and its spend. Beside the lanes are the board and a grid of the 16 GPU shares filling and draining. Proposals for new tracks appear with their decision.
6. **Findings.** A verdict per hypothesis, a chart of each experiment's metric against its baseline, the synthesized report with citations, and next directions. Credits settle; the ledger shows the hold, the charge and the release. Each model or dataset the run produced appears with its card and a Publish button.
7. **Sell.** The owner sets a price and publishes; the listing appears in `/market`. A buyer pays through CREEM checkout and downloads with their license key.
8. **Watch.** The project's Keenable Monitor lists hits, each with a relevance note and a "Start follow-up" button.

Every step has a loading, empty and error state.

## Parallelism

Two units, each with its own scheduler. Neither waits on the other.

| Level | Unit | Parallelizes | Spawned by | Scheduler | Limit per run |
|---|---|---|---|---|---|
| Research | **Track** = one sandbox = one agent | Thinking: distinct hypotheses, distinct code | Planner; coordinator mid-run | `run_project` → Boat | 4 live, 6 total |
| Compute | **Job** = one `ph gpu` call | Numbers: one training or eval execution | The agent in its track | Job scheduler → pool | `gpu_quota_shares`, at most 16 |
| Job size | GPU shares (¼ H100) | Packs small jobs onto one GPU, spreads big ones across GPUs | The agent, by model size | Job scheduler | 1 to 16 per job |
| Sim | CPU processes in the VM | MuJoCo rollouts | The template | The OS | VM cores |

**Which unit to spawn:** new thinking → new track; new numbers → new job; bigger model → bigger job.

- A **track** is for a different hypothesis or a different codebase. It costs a VM, agent tokens and the base charge, so the coordinator gates it.
- A **job** is for the same code with different settings: baseline, seeds, sweeps, ablations, held-out eval. The agent runs `ph gpu --async` several times, then `ph wait`. BRIEF.md says: "Never ask for a new track to run a sweep; launch jobs."
- **Job size** follows the model: up to 50M params 1 share; up to 300M 2; up to 1B 4 (a full H100); more is 8 or 16 with `torchrun` (DDP is in the template). The default is 1.

### Tracks and who spawns them

The `run_project` DBOS workflow is the only component that creates or stops sandboxes; it alone holds the Boat key. At start it launches one child workflow `run_track(run_id, track_id)` per planned track, with workflow id `{run_id}:{track_id}`. Each child launches, polls and stops its VM. The parent then handles proposals until no track is live, and finishes with `synthesize`, `collect_artifacts`, `settle` and `create_monitor`.

Mid-run spawning:

1. An agent runs `ph propose "<hypothesis>" --kind arch --why "..."`, or the user presses "Add track". The proposal is stored, posted to the board, and sent to the parent with `DBOS.send`. The agent does not wait.
2. The parent, waiting on `DBOS.recv_async("proposal", timeout=30)`, runs `review_proposal`: the coordinator (Kimi) sees the plan, board, results so far and remaining budget, and returns `accept`, `merge_into(Tn)`, `as_jobs(Tn)` (it is a sweep) or `reject`, with a reason. User proposals skip this step.
3. Guards in code: fewer than 4 live tracks (else `deferred` until one ends); at most 6 tracks per run; the estimated cost fits the unspent hold (else `needs_approval`).
4. Spawn: a child `run_track` for the new track, whose brief includes the proposal and the board so far, then a board post "T3 started: <title>, proposed by T1".

At approve the user sets a spawn allowance, by default 30% above the planned reserve, held up front. A proposal that needs more shows on the run page as "T1 proposes: … +38 credits [Approve] [Reject]". Approve tops up the hold, with the usual 402 to CREEM checkout if credits are short. Proposals still pending at the run cap become next directions. Every decision is a step output, so a restart resumes without duplicate spawns.

Stretch: the coordinator may recommend stopping a track whose hypothesis is already settled.

### GPU job scheduler

GPUs are leased per job, not per track, because an agent spends most of its time reading and writing code.

- Each H100 is 4 shares of 20 GB. Tables: `gpu_boxes (id, host, gpu_count, status)` and `gpu_shares (box_id, gpu_index, share_index, job_id | null)`.
- Several jobs on one GPU each get a memory cap (`torch.cuda.set_per_process_memory_fraction(shares/4)`, set by the job entrypoint from `PH_MEM_FRACTION`), with CUDA MPS on the box. Compute is time-sliced. Templates train to a fixed token count, so results stay comparable on a shared GPU. MIG is used instead if the spike shows Verda allows it; the scheduler is the same.

A job's life:

1. `ph gpu --shares 2 --async <exp> -- cmd` calls `POST /api/runs/{run}/jobs`. The job is `queued`.
2. A DBOS scheduler workflow, woken on every new or finished job, places queued jobs round-robin across tracks, within the run's `gpu_quota_shares`, best fit: 1 to 3 shares on one GPU, 4 or more on whole adjacent GPUs. The assignment is written in one transaction with `FOR UPDATE SKIP LOCKED`.
3. The job becomes `assigned` with `{box, devices, mem_fraction, job_token}`; the token is an HMAC over `job_id:box:devices:expiry`. `ph` long-polls for it.
4. `ph` ships the experiment over SSH to `run-job run <job_token>`. `run-job` verifies the token and runs `docker run --gpus '"device=N"' -e PH_MEM_FRACTION=...`. No valid token, no job.
5. On exit `ph` reports the wall time; the API marks the job done and frees its shares. Token expiry and a stale-job sweep every 60 seconds free shares if a VM dies.

The run's GPU budget is enforced here, centrally: the API refuses (402) to place a job the run cannot pay for.

The planner sets `gpu_quota_shares` (at most 16) with a reason, shown on the plan. Parallelism changes time, not price.

Hardware: **start with one GPU, add more only when they are needed and available.** At 11:32 Verda had no on-demand single H100 (docket c6). The pool therefore starts with the one warm box the infra lane gets (spot H100, or on-demand H200), registered in `gpu_boxes` as 4 shares. Each share is a quarter of that GPU's memory, whatever the GPU type.

- **Scale up.** A `gpu_autoscaler` DBOS workflow watches the queue. When queued jobs have wanted more shares than are free for 60 seconds, it calls Verda's `get_availabilities()`. It then boots the first type in stock from a preference list (H100, H200, A100; on-demand before spot) with the same `infra/gpu/setup.sh` image and caches, and adds it to `gpu_boxes` once `run-job` answers. A booted box helps later jobs, not the one that triggered it, because boot and setup take minutes.
- **Scale down.** A box with no job for 15 minutes is stopped and removed, except the first box, which stays warm until after the final.
- **Caps.** At most 3 boxes at once, and a total spend cap in settings. Every box is stopped after the final.
- **Spot preemption.** A spot box can be taken away. Its running jobs fail with `box_lost`, its shares are removed, and `ph` re-queues each job once.

In production the same autoscaler runs with larger caps.

## Agent-agnostic research agent

The user picks the research agent's model per run, on the plan page:

| Option | Provider | Harness | Who pays for inference |
|---|---|---|---|
| Platform (default) | Verda Inference: Kimi K3.1 Pro, or DeepSeek V4.1 Flash for cheap runs | pi | The user, in credits per token |
| Bring your own: Claude | Anthropic, user's key | Claude Code | The user's Anthropic account |
| Bring your own: OpenAI-compatible | Any `base_url` + key + model | pi | The user's provider account |

Fixed contracts make the harness swappable:

1. **Tools are a CLI.** Everything an agent does on the platform is a `ph` command: `web search`, `web fetch`, `post`, `board`, `wait-data`, `propose`, `gpu`, `wait`, `put-data`, `publish`. Any harness that runs shell commands can use it.
2. **Instructions are a file:** `BRIEF.md`, the same for every harness.
3. **Output is a file contract:** `events.jsonl` (through `ph`), `results.json`, `report.md`; `run.sh` always appends `done`.
4. **Adapters are the pluggable middle.** `harness/agents/<name>/start.sh` (today `claude-code` and `pi`) starts the agent headless with the brief, a turn cap and its built-in web tools disabled; points its LLM base URL at the gateway with `PH_RUN_TOKEN` as the key (`ANTHROPIC_BASE_URL` for Claude Code, a custom provider in `models.json` for pi); and maps its JSON stream to the common `agent.jsonl` line `{ts, kind: text | tool_call | usage, text}`, tool inputs cut to 500 characters. `run.sh` picks the adapter from `PH_HARNESS`.

### LLM gateway

`POST /api/runs/{run}/llm/openai/v1/chat/completions` and `POST /api/runs/{run}/llm/anthropic/v1/messages`, both streaming (SSE passthrough with httpx; Caddy flushes `/api/runs/*` at once). Auth is the track's `PH_RUN_TOKEN`. The gateway forwards with the platform's Verda key or the user's decrypted key, reads token usage from each response, records a `usage` event and adds it to the track's spend. Platform runs get 402 when the track's inference budget is spent. BYOK runs have a turn cap and a token cap per track.

BYOK keys are entered in the UI (`POST /api/provider-keys`), stored encrypted with Fernet under a server secret, never returned, and deletable. Because keys stay in the API, a compromised agent can spend only up to its cap and cannot take the key, which matters most for the shared platform key.

## Run gateway: `/api/runs/{run}/…`, built on `ph web`

Every call from a VM goes to one route family the API already serves for `ph web` (contracts 4.5): `/api/runs/{run_id}/…`, outside basic auth, with a bearer token as the only credential. The pivot extends it rather than adding a second gateway.

- **Token.** `PH_RUN_TOKEN` is a random token stored on the track's row (today on the run's row, which is track T1). It works only while its track is starting or running, and it names the track, so every call, job and board post is attributed to it. `PH_API_URL` and `PH_RUN_ID` come with it at launch.
- **Web, as built.** `ph web search QUERY [--as-of DATE] [--n N]` and `ph web fetch URL [--as-of DATE]` call `POST /api/runs/{run}/web/search` and `/web/fetch`, which call Keenable search and fetch, or Keenable's Time Machine with `--as-of`. Each call is a job of kind `web` whose output file (`/work/web/W<k>.json` or `.md`) carries its sha256. Web results are not sources: they are not cited as `[S#]`, and numbers come only from `ph metric`. The pivot keeps that rule, because `ph finish` checks provenance against it.
- **Limits and price.** At most 30 web calls per track, counted atomically (429 after that). Settle charges `ceil(web_calls / 10)` credits per track from the same counter.
- **Board.** `ph post <kind> "<text>" [--data name]` and `ph board [--since N]` through `GET|POST /api/runs/{run}/board`; `ph wait-data <name> --timeout 600` polls until a `dataset` post with that name exists. Kinds: `finding`, `dataset`, `request`, `warning`, `proposal`.
- **The rest of the family.** `POST /api/runs/{run}/proposals`, `POST /api/runs/{run}/jobs` with `GET /jobs/{id}` (long-poll) and `POST /jobs/{id}/finish`, `POST /api/runs/{run}/publish`, and the LLM gateway at `/api/runs/{run}/llm/…`.
- `BRIEF.md`: "Search with `ph web search` before designing anything; read the papers you build from; read the board before every GPU job."

## Experiment kinds and templates

Templates are known-good code. Agents copy them and change named parts only.

| Kind | Template (`harness/templates/<kind>/`) | Runs on | Agent changes |
|---|---|---|---|
| `arch` | `model.py`: a minimal GPT, about 200 lines, with a block registry; `train.py`: token budget, bf16, DDP, checkpoint; `eval.py`: val loss, params, tokens/s | GPU jobs | Adds a block from the arch spec it found, registers it, sets `config.json`. Baseline is `standard` at equal params and tokens |
| `sim` | `rollout.py`: `mujoco` + `gymnasium[mujoco]`, headless, friction, mass and damping randomization, one worker per core; writes `npz` shards of `(obs, act, next_obs)` | Boat CPU | Env, ranges, episodes; then `ph put-data` and `ph publish dataset` |
| `arch` on sim data | `dyn_model.py` + `train_dyn.py`: transformer dynamics model, held-out-physics eval | GPU jobs | Data names from the board, the block |
| `posttrain` | The LoRA templates from the earlier design | GPU jobs | As before. Halo is optional |

`run-job` verbs: `run <job_token>`, `fetch`, and `put <run_id> <name>`, which receives a tar into `/data/shared/<run_id>/<name>` (200 MB cap, no path escapes). Jobs mount `/data/shared/<run_id>` read-only and write to `/data/out/<run_id>/<exp>/`. TinyStories (tokenized) and the Qwen model are pre-cached in `/data/cache`, so downloads are never billed.

## Pricing

1 credit = €0.10. Packs through CREEM: 100 credits for €10, 500 credits for €45. CREEM's fee is 3.9% + 40c, about 8% of the €10 pack.

| Item | Price | Our cost | Margin |
|---|---|---|---|
| Track (sandbox) | 5 credits each | Boat VM time | — |
| GPU | 0.5 credits per share-minute (2 per full H100 minute) | $0.092 per H100 minute | about 2.3× |
| Keenable calls | 1 credit per 10 | $0.004 per call | about 2.3× |
| Platform inference | per million tokens per model, about 2× Verda's price | Verda token price | about 2× |
| BYOK inference | 0 | 0 | — |

- Map, plan and control-plane LLM calls are free.
- Approve holds `reserve = ceil(1.2 × (5 × tracks + 0.5 × est_share_minutes + ceil(est_web_calls / 10) + inference_credits(est_tokens))) + spawn_allowance`.
- Settle charges `5 × finished_tracks + ceil(0.5 × share_minutes) + ceil(web_calls / 10) + inference_credits(tokens)` and releases the rest. A failed track is not charged its 5-credit base. Rounding happens once, at settle. Credits are integers, and a charge never exceeds the hold.
- The run page shows live spend per track.

Ledger rows in Postgres have kinds `grant`, `hold`, `release`, `charge`, `sale` and `fee`; `available = granted − charged − held`. CREEM is called for grant (verified checkout webhook) and consume (at settle), each with an idempotency key (the checkout id; the run id plus `settle`). If CREEM's credits API fails its spike, the ledger stays local and CREEM keeps checkout.

All prices live in one settings block; `GET /api/credits` returns packs and `GET /api/agent-models` returns model prices, so the web app holds no prices.

## Marketplace

- **Agents draft.** `ph publish <model|dataset> <path> --title "..." --summary "..."` registers an artifact (weights in `/data/out/<run_id>/`, a dataset in `/data/shared/<run_id>/`) through `POST /api/runs/{run}/publish`. Agents cannot set a price or make a listing live.
- **The owner publishes.** At the end of a run `collect_artifacts` copies each artifact to `/srv/artifacts/<id>/` with its sha256 (500 MB cap), and DeepSeek Flash writes its card from `results.json` and the sources. On Findings the owner sets a price and publishes; the API creates a CREEM product (`POST /v1/products`, one-time price, license keys if the spike confirms them).
- **The buyer purchases.** `/market` lists listings with their cards, metrics and source projects. Buy opens a CREEM checkout; the verified CREEM webhook, routed by product, creates a license row.
- **Download.** `GET /api/market/listings/{id}/download?key=...` checks the license (through CREEM's license validation if available, otherwise the API's own token issued on the webhook) and streams the file.
- **Revenue.** With no accounts, the demo account owns every listing and the platform's CREEM store is merchant of record. Each sale is ledgered as `sale` (owner's share) and `fee` (platform's 10%). Creator payouts are a later feature, said so in the pitch.

## Architecture details

### Workflows

Background work runs as durable DBOS Transact workflows (`dbos` 3.7.0, MIT) in the same Postgres database under DBOS's `dbos` schema. `DBOS.launch()` and `DBOS.destroy()` run in the FastAPI lifespan with one uvicorn worker. On launch DBOS resumes every pending workflow from its last completed step.

- `prepare_project(project_id)`: map, then plan.
- `run_project(run_id)`: hold, child `run_track` per track, the proposal loop, then `synthesize`, `collect_artifacts`, `settle`, `create_monitor`.
- `run_track(run_id, track_id)`: launch the VM, poll its logs until `done` or the cap, stop the VM.
- `gpu_scheduler`: places queued jobs, woken by job events.

Workflow functions hold no I/O, clock reads or randomness; all of that lives in steps. Every step is safe to re-run: events are unique on `(run_id, track_id, seq)`, the ledger charge is unique per run, share assignments are unique per job, CREEM calls carry idempotency keys. Async workflows use `await DBOS.sleep_async(...)`.

There are no user accounts. One demo account owns every project and one CREEM customer.

### Project states

`mapping → planning → planned → running → done`. Any state can go to `failed`, with `failure {stage, service, message}`. `stalled` is a flag on a track. A follow-up is a new project with `parent_id` and `origin_hit_id`.

### Run harness in each VM

| Piece | Path | Does |
|---|---|---|
| Launcher | `api/app/runs/launcher.py` | Forks the base VM (`ttlSeconds` 3600 backstop), uploads `plan.json`, `BRIEF.md` and the templates through Boat's command API, sets `PH_RUN_TOKEN` (per track), `PH_API_URL`, `PH_RUN_ID`, `PH_HARNESS`, `PH_MODEL`, the GPU SSH key, and starts `run.sh` detached |
| Poller | `api/app/runs/poller.py` | Tails `agent.jsonl` and `events.jsonl` per track from stored byte offsets, only up to the last newline; `seq` is the line number; folds events into the track |
| `run.sh` | `harness/run.sh` | Runs the adapter for `PH_HARNESS` as a non-root user, then always appends `done` with the exit code |
| Adapters | `harness/agents/{claude-code,pi}/start.sh` | Start the agent, point it at the LLM gateway, normalize its stream |
| `ph` | `harness/ph` | Stdlib Python CLI: the gateway verbs, `event`, `gpu`, `wait`, `put-data` |
| `run-job` | `infra/gpu/run-job` | SSH forced command on the GPU box: `run`, `fetch`, `put`, token-checked |
| Base VM | built by infra | Both harnesses, `ph`, `mujoco` and `gymnasium[mujoco]`, the GPU SSH key, a non-root user, saved as a Boat snapshot; `harness/bootstrap.sh` otherwise |

Files the agent writes: `/work/events.jsonl` (through `ph` only; types `step`, `experiment`, `metric`, `heartbeat`, `error`, `done`), `/work/results.json` (per experiment status, metrics with baselines; per hypothesis verdict and evidence; next directions), `/work/report.md` (cites `[S3]`).

Boat caps output streaming at 8 MiB per waiting stream and 10 MiB an hour compressed, so adapters keep assistant text and tool calls with inputs cut to 500 characters, and drop tool results.

Limits: a run past 25 minutes of wall-clock time is ended by the API, settled on actual use, and its VMs stopped. A track with no event for 5 minutes is flagged stalled; GPU heartbeats every 30 seconds keep a healthy job from tripping it.

Optional after the path works: the run page embeds a VM's live desktop through `POST /sandboxes/{id}/desktop`.

### API contract

The API lane writes Pydantic response models and one fixture per project state first, and serves fixtures before handlers are real. `openapi.json` is committed after every endpoint change; the web repo regenerates its client from it. Run gateway routes are excluded from `openapi.json`.

| Method and path | Does |
|---|---|
| `POST /api/projects` `{question}` | Creates the project and starts mapping |
| `GET /api/projects` | Lists projects |
| `GET /api/projects/{id}` | The project with sources, plan, run, findings, artifacts and watch |
| `POST /api/projects/{id}/approve` `{agent, spawn_allowance_credits?}` | Places the hold and starts the run; 402 `{required, available, shortfall, suggested_pack}` when short |
| `GET /api/projects/{id}/events?after=t1:40,t2:12` | Agent log and run events after a per-track cursor |
| `GET /api/projects/{id}/board` | Board posts |
| `POST /api/projects/{id}/tracks` `{hypothesis, kind}` | User-proposed track |
| `POST /api/projects/{id}/proposals/{pid}/approve`, `/reject` | Decide a proposal that needs approval |
| `POST /api/projects/{id}/watch/check` | Triggers the monitor and reads its results |
| `POST /api/watch-hits/{id}/follow-up` | Creates a follow-up project |
| `GET /api/gpus` | The pool as GPUs × 4 shares, each free or held by a job |
| `GET /api/agent-models` | Platform models with prices, and supported BYOK providers |
| `POST /api/provider-keys`, `GET`, `DELETE /api/provider-keys/{id}` | BYOK keys, listed by last 4 characters |
| `GET /api/credits` | Balance, holds, available, ledger and packs |
| `POST /api/credits/checkout` `{pack, project_id?}` | CREEM `checkout_url` for a credit pack |
| `POST /api/artifacts/{id}/publish` `{price_cents}` | Creates the CREEM product and the listing |
| `GET /api/market/listings`, `GET /api/market/listings/{id}` | The store |
| `POST /api/market/listings/{id}/checkout` | CREEM `checkout_url` for a listing |
| `GET /api/market/listings/{id}/download?key=` | Licensed download |
| `POST /api/webhooks/creem` | Verifies `creem-signature` on the raw body; grants credits from the pack table or creates a license, by product |
| `POST /api/webhooks/keenable/{project_id}` | Verifies the Standard Webhooks signature, stores the hit |
| Run gateway (`PH_RUN_TOKEN`) | `POST /api/runs/{run}/web/search`, `/web/fetch` (built), `GET|POST /api/runs/{run}/board`, `POST /api/runs/{run}/proposals`, `POST /api/runs/{run}/jobs`, `GET /api/runs/{run}/jobs/{id}`, `POST /api/runs/{run}/jobs/{id}/finish`, `POST /api/runs/{run}/publish`, `/api/runs/{run}/llm/{openai,anthropic}/...` |

Response shapes (minimum fields):

- project: `id, question, status, failure | null, parent_id, origin_hit_id, created_at`
- `sources[]`: `id` (`S1`…), `url, title, published_at, claim, method, key_numbers, quote, arch_spec | null`
- `plan`: `hypotheses[] {id, text}`, `tracks[] {id, title, kind, hypothesis_ids, experiments[] {id, title, measures}, depends_on[], est_share_minutes, est_web_calls, est_tokens}`, `gpu_quota_shares, gpu_quota_reason, est_credits, reserve_credits`
- `run`: `status, started_at, ended_at, agent {mode, provider, model}, gpu_quota_shares, gpu_budget_share_minutes, spawn_allowance_credits, credits_reserved, credits_charged, tracks[], proposals[]`
- track: `id, title, kind, status, vm_status, stalled, last_event_at, share_minutes, web_calls, tokens_in, tokens_out, inference_credits, experiments[] {id, status, metrics[] {name, value, baseline}}, jobs[] {id, exp, shares, status, devices[], queued_at, started_at, ended_at}`
- proposal: `id, from, text, kind, est_credits, status (pending | accepted | merged | as_jobs | rejected | needs_approval | deferred), decision_reason, spawned_track_id`
- `findings`: `hypotheses[] {id, verdict, evidence}`, `experiments[] {id, track_id, metrics[]}`, `report_md, next_directions[]`
- `artifacts[]`: `id, track_id, kind, title, size, sha256, card_md, listing_id | null`
- listing: `id, artifact_id, title, kind, price_cents, card_md, metrics, project_id, creem_product_id, created_at`
- event: `seq, ts, track_id, source (agent | run), type, message`, plus `experiment_id, job_id, status, name, value, share_seconds` where they apply
- board post: `id, track_id | user, ts, kind, text, data_name`
- credits: `balance, held, available, ledger[] {id, ts, kind, credits, project_id, creem_ref}, packs[] {id, credits, price_cents}`

## Demo

Opening line: "postharmonic is a research platform that starts from the infrastructure, not the model: agents in parallel sandboxes read the web through Keenable, build the architecture a paper proposes from scratch, train it on a shared GPU pool, and pay for everything through CREEM — and what they build, you can sell."

1. **Golden arch run:** "Does differential attention lower TinyStories validation loss against a standard transformer at about 10M parameters, at an equal token budget?" T1 trains the baseline, T2 builds the variant from the paper it read through `ph web search` and `ph web fetch`. Each sweeps learning rates as quarter-GPU jobs. The best model is drafted as a listing.
2. **Agent comparison:** the same question with BYOK Claude through Claude Code, compared on Findings: verdicts, cost, time.
3. **Sim run:** "Does a transformer dynamics model trained on friction-randomized Hopper rollouts stay accurate at unseen friction?" Two sim tracks produce data; T3 trains on both and compares.
4. **Money path, live:** approve on an account short of credits → 402 → CREEM pack checkout → the run starts and the spend meter climbs. Then publish the golden model for €5, buy it in a second browser through CREEM checkout and download it with its license key.

Golden runs are real runs of the real path, never repaired by hand. A 60-second fallback recording of the full path exists before 17:00.

## Errors and limits

- Every external call has a timeout. A failure moves the project or the track to `failed` with the service and message shown.
- Webhook handlers read the raw body, verify with `hmac.compare_digest` (Keenable: `verify_webhook`, which also checks the 5-minute window) and deduplicate on the event id.
- Model output and agent output are untrusted. The plan, coordinator decisions and `results.json` are validated against Pydantic models. An invalid plan is regenerated once, then the project fails; an invalid `results.json` fails that track and the page shows its raw report.
- Credits are granted only from the server-side pack table; licenses only from verified webhooks for known products.
- Tokens: `PH_RUN_TOKEN` works only while its track is starting or running; job tokens expire with the job.

## Security

- Caddy basic auth protects everything except `/api/webhooks/*`, `/api/runs/*` (run token), `/market` and `/api/market/*`.
- No service key enters a VM; the gateways hold them. BYOK keys are Fernet-encrypted at rest and never returned or logged.
- The GPU SSH key reaches only the forced command, and every job needs a valid job token. Docker on the GPU box amounts to root for jobs; accepted for one demo account and stated in the README.
- The Anthropic key and Verda key are created for the event with spend limits and rotated afterwards.
- Both repos get a secret scan before they go public.

## Repos and stack

Two repos in the `ns27-aaa1v` org, both public by 17:30. The API contract is the only thing they share.

### `postharmonic` (this repo): API, harness and infra

| Part | Stack |
|---|---|
| `api/` | Python 3.13 with uv; FastAPI and uvicorn; SQLAlchemy 2 with psycopg 3 on Postgres 16; pydantic-settings; Pydantic AI on Verda Inference; DBOS 3.7.0; `keenable` SDK; `boat-sdk`; `verda` SDK; httpx for CREEM REST and the LLM gateway passthrough; `cryptography` (Fernet). pytest, ruff |
| `harness/` | `run.sh`, `BRIEF.md`, `ph`, `bootstrap.sh`, `agents/{claude-code,pi}/`, `templates/{arch,sim,posttrain}/` |
| `infra/` | `compose.yaml` (Postgres, API, Caddy), the API Dockerfile, setup scripts for the CPU host and the GPU box (MPS, data cache), `gpu/run-job` |
| Root | `justfile`; `openapi.json`, regenerated by `just openapi` and committed |

Kit files are added as fresh commits, credited in the README; the team asks an organiser to confirm this is within the rules.

Hosting: Caddy gets HTTPS from an IP-based hostname (such as sslip.io) unless the team has a domain by 12:30. The web build is copied into Caddy's web root.

### `postharmonic-web`: the web app

React 19, Vite 8, TypeScript 6, TanStack Router and Query, Tailwind 4, the React Compiler, Biome, pnpm; client generated with `@hey-api/openapi-ts`. New screens: track lanes, the board feed, the GPU share grid, proposals, the agent picker and BYOK keys, Publish on Findings, `/market` and the listing page. Component sources and licences are unchanged from the earlier design: shadcn/ui on Base UI, Beautiful UI, Panelo UI, libraries.dev, MIT-only 21st.dev pieces, no React Bits.

## Lanes

| Lane | Owner | Owns |
|---|---|---|
| Web | Abhinav | `postharmonic-web`: every screen in the path, run lanes, board, GPU grid, market, credits and checkout return. Builds against fixtures |
| Infra | Ashutosh | `postharmonic/infra`: CPU host, GPU pool (warm box, autoscaler boot script, MPS, caches, `run-job` with job tokens and shares), the Boat base snapshot with both harnesses and MuJoCo, the templates proven by hand, CREEM store, products and webhook, the Verda write-up |
| Harness and API | the team lead, with Claude | `postharmonic/api` and `postharmonic/harness`: models and fixtures first, then map, plan, approve, ledger, tracks and proposals, job scheduler, agent and LLM gateways, market, settle, monitors, webhooks, `BRIEF.md`, `ph`, adapters |

## Spikes (30 minutes each, scripts kept as smoke tests)

Harness and API lane:

0. DBOS in FastAPI: an async workflow with two steps, a `sleep_async`, a child workflow and `send`/`recv`, killed mid-sleep and resumed. Fallback: asyncio tasks with the same idempotent steps.
1. CREEM test mode: checkout, webhook, credits grant/consume/balance; create a product by API, buy it, validate a license key.
2. Boat: 4 concurrent VMs; upload, detached run as non-root, read from an offset; outbound HTTPS from a VM to the API.
3. Verda Inference and Keenable: a structured plan from Kimi; 8 concurrent fetches with `content.prompt` and `arch_spec`; both timed.
4. Agents: pi + Kimi on Verda through a stub gateway finishes the arch template task headless and calls `ph`; Claude Code with `ANTHROPIC_BASE_URL` on the gateway streams; Verda Inference with 4 agents at once.
5. Keenable Monitors: create, trigger, read results.

Infra lane:

1. Verda: does the code pay for GPU and CPU instances; which GPU types are in stock on-demand and spot; boot-to-ready time for the autoscaler.
2. GPU box: `docker --gpus '"device=2"'` isolation; 4 small jobs on one GPU under MPS with memory fractions; is MIG allowed.
3. The arch template: 10M params on TinyStories, val loss and time at a fixed token budget.
4. MuJoCo Hopper rollouts per second in a Boat VM.
5. SSH from a Boat VM to the GPU box; hostname and HTTPS on the CPU host.

## Checkpoints

| Time | Done means |
|---|---|
| 12:50 | Docs updated; fixtures for the new contract started |
| 13:15 | Every spike has an answer |
| 13:45 | Models, fixtures, gateways, `ph` verbs and BRIEF per kind; infra has `run-job put`, caches, snapshot, templates proven by hand |
| 14:45 | One arch track end to end through real services, with agent searches |
| 15:30 | Two tracks with the board and packed GPU jobs; the golden run; publish, buy and download once |
| 16:30 | Feature freeze; sim golden if green; record the video; README credits and the Verda write-up |
| 17:30 | Secret scan, repos public, video on YouTube, submission sent |

## Testing

- Unit:
  - Pricing and settle: per track, per share-minute, per search, per token, rounding, failed tracks, never above the hold.
  - Tokens: `PH_RUN_TOKEN` rejection after its track ends; job tokens and device checks in `run-job`.
  - Gateways: 402 at each budget; correct upstream and key per agent mode; no key in any response or log.
  - Scheduler: no double-booking under races; packing and whole-GPU placement; round-robin fairness; quota; stale-job sweep.
  - Spawning: exactly one track per accepted proposal across a restart; `needs_approval`, `deferred`, `as_jobs`, `merged`; the 4-live and 6-total caps.
  - Market: a listing purchase webhook creates one license; download refused without a valid license.
  - Webhook signatures; plan, decision and results validation; the poller's line splitting and per-track cursor; `run-job put` path and size checks; each adapter's stream filter on a recorded sample.
- Smoke: every spike script.
- End to end at 14:45 and 15:30, as in the checkpoints.

## Cut order

1. The coordinator's stop and rebalance.
2. Automatic mid-run spawning (proposals are shown; only "Add track" spawns).
3. Platform agents as default, if pi + Kimi is not reliable by 13:30: BYOK Claude becomes the default and platform agents ship as beta.
4. The GPU autoscaler: the pool stays at the one warm box with 4 shares; same scheduler.
5. The sim track feeding another track (sim trains on its own data).
6. The `posttrain` kind and Halo.
7. CREEM license keys (the API issues its own token).
8. The live board (tracks run independently).
9. The Keenable webhook (Watch reads results after a trigger); follow-up projects; component sources beyond shadcn/ui and one other.

Never cut: two parallel tracks building a model from scratch on real GPUs; agent web calls through Keenable (`ph web`) paid from CREEM credits; checkout to grant to gated run to settled ledger; publish, buy and download of one artifact through CREEM; the sourced map.

## Out of scope

- The Boat challenge. If the path is done by 15:30, timing parallel tracks against a sequential run would be the entry.
- Accounts, teams, creator payouts, sharing, multiple GPU boxes at once (the pool supports them; the autoscaler is not built), Keenable SELECT and MCP, mobile layout.
