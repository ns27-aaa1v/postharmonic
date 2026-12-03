# postharmonic: design

Date: 3 December 2026. Submission deadline 18:00 today (public repo, 2-minute YouTube video, short description). Event facts are in `docs/research/2026-12-03-event-and-apis.md`.

## What it is

postharmonic lets someone without a lab run frontier ML research autonomously. They ask a research question. The product maps what is already known, with sources, and proposes a plan of experiments with a price. Once they approve the plan, an agent runs the experiments on real machines, including GPU post-training runs. They get findings with numbers and citations. The project then keeps watching the literature and offers follow-up projects when relevant new work appears.

It is a connecting product: Keenable, CREEM, Boat, Verda, Halo and Claude Code do the heavy work, and postharmonic is the control plane and the research UX on top.

Target: the main track (Keenable × CREEM), with the Verda challenge alongside. The Boat challenge is not a target; see Out of scope.

## How each sponsor is central

| Service | Role in the product |
|---|---|
| Keenable search + fetch | Builds the frontier map: what is known, with a quote and link per source. The plan and the report cite it. |
| Keenable Monitors | Created automatically when a run finishes. Watches the project's topic; each hit can start a follow-up project. |
| CREEM | Sells credit packs through checkout. The checkout webhook grants the credits in CREEM, and each finished run consumes its charge through CREEM's credits API. |
| Verda Inference | Runs the planner (Kimi K3.1 Pro, `reasoning_effort: low`) and the cheap calls (DeepSeek V4.1 Flash): query writing, extraction, monitor-hit triage. |
| Verda GPU instance | One warm H100 (`1H100.80S.30V`) that runs every GPU job. H100 is Halo's validated path; an A100 runs Halo's single-GPU LoRA only as "not validated", so it is the fallback if no H100 is in stock. |
| Verda CPU instance | Hosts the API, the web build and Postgres behind Caddy, and gives webhooks a public HTTPS URL. |
| Boat | One VM per run. The agent works there: writes code, runs small CPU work, dispatches GPU jobs, writes results. |
| Halo | The training engine for post-training experiments, if its smoke job passes by 12:30. Otherwise a plain PEFT LoRA script in a stock PyTorch image replaces it. |
| Claude Code | The agent harness inside the Boat VM, run headless as a non-root user. Chosen over Codex because the team has Anthropic credits and runs Claude Code every day. |

## The one path the demo shows

1. **Ask.** The user types a question. The demo question: "Does LoRA rank change how well Qwen3-0.6B learns news-topic classification from 4,000 labelled examples?" (base model vs rank 8 vs rank 64 on 500 held-out AG News rows; estimated 5 to 8 minutes of GPU time, to be measured at 12:30).
2. **Map** (target under 20 seconds, measured at the 12:30 spike). Verda Inference writes 3 search queries. Keenable search returns candidates, and 8 concurrent Keenable fetches with `content.prompt` extract each source's claim, method and key numbers. Sources appear on the page as they land.
3. **Plan.** The planner turns the map into hypotheses and experiments. Each experiment states what it measures and its estimated GPU minutes. The page shows the price. Mapping and planning are free.
4. **Approve.** If available credits cover the reserve, the hold is placed and the run starts. If not, approve returns 402 and the page offers the smallest pack that covers the shortfall; CREEM checkout opens, the test card pays, the return page waits for the grant and approves again.
5. **Run** (minutes). A Boat VM boots, Claude Code follows the brief, and the page shows the live agent log, an experiment card per experiment, and GPU minutes and credits counting up.
6. **Findings.** A verdict per hypothesis (supported, refuted or inconclusive), a bar chart of each experiment's metric against its baseline, the report with citations into the map, and next directions. Credits settle, and the released hold shows in the ledger.
7. **Watch.** The project's Keenable Monitor lists hits, each with a one-line relevance note and a "Start follow-up" button that creates a new project linked to this one.

Every step has a loading, empty and error state.

## Pricing

