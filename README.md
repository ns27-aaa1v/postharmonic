# postharmonic

Autonomous ML research as a product. You ask a research question. postharmonic reads the papers that answer it, proposes a priced plan of experiments, and once you approve and pay, an agent runs those experiments on real machines, GPU post-training included. You get verdicts that cite the measured numbers and the papers they rest on, and a watch that flags new papers on the topic afterwards.

Built at NS27 Arctic Express on 3 December 2026. The web app lives in [postharmonic-web](https://github.com/ns27-aaa1v/postharmonic-web).

## What happens to a question

```mermaid
flowchart LR
  Q[Question] --> M[Map<br/>Keenable search + full-text fetch]
  M --> P[Plan<br/>Verda Inference]
  P --> A{Approve<br/>CREEM credits}
  A --> R[Run<br/>Boat VM + Claude Code]
  R -->|ph gpu| G[Verda H100<br/>Halo LoRA SFT]
  R --> F[Findings<br/>verdicts + provenance]
  F --> W[Watch<br/>Keenable Monitor]
  W -->|new paper| Q
```

1. **Map.** A cheap model writes three search queries. Keenable search finds papers, and Keenable fetch reads each one in full: arXiv abstract links are rewritten to the HTML paper, then the PDF. Each source records the text's size, hash, the section headings found and a read depth, `full` or `abstract`. The extracted quote is string-matched against the stored text, and a quote that isn't found is flagged on the page. Sources are scored for relevance to the question and weak ones are dropped.
2. **Plan.** DeepSeek on Verda Inference writes the intent, one to three hypotheses that may cite only mapped sources, and experiments that may measure only what the GPU box reports. The plan carries its price and the run's limits.
3. **Approve.** Credits are bought as CREEM packs. Approving holds the plan's reserve; a short balance answers with the exact shortfall and a suggested pack.
4. **Run.** A Boat VM gets the plan, the papers and the `ph` tool, and Claude Code works through the experiments. `ph gpu` ships an experiment's files to a warm Verda H100, runs Halo there and brings the outputs back. Every job is recorded with its command, input and output hashes, and log.
5. **Findings.** The run ends only when `ph finish` accepts the results, and the credits settle on the GPU time actually used, never above the hold.
6. **Watch.** A Keenable Monitor watches the topic every 30 minutes and pushes new papers to a signed webhook. Any new paper can start a follow-up project.

## Agents that cannot talk their way out

A model saying it is done never ends a run. Code does:

- `ph finish` runs nine checks before it accepts results. Every number in the report must trace to a recorded metric, and every metric to the job and output file it came from. Every cited paper must have been opened by the agent, and every quoted passage must appear in that paper's text. Each verdict must cite the metric its plan names.
- The API owns the clock. A run stops at 25 minutes, or after 8 minutes without a new job or metric, and the VM is deleted either way.
- The GPU budget is the remote `timeout` on each job. `ph` refuses a fourth job on one experiment, a command that already failed twice with the same inputs, and more than one experiment the plan did not name.

## How each sponsor is used

| Sponsor | Role |
|---|---|
| Keenable | Search and full-text fetch for the map; Monitors with signed webhooks for the watch; dated search when a new watch has nothing yet |
| CREEM | Credit packs at checkout, a signed webhook that grants them, and a debit of the settled amount per run |
| Verda | Inference for planning and triage; the spot H100 that runs the experiments; the CPU host that serves the product |
| Boat | One VM per run, where Claude Code and `ph` do the work |
| Halo (White Circle) | LoRA SFT on the H100 |

## Use it from Claude

An MCP server lets Claude Code, Claude Desktop or Codex drive the deployed site: ask, approve, follow the run and read the findings from the chat. Install steps are in [tools/README.md](tools/README.md).

## Run it locally

Requires Docker, [uv](https://docs.astral.sh/uv/) and [just](https://just.systems). Copy `api/.env.example` to `api/.env` and fill in the keys it lists, then:

```sh
just api      # Postgres in Docker, then the API on :8000
just test     # API tests
uvx pytest harness infra/gpu
```

`SERVE_FIXTURES=true` serves the web contract from fixtures with no keys at all. Deploying the CPU host is in [infra/README.md](infra/README.md), and the GPU box in [infra/gpu/README.md](infra/gpu/README.md). The contracts between the web app, the API, the VM and the GPU box are in [docs/contracts.md](docs/contracts.md), and the design is in [docs/superpowers/specs/2026-12-03-postharmonic-design.md](docs/superpowers/specs/2026-12-03-postharmonic-design.md).

## Where it is going

The design is moving from one agent post-training an existing model to parallel research tracks that build models from the ground up: several agent sandboxes that coordinate on a board, search the web through Keenable, implement the architecture a paper proposes from the transformer block up or simulate physics in MuJoCo, and train on a GPU pool shared in quarter-GPU slices. Every agent resource is paid through CREEM credits, and the models and datasets runs produce can be sold through CREEM. The research agent is agent-agnostic: the platform's Verda models or the user's own Claude or OpenAI-compatible key. See the design for the full system and what is built so far.

## Security note

Training jobs run in Docker on the GPU box, which amounts to root for those jobs; this is accepted for a single demo account. No service or model key is sent to a Boat VM.

## Credits

APIs and services: [Keenable](https://keenable.ai), [CREEM](https://creem.io), [Boat](https://boat.dev), [Verda](https://verda.com), [Halo](https://github.com/whitecircle/halo) by White Circle, [Claude Code](https://claude.com/claude-code).

Libraries: FastAPI, SQLAlchemy, psycopg, Pydantic, Pydantic AI, DBOS Transact, httpx, the Keenable Python SDK and uvicorn, with Caddy for TLS. The setup is adapted from the team's pre-event starter kit (FastAPI, Postgres compose and justfile; React shell, tokens and vendored shadcn primitives).
