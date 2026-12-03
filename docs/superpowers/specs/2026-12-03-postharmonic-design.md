# postharmonic: design

Date: 3 December 2026. Submission deadline 18:00 today (public repo, 2-minute YouTube video, short description). Event facts are in `docs/research/2026-12-03-event-and-apis.md`.

## What it is

postharmonic lets someone without a lab run frontier ML research autonomously. They ask a research question. The product maps what is already known, with sources, and proposes a plan of experiments with a price. Once they approve the plan, an agent runs the experiments on real machines, including GPU post-training runs. They get findings with numbers and citations. The project then keeps watching the literature and proposes follow-up experiments when relevant new work appears.

It is a connecting product: Keenable, CREEM, Boat, Verda, Halo and Claude Code do the heavy work, and postharmonic is the control plane and the research UX on top.

Target: the main track (Keenable × CREEM), with the Verda challenge alongside. The Boat challenge is not a target; see Out of scope.

## How each sponsor is central

| Service | Role in the product |
|---|---|
| Keenable search + fetch | Builds the frontier map: what is known, with a quote and link per source. The plan cites it. |
| Keenable Monitors | Watches each project's topic after the run and posts new results to our webhook. Each hit can become a follow-up plan. |
| CREEM | Sells credit packs through checkout. A run reserves credits on approval and settles on actual compute used; the unused reserve is refunded. |
| Verda Inference | Runs the planner (Kimi K3.1 Pro) and the cheap calls (DeepSeek V4.1 Flash): query writing, extraction, monitor-hit triage. |
| Verda GPU instance | One warm A100 that runs every GPU experiment, with the Halo image pulled. |
| Verda CPU instance | Hosts the API, web app and Postgres, and gives webhooks a public HTTPS URL. |
| Boat | One VM per run. The agent works there: writes code, runs CPU work, dispatches GPU jobs, writes results. |
| Halo | The training engine for post-training experiments (`halo launch sft ...`) on the GPU box. |
| Claude Code | The agent harness inside the Boat VM, run headless. Chosen over Codex because the team has Anthropic credits and runs Claude Code every day. |

## The one path the demo shows

1. **Ask.** The user types a question, for example whether LoRA rank changes a small model's accuracy on a task.
2. **Map** (seconds). Verda Inference writes 3 search queries. Keenable search returns candidates, and Keenable fetch with `content.prompt` extracts the claim, method and key numbers from the top 8. Sources stream into the page.
3. **Plan** (seconds). The planner turns the map into hypotheses and experiments. Each experiment states its kind (`cpu`, `gpu` or `halo`), what it measures and its estimated GPU minutes. The page shows the price. Mapping and planning are free.
4. **Approve.** If the balance covers the reserve, CREEM credits are reserved and the run starts. If not, the page offers a CREEM checkout for a credit pack.
5. **Run** (minutes). A Boat VM boots, Claude Code follows the brief, and the page shows its live log, an experiment card per experiment, and GPU minutes and credits counting up.
6. **Findings.** A verdict per hypothesis (supported, refuted or inconclusive) with metrics, a chart, the report with citations into the map, and next directions. Credits settle and the refund shows in the ledger.
7. **Watch.** A Keenable Monitor is created on the project's topic. Hits appear with a one-line relevance note and a "Propose follow-up" button, which produces a new plan on the same project.

Every step has a loading, empty and error state.

## Pricing

1 credit = €0.10. Packs through CREEM: 100 credits for €10, 500 credits for €45.

- Map and plan: free, so the user sees the value before paying.
- Run: 10 credits base (VM and agent time) plus 1 credit per GPU minute. One A100 minute costs us about €0.04, so the margin is about 2.5×.
- On approval the reserve is `1.2 × (10 + estimated GPU minutes)`. At the end the charge is `10 + actual GPU minutes`, and the rest is released.
- The `ph gpu` helper refuses a job once the run's GPU minutes would exceed the reserve, so a run cannot spend more than the user approved.

All prices live in one settings block.

## Architecture