1 credit = €0.10. Packs through CREEM: 100 credits for €10, 500 credits for €45. CREEM's fee is 3.9% + 40c, about 8% of the €10 pack.

- Map and plan: free, so the user sees the value before paying.
- Run: a base charge plus 2 credits per GPU minute. One H100 minute costs us $0.092 (about €0.085), so GPU minutes carry about 2.3× margin. The base starts at 10 credits and is set from the golden run's measured agent cost (Claude Code reports it) before recording.
- Approve places a hold of `reserve_credits = ceil(1.2 × (base + 2 × est_gpu_minutes))`. The run's GPU budget is `gpu_budget_seconds = (reserve_credits − base) / 2 × 60`.
- GPU time is the wall-clock time of each remote job, summed per run, rounded up to whole minutes once at settle. A finished run is charged `base + 2 × gpu_minutes`; a failed run is charged `2 × gpu_minutes` only. The rest of the hold is released.
- Credits are integers.

Ledger rows in Postgres have kinds `grant`, `hold`, `release` and `charge`; `available = granted − charged − held`. CREEM is called twice per money movement that matters: grant on the verified checkout webhook, and consume at settle. Both carry an idempotency key made once per operation (the checkout id; the run id plus `settle`). If CREEM's credits API fails its spike, the ledger stays local, CREEM owns checkout and the payment webhook, and the pitch says so.

For Q&A: the warm H100 is a demo choice; at $5.51 an hour it needs about 26 billed minutes an hour to break even, and production boots a GPU per run. Watch is the natural recurring charge (credits per watched project per month); it is not built today.

All prices live in one settings block, and `GET /api/credits` returns the packs so the web app holds no prices.

## Architecture

```
postharmonic-web ──poll──▶ Caddy (basic auth, except /api/webhooks/*) ─▶ api (FastAPI, one worker) ─▶ Postgres
                                                                            │
     ┌──────────────┬──────────────┬─────────────┬─────────────────────────┤
 Keenable        Verda          CREEM        Boat VM per run ──ssh──▶ Verda GPU box
 search/fetch    Inference      checkout,    Claude Code, ph          run-job, training image
 monitors        planner        credits
     │                            │
     └──── webhooks ─▶ api ◀──────┘
```

The web app polls every 2 seconds while a project is mapping, planning or running.

Background work runs as durable workflows on DBOS Transact (`dbos` 3.7.0, MIT), checkpointed in the same Postgres database under DBOS's own `dbos` schema. `DBOS.launch()` and `DBOS.destroy()` run in the FastAPI lifespan, with one uvicorn worker. On launch DBOS re-runs every pending workflow from its last completed step, so an API restart mid-run resumes the run instead of losing it.

- `prepare_project(project_id)`: map, then plan. Each Keenable and Verda call is a step.
- `run_project(run_id)`, started on approve with the run id as its workflow id, so a double approve returns the existing workflow: launch the VM (step), then loop a `poll` step that reads both logs for up to 30 seconds and returns the new offsets and whether `done` arrived, then `settle` (step), `stop_vm` (step) and `create_monitor` (step). The loop ends on `done` or the 25-minute cap.

Workflow functions hold no I/O, clock reads or randomness; all of that lives in steps. Every step is safe to re-run: events are inserted on a unique `(run_id, seq)`, the ledger charge is unique per run, and CREEM's consume carries the run's idempotency key. Use `await DBOS.sleep_async(...)` inside async workflows; the blocking `DBOS.sleep` raises inside an event loop.

There are no user accounts. One demo account owns every project and one CREEM customer, whose id is created in the CREEM spike and kept in settings.

### Project states

`mapping → planning → planned → running → done`. Any state can go to `failed`, with `failure {stage, service, message}` shown on the page. `stalled` is a flag on the run, not a state. A follow-up is a new project with `parent_id` and `origin_hit_id`, so every screen is reused and no state goes backwards.

### API contract

The API lane writes the Pydantic response models and one fixture per project state first, and serves the fixtures before any handler is real. `openapi.json` is committed after every endpoint change; the web repo regenerates its client from it.

| Method and path | Does |
|---|---|
| `POST /api/projects` `{question}` | Creates the project and starts mapping |
| `GET /api/projects` | Lists projects |
| `GET /api/projects/{id}` | The project with sources, plan, run, findings and watch |
| `POST /api/projects/{id}/approve` | Places the hold and starts the run; 402 `{required, available, shortfall, suggested_pack}` when short |
| `GET /api/projects/{id}/events?after={seq}` | Agent log and run events after a sequence number |
| `POST /api/projects/{id}/watch/check` | Triggers the monitor and reads its results (for the demo) |
| `POST /api/watch-hits/{id}/follow-up` | Creates a follow-up project in `mapping`; returns its id |
| `GET /api/credits` | Balance, holds, available, ledger and packs |
| `POST /api/credits/checkout` `{pack, project_id?}` | Returns a CREEM `checkout_url` whose success URL is `/credits/return?project={id}` |
| `POST /api/webhooks/creem` | Verifies `creem-signature` on the raw body, then grants credits from the server-side pack table |
| `POST /api/webhooks/keenable/{project_id}` | Verifies the Standard Webhooks signature with that project's secret, then stores the hit |

The credits return page polls `/api/credits` until the grant appears, because the webhook can land after the redirect, then calls approve again.

Response shapes (minimum fields):

- project: `id, question, status, failure | null, parent_id, origin_hit_id, created_at`
- `sources[]`: `id` (`S1` to `S8`, the ids the report cites), `url, title, published_at, claim, method, key_numbers, quote`
- `plan`: `hypotheses[] {id, text}`, `experiments[] {id, hypothesis_id, title, measures, est_gpu_minutes}`, `est_credits, reserve_credits`
- `run`: `status, started_at, ended_at, last_event_at, stalled, gpu_seconds, gpu_budget_seconds, credits_reserved, credits_charged, experiments[] {id, status, gpu_seconds, metrics[] {name, value, baseline}}`. The API folds events into `experiments[]`; the web app does not.
- `findings`: `hypotheses[] {id, verdict, evidence}`, `experiments[] {id, metrics[] {name, value, baseline}}`, `report_md, next_directions[]`
- `watch`: `status (off | active | checking), last_checked_at, hits[] {id, url, title, published_at, relevance_note, follow_up_project_id}`
- event: `seq, ts, source (agent | run), type, message`, plus `experiment_id, status, name, value, gpu_seconds` where they apply
- credits: `balance, held, available, ledger[] {id, ts, kind, credits, project_id, creem_ref}, packs[] {id, credits, price_cents}`

## Run harness

Three pieces: the API orchestrates, the Boat VM runs Claude Code as the researcher, and the GPU box executes jobs. They talk only through files in the VM and one SSH command.

```
API                                  Boat VM (forked from the base snapshot)        Verda GPU box
approve ─▶ hold credits              /work/plan.json, /work/BRIEF.md (in)
        ─▶ fork VM, upload files     /work/templates/ (train + eval, known good)
        ─▶ start run.sh (detached) ▶ claude -p → agent.jsonl (stream-json)
                                       ph event … → events.jsonl
                                       ph gpu <exp> -- cmd ──tar over ssh──▶ forced command run-job:
                                         heartbeat every 30 s                lock, timeout, docker run
poller every 3 s ◀── tail both logs from stored byte offsets               streams output, returns outputs
on done ─▶ validate results ─▶ settle ─▶ stop VM ─▶ create Keenable Monitor
```