```
postharmonic-web  ──poll──▶  api (FastAPI)  ──▶ Postgres
                                 │
       ┌─────────────┬───────────┼──────────────┬────────────────┐
   Keenable       Verda        CREEM           Boat VM ──ssh──▶ Verda GPU box
 search/fetch   Inference    checkout,       Claude Code,       Halo image,
 monitors       planner      credits         ph helper          scripts
     │                          │
     └── webhooks ──▶ api ◀─────┘
```

The web app polls the API every 2 seconds while a project is mapping or running. There is no websocket and no SSE.

There are no user accounts. One demo account owns every project and one CREEM customer.

### Project states

`mapping → planned → running → done`, and any state can go to `failed` with a reason that the page shows. A follow-up adds a new plan and run to the same project.

### API contract

The web lane builds against this list from the start, with mocked responses until the endpoints exist.

| Method and path | Does |
|---|---|
| `POST /api/projects` `{question}` | Creates the project and starts mapping |
| `GET /api/projects` | Lists projects |
| `GET /api/projects/{id}` | Returns question, status, sources, plan, run, findings, watch hits |
| `POST /api/projects/{id}/approve` | Reserves credits and starts the run; 402 when the balance is short |
| `GET /api/projects/{id}/events?after={seq}` | Run log events after a sequence number |
| `POST /api/projects/{id}/watch` | Creates the Keenable Monitor |
| `POST /api/projects/{id}/watch/trigger` | Runs the monitor now (for the demo) |
| `POST /api/watch-hits/{id}/follow-up` | Plans a follow-up from a monitor hit |
| `GET /api/credits` | Balance, reserved, ledger entries |
| `POST /api/credits/checkout` `{pack}` | Returns a CREEM `checkout_url` |
| `POST /api/webhooks/creem` | Verifies `creem-signature`, then grants credits |
| `POST /api/webhooks/keenable` | Verifies the Standard Webhooks signature, then stores the hit |

After each endpoint change, `just openapi` regenerates `openapi.json` and it is pushed; the web repo regenerates its client from it.

### Run contract inside the Boat VM

The API creates the VM, uploads `/work/plan.json` (question, sources with ids, hypotheses, experiments, GPU-minute budget) and `/work/BRIEF.md` (how to work and what to write), and starts Claude Code headless as a detached command. The agent writes three files:

- `/work/events.jsonl`: one JSON object per line with `seq`, `ts`, `type` (`step`, `experiment`, `metric`, `error` or `done`) and `message`, plus `experiment_id`, `status`, `name`, `value` and `gpu_seconds` where they apply. The agent writes these only through `ph event`, so the format holds.
- `/work/results.json`: per experiment its status, metrics, baseline metrics and GPU seconds; per hypothesis its verdict and evidence; and a list of next directions.
- `/work/report.md`: the write-up, citing sources as `[S3]` by map id.

The `ph` helper is one stdlib-only Python script installed in the VM:

- `ph event <type> <message> [--key value ...]` appends an event.
- `ph gpu <experiment_id> -- <command>` syncs `/work/exp/<experiment_id>` to the GPU box, runs the command there (inside the Halo container for `halo` experiments), streams its output, records GPU seconds, and refuses once the budget is spent.

The API reads `events.jsonl` from a byte offset every 3 seconds through Boat's command API. When `results.json` and `report.md` exist and a `done` event has arrived, it stores the findings, settles credits and stops the VM. If no event arrives for 5 minutes, the run is marked stalled on the page; the API does not kill it.

The VM receives the Keenable key, the Anthropic key and an SSH key that reaches only the GPU box. Nothing else.

## Repos and stack

Two repos in the `ns27-aaa1v` org, both public by 17:30. The API contract is the only thing they share.

### `postharmonic` (this repo): API, harness and infra

| Part | Stack |
|---|---|
| `api/` | Python 3.13 with uv; FastAPI and uvicorn; SQLAlchemy 2 with psycopg 3 on Postgres 16; pydantic-settings; Pydantic AI with its OpenAI-compatible provider pointed at Verda Inference; `keenable` SDK; `boat-sdk`; `verda` SDK; httpx for CREEM's REST API (CREEM has no Python SDK). pytest, ruff, pyrefly. |
| `harness/` | `BRIEF.md` template, the `ph` helper (stdlib-only Python), and the VM bootstrap script that installs `ph` and configures Claude Code with Keenable's MCP server. |
| `infra/` | `compose.yaml` (Postgres, API, Caddy for HTTPS and for serving the web build), the API's multi-stage Dockerfile, and setup scripts for the Verda CPU host and the Verda GPU box (Docker, Halo image, SSH key). |
| Root | `justfile`; `openapi.json`, regenerated by `just openapi` after every endpoint change and committed, so the web repo can build its client from it. |