| Piece | Path | Does |
|---|---|---|
| Launcher | `api/app/runs/launcher.py` | Forks the base VM (`ttlSeconds` 3600 as a backstop), uploads `plan.json`, `BRIEF.md` and the templates as base64 through Boat's command API, sets env, starts `run.sh` as a detached command |
| Poller | `api/app/runs/poller.py` | Tails `agent.jsonl` and `events.jsonl` from byte offsets kept in the run row, reading only up to the last newline. Assigns `seq` as the line number. Folds events into the run's experiments. Finishes the run on `done` |
| `run.sh` | `harness/run.sh` | Runs `claude -p "$(cat BRIEF.md)" --output-format stream-json --verbose` with a fixed model and a turn cap, as a non-root user, then always appends `done` with the exit code. A run cannot end silently |
| `BRIEF.md` | `harness/BRIEF.md` | The researcher's instructions: the plan, the file contract, copy the templates and change named fields only, use `ph gpu` for every GPU job, write `results.json` and `report.md` before finishing |
| `ph` | `harness/ph` | Stdlib Python. `ph event` appends one line under a file lock. `ph gpu` tars `/work/exp/<id>`, runs it remotely under `timeout <remaining budget>`, appends a heartbeat with GPU seconds so far every 30 seconds, fetches outputs and adds the job's wall time to `/work/.gpu_used`. It refuses a job when no budget is left |
| `run-job` | `infra/gpu/run-job` | The GPU box's SSH forced command: the VM's key can run `run` or `fetch` and nothing else. Takes a lock so jobs queue, runs the training image with the model and dataset cache mounted |
| Base VM | built by infra | Claude Code, `ph`, the GPU SSH key and a non-root user, saved as a Boat snapshot. Without a snapshot, `harness/bootstrap.sh` does the same setup at launch |

Files the agent writes:

- `/work/events.jsonl`: one JSON object per line with `ts`, `type` (`step`, `experiment`, `metric`, `heartbeat`, `error` or `done`) and `message`, plus `experiment_id`, `status`, `name`, `value` and `gpu_seconds` where they apply. Written only through `ph`.
- `/work/results.json`: per experiment its status, metrics with baselines and GPU seconds; per hypothesis its verdict and evidence; next directions.
- `/work/report.md`: the write-up, citing sources as `[S3]`.

`agent.jsonl` becomes the live agent log on the page. `events.jsonl` drives the experiment cards, the GPU-minute counter and the credits.

Limits: a run that passes 25 minutes of wall-clock time is failed by the API, settled on actual GPU use, and its VM stopped. A run with no event for 5 minutes is flagged stalled; GPU heartbeats keep a healthy job from tripping it. The VM receives the Anthropic key, its run's env and the GPU SSH key; the Keenable key stays in the API.

`run.sh` starts as a Boat detached command (`POST /sandboxes/{id}/commands` with `detached: true`). Claude Code's stream-json is verbose, and Boat caps command output streaming at 8 MiB per waiting stream and 10 MiB an hour compressed, so `run.sh` filters the stream before writing `agent.jsonl`: assistant text, and tool calls with their inputs cut to 500 characters. Tool results are dropped.

Harness choices considered: `boat prompt` also runs Claude Code and streams NDJSON from `GET /sandboxes/{id}/events/stream`, but it sends no event when the prompt finishes and its detached mode is undocumented, so it cannot guarantee the `done` line; `run.sh` can. pi (`@earendil-works/pi-coding-agent`, MIT) can run against Verda Inference through a custom provider in `models.json` and has a JSON RPC mode, so it is the drop-in alternative behind `run.sh` if there is time to compare it; `boat prompt` cannot point at a custom endpoint. Quadrillion's harness is not open source.

Optional, after the path works: the run page embeds the VM's live desktop in an iframe. `POST /sandboxes/{id}/desktop` returns a URL with a token that must be opened within 10 minutes, served by `GET /api/projects/{id}/desktop`.

Known shortcut: `ph` enforces the budget inside the VM, so an agent that hand-crafts an SSH call could run extra jobs; the forced command keeps it from getting a shell. Upgrade path: a budget token signed with HMAC that `run-job` verifies.

The demo model and dataset are downloaded to the GPU box's cache in advance, so download time is never billed as GPU minutes.

## Repos and stack

Two repos in the `ns27-aaa1v` org, both public by 17:30. The API contract is the only thing they share.

### `postharmonic` (this repo): API, harness and infra