The API, compose file and justfile come from the team's pre-event kit setup, which the rules allow as setup; the kit's eval code stays out.

### `postharmonic-web`: the web app

React 19, Vite 8, TypeScript 6, TanStack Router and TanStack Query, Tailwind 4, the React Compiler, Biome, pnpm. The API client is generated with `@hey-api/openapi-ts` from `postharmonic`'s `openapi.json`. In development Vite proxies `/api` to the API; on the Verda host Caddy serves the build and the API from one origin, so there is no CORS setup.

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
| Web | Abhinav | `postharmonic-web`: every screen in the path above, the credits page and checkout return, all states. Builds against the API contract with mocks until endpoints exist. |
| Infra | Ashutosh | `postharmonic/infra`: Verda CPU host with compose and HTTPS for webhooks, Verda GPU box with the Halo image and the SSH key, Boat account and base VM setup, CREEM sandbox store, products and webhook, the Verda write-up and Discord post. |
| Harness and API | the team lead, with Claude | `postharmonic/api` and `postharmonic/harness`: projects, map, plan, approve, run orchestration and polling, settle, monitors, webhooks, `BRIEF.md`, `ph`, the demo research question. |

## Checkpoints

| Time | Done means |
|---|---|
| 11:30 | Both repos exist with the kit setup; the API serves `openapi.json` with mocked endpoints; the web app runs against it |
| 12:30 | Each sponsor call works once from the API or a script: Keenable search and fetch, Verda Inference, CREEM checkout in test mode, Boat VM runs `claude -p`, GPU box runs a Halo smoke job |
| 14:30 | The whole path runs end to end once, however ugly |
| 15:30 | The demo project's real run is started; UI polish and states |
| 16:30 | Feature freeze; record the video; README credits and the Verda write-up |
| 17:30 | Repo public, video on YouTube, submission sent |

The demo research question is fixed by 12:30. Its GPU experiment must finish in under 10 minutes on one A100, so it uses a model under 1B parameters and a small dataset.

## Demo

Opening line: "postharmonic lets anyone run frontier ML research autonomously: ask a question, approve a plan, and pay only for the GPU minutes it actually used."

Live: ask a new question, and the map and plan appear in seconds; approve, and credits are reserved and the VM boots. Then switch to the finished demo project: findings, the chart, the report, the settled credits with the refund, and a monitor hit with a proposed follow-up.

A 60-second fallback recording of the full path exists before 17:00 in case the venue network fails.

## Errors and limits

- Every external call has a timeout. A failure moves the project to `failed` with the service name and message shown.
- Both webhooks verify signatures on the raw body before parsing and deduplicate on the event id.
- Every CREEM credit grant, reserve and settle carries an idempotency key made once per operation (the checkout id, or the run id plus `reserve` or `settle`), so a retried call cannot charge twice.
- Model output and agent output are untrusted input. The plan, and the VM's `results.json`, are validated against Pydantic models. An invalid plan is regenerated once and then fails the project; an invalid `results.json` fails the run and shows the raw report.
- The GPU budget is enforced by `ph gpu`, not by the agent's judgement.
- Run polling restarts on API startup for every project in `running`, because the run's state lives in the VM.

## Testing

- Unit: credit reserve, settle and refund arithmetic; both webhook signature checks; plan JSON validation; `ph event` output.
- One smoke test per sponsor client, skipped without its key.
- The end-to-end path is checked by running it, at the 14:30 checkpoint and again before recording.

## Out of scope

- The Boat challenge. It is judged only on technical novelty with measured baselines, and this product's novelty is in the product. If time is left after 15:30, forking the VM per hypothesis and timing it against a sequential run would be the entry.
- Accounts, teams, sharing, multiple GPU boxes, queueing, Keenable SELECT, mobile layout.