| Part | Stack |
|---|---|
| `api/` | Python 3.13 with uv; FastAPI and uvicorn; SQLAlchemy 2 with psycopg 3 on Postgres 16; pydantic-settings; Pydantic AI with its OpenAI-compatible provider pointed at Verda Inference; `keenable` SDK; `boat-sdk`; `verda` SDK; httpx for CREEM's REST API (CREEM has no Python SDK). pytest, ruff. |
| `harness/` | `run.sh`, `BRIEF.md`, `ph`, `bootstrap.sh`, and `templates/` with the known-good training and eval scripts. |
| `infra/` | `compose.yaml` (Postgres, API, Caddy), the API's multi-stage Dockerfile, setup scripts for the Verda CPU host and the GPU box, and `gpu/run-job`. |
| Root | `justfile`; `openapi.json`, regenerated by `just openapi` and committed. |

The API skeleton, compose file and justfile are added as fresh commits today, adapted from the team's pre-event starter kit, and the README credits the kit. The team asks an organiser to confirm this is within the rules; if not, the same files are rewritten in place.

Hosting: Caddy gets HTTPS from an IP-based hostname (such as sslip.io) unless the team has a domain by 12:30. The web build reaches the host by `pnpm build` locally and copying `dist/` into Caddy's web root.

### `postharmonic-web`: the web app

React 19, Vite 8, TypeScript 6, TanStack Router and TanStack Query, Tailwind 4, the React Compiler, Biome, pnpm. The API client is generated with `@hey-api/openapi-ts` from `postharmonic`'s `openapi.json`. In development Vite proxies `/api` to the API. `report.md` is rendered without raw HTML.

Component sources, all checked against a public repo:

| Source | Use | Licence note |
|---|---|---|
| shadcn/ui on Base UI | Primitives (button, dialog, table, tabs, command, toasts), vendored | MIT |
| Beautiful UI | Agent surfaces: the run log, step and tool-call rows | MIT |
| Panelo UI | Data surfaces: metrics, charts, the credits ledger | Free tier MIT |
| libraries.dev | At most one signature effect per screen | MIT packages |
| 21st.dev | Catalogue for single standout pieces | Per component; install only `mit` ones; needs an API key |
| React Bits | Not used | MIT with Commons Clause, which forbids redistributing the components, and the repo must be public |
| lucide-react, Inter, JetBrains Mono, sonner, cmdk | Icons, type, toasts, command menu | Open licences |

## Lanes

| Lane | Owner | Owns |
|---|---|---|
| Web | Abhinav | `postharmonic-web`: every screen in the path above, the credits page and checkout return, all states. Builds against the fixtures. |
| Infra | Ashutosh | `postharmonic/infra`: CPU host with compose, Caddy and HTTPS; GPU box with the training image, model cache and forced-command key; the Boat base snapshot; the CREEM sandbox store, products and webhook; the Verda write-up and Discord post. |
| Harness and API | the team lead, with Claude | `postharmonic/api` and `postharmonic/harness`: response models and fixtures first, then map, plan, approve, ledger, run launcher and poller, settle, monitors, webhooks, `BRIEF.md`, `ph`, `run.sh`, the demo research question. |

## Spikes (start now, 30 minutes each)

Each spike's script is kept as that integration's smoke test.

Harness and API lane:
0. DBOS inside the FastAPI app: an async workflow with two steps and a `sleep_async`, killed mid-sleep and resumed on restart. No end-to-end async example exists in DBOS's docs, so this goes first and takes 20 minutes at most; if it fails, background work falls back to asyncio tasks with the same idempotent steps.
1. CREEM test mode: checkout, webhook, then credits grant, consume and balance for the demo customer. Decides whether the ledger mirrors CREEM or stays local.
2. Boat: fork a VM, upload a file through the command API, run `claude -p` detached as a non-root user, read a file from a byte offset.
3. Verda Inference and Keenable: a structured plan from Kimi at low reasoning effort, and 8 concurrent fetches with `content.prompt`, both timed.
4. Keenable Monitors: create, trigger, read results, trigger again inside 10 minutes; check whether a fresh monitor reports anything.

Infra lane:
1. Confirm the Verda code pays for GPU and CPU instances. Older notes say coupons cover storage, serverless and inference, and a zero balance deletes volumes.
2. H100 up from a CUDA 13 Docker image with a 200 GB OS volume; start the `halo:hopper-1.3.0` pull (14.6 GB) at once; Halo smoke SFT by 12:30, or switch to the PEFT script. The commands are in `docs/research/2026-12-03-halo-runbook.md`.
3. SSH from a Boat VM to the GPU box.
4. Hostname and HTTPS on the CPU host.

## Checkpoints

| Time | Done means |
|---|---|
| 11:45 | Both repos have their setup; the API serves fixtures and `openapi.json`; the web app renders them |
| 12:30 | Every spike above has an answer; the demo question is fixed and its experiment timed by hand under 10 minutes |
| 14:30 | The whole path runs end to end once, through real services |
| As soon as the path works | Golden runs start, several, the best kept |
| 16:30 | Feature freeze; record the video; README credits and the Verda write-up |
| 17:30 | Secret scan, repos public, video on YouTube, submission sent |

## Demo

Opening line: "postharmonic lets anyone run frontier ML research autonomously: ask a question, approve a plan, and pay only for what the run actually used."

Live, in this order: ask a new question while talking, so the map and plan are ready when shown. Approve on an account that is short of credits; the 402 opens the pack checkout, the test card pays, and the run starts with the VM booting. Then open the finished golden project and say when it ran and how long it took: findings, the chart, the report, the ledger with the CREEM charge and the released hold, and a monitor hit with its follow-up. Rehearse the checkout leg under 20 seconds; if it will not go that fast, show the ledger's CREEM references live and keep checkout in the video.

The golden project must be a real run of the real path, never repaired by hand. Its monitor hit is stored before the pitch.

A 60-second fallback recording of the full path exists before 17:00 in case the venue network fails.

## Errors and limits

- Every external call has a timeout. A failure moves the project to `failed` with the service and message shown.
- Both webhook handlers read the raw body, verify with `hmac.compare_digest` (Keenable: its `verify_webhook` helper, which also checks the 5-minute window) and deduplicate on the event id.
- Model output and agent output are untrusted input. The plan and `results.json` are validated against Pydantic models. An invalid plan is regenerated once, then the project fails; an invalid `results.json` fails the run and the page shows the raw report.
- Credits are granted only from the server-side pack table, never from checkout metadata.

## Security

- Caddy basic auth protects everything except `/api/webhooks/*`, because the host and the repos are public.
- The Anthropic key is created for the event with a spend limit and rotated afterwards. The GPU SSH key pair is made today and reaches only the forced command; the GPU box holds no other secrets.
- Docker access on the GPU box amounts to root for the agent's jobs. Accepted for one demo account, and stated in the README.
- Both repos get a secret scan before they go public.

## Testing

- Unit: ledger arithmetic (hold, charge, release, rounding, failed-run charge), both webhook signature checks, plan and results validation, `ph event` output and budget refusal.
- The spike scripts are the smoke tests for each integration.
- The end-to-end path is checked by running it, at 14:30 and again before recording.

## Cut order

If time runs short, cut in this order:

1. Halo, if its smoke job is not green by 12:30.
2. The Keenable webhook; Watch reads monitor results after a trigger instead.
3. CREEM-side credits; the ledger stays local and CREEM keeps checkout.
4. Follow-up projects; hits are listed without the button.
5. Every component source except shadcn/ui and one other.

Never cut: checkout to grant to gated run to settled ledger, the sourced map, and one real GPU run produced by the real path.

## Out of scope

- The Boat challenge. It is judged only on technical novelty with measured baselines, and this product's novelty is in the product. If the path is done by 15:30, forking the VM per hypothesis and timing it against a sequential run would be the entry.
- Accounts, teams, sharing, multiple GPU boxes, queueing beyond the job lock, Keenable SELECT and MCP, mobile layout.
