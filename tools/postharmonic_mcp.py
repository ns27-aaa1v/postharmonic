# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=2.3,<3", "httpx>=0.28"]
# ///
"""postharmonic as MCP tools: ask, read the map and plan, approve, follow the run, read findings.

Talks to a deployed postharmonic over its web API. Settings come from the environment:
POSTHARMONIC_URL (https://<host>), POSTHARMONIC_USER and POSTHARMONIC_PASSWORD (the site's
basic auth). Add it to Claude Code with:

  claude mcp add postharmonic -e POSTHARMONIC_URL=... -e POSTHARMONIC_USER=judge \\
    -e POSTHARMONIC_PASSWORD=... -- uv run --script tools/postharmonic_mcp.py
"""

import asyncio
import os
import time

import httpx
from mcp.server.mcpserver import MCPServer

# The SDK hides any other exception's message behind "Error executing tool".
from mcp.server.mcpserver.exceptions import ToolError

server = MCPServer(
    "postharmonic",
    instructions=(
        "postharmonic runs ML research: research() maps papers and writes a priced plan; "
        "approve() starts a run where an agent trains models on a GPU; wait_for_run() follows "
        "it; findings() returns verdicts with the jobs and metrics behind every number. "
        "Approving spends credits: show the user the plan and price and ask before approving."
    ),
)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=os.environ["POSTHARMONIC_URL"].rstrip("/") + "/api",
        auth=(os.environ.get("POSTHARMONIC_USER", ""), os.environ.get("POSTHARMONIC_PASSWORD", "")),
        timeout=60,
    )


async def _request(
    method: str, path: str, ok: tuple[int, ...] = (), timeout: float = 60, **kw
) -> httpx.Response:
    """Retries through a deploy's restart (Caddy answers 502 for ~10 s); otherwise raises with
    the status and body, so the tool error says what went wrong."""
    async with _client() as c:
        for attempt in range(5):
            try:
                r = await c.request(method, path, timeout=timeout, **kw)
            except httpx.TransportError as e:
                if attempt == 4:
                    raise ToolError(f"{method} {path}: cannot reach postharmonic ({e})") from e
            else:
                if r.status_code not in (502, 503, 504) or attempt == 4:
                    break
            await asyncio.sleep(3)
    if r.is_error and r.status_code not in ok:
        raise ToolError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r


async def _get(path: str, **params) -> dict | list:
    return (await _request("GET", path, params=params or None)).json()


def _project_md(p: dict) -> str:
    out = [f"# {p['question']}", f"id `{p['id']}` · status **{p['status']}**"]
    if p.get("failure"):
        f = p["failure"]
        out.append(f"Failed at {f['stage']} ({f['service']}): {f['message']}")
    if p.get("sources"):
        out.append("\n## Sources (map)")
        for s in p["sources"]:
            quote = "quote verified" if s.get("quote_verified") else "quote NOT found in text"
            out.append(
                f"- [{s['id']}] {s['title']} — {s.get('read_depth', '?')} text, "
                f"{s.get('chars', 0):,} chars, {quote}, relevance {s.get('relevance')}\n"
                f"  claim: {s['claim']}\n  {s['url']}"
            )
    plan = p.get("plan")
    if plan:
        out.append(f"\n## Plan\nIntent: {plan.get('intent', '')}")
        out += [f"- {h['id']}: {h['text']}" for h in plan["hypotheses"]]
        out += [
            f"- {e['id']} (tests {e['hypothesis_id']}): {e['title']} — measures "
            f"{e['measures']}, ~{e['est_gpu_minutes']} GPU-min"
            for e in plan["experiments"]
        ]
        lim = plan.get("limits") or {}
        out.append(
            f"Price: about {plan['est_credits']} credits, {plan['reserve_credits']} held at "
            f"approval; GPU budget {lim.get('gpu_budget_seconds')} s."
        )
    run = p.get("run")
    if run:
        out.append(
            f"\n## Run\n{run['status']}{' (stalled)' if run.get('stalled') else ''}: "
            f"{run['gpu_seconds']:.0f} of {run['gpu_budget_seconds']} GPU-s, "
            f"{run['credits_reserved']} credits held, charged {run.get('credits_charged')}"
        )
        for x in run.get("experiments", []):
            ms = ", ".join(f"{m['name']} {m['value']} vs {m.get('baseline')}" for m in x["metrics"])
            out.append(f"- {x['id']}: {x['status']}, {x['gpu_seconds']:.0f} GPU-s. {ms}")
    f = p.get("findings")
    if f:
        out.append("\n## Verdicts")
        out += [f"- {h['id']} **{h['verdict']}**: {h['evidence']}" for h in f["hypotheses"]]
    w = p.get("watch") or {}
    if w.get("status") and w["status"] != "off":
        out.append(f"\n## Watch ({w['status']}, {len(w.get('hits', []))} hits)")
        out += [
            f"- `{h['id']}` [{h.get('found_by', 'monitor')}] {h['title']} — {h['relevance_note']}"
            for h in w.get("hits", [])
        ]
    return "\n".join(out)


def _event_line(e: dict) -> str:
    m = (e.get("message") or "").replace("\n", " ")
    return f"{e['seq']:>5} {e['source']:<5} {e['type']:<10} {m[:300]}"


@server.tool()
async def list_projects() -> str:
    """List research projects, newest first, with their status."""
    rows = await _get("/projects")
    return (
        "\n".join(f"- `{p['id']}` {p['status']}: {p['question']}" for p in rows) or "No projects."
    )


@server.tool()
async def research(question: str, wait_for_plan: bool = True) -> str:
    """Start a research project: postharmonic searches and reads papers, then writes a priced plan.

    With wait_for_plan (default) this waits up to about 3 minutes for the map and plan.
    """
    p = (await _request("POST", "/projects", json={"question": question})).json()
    deadline = time.monotonic() + 180
    while wait_for_plan and p["status"] in ("mapping", "planning") and time.monotonic() < deadline:
        await asyncio.sleep(4)
        p = await _get(f"/projects/{p['id']}")
    return _project_md(p)


@server.tool()
async def get_project(project_id: str) -> str:
    """A project's sources, plan, run state, verdicts and watch hits."""
    return _project_md(await _get(f"/projects/{project_id}"))


@server.tool()
async def approve(project_id: str) -> str:
    """Approve a planned project's plan: holds its credits and starts the run. Spends credits."""
    r = await _request("POST", f"/projects/{project_id}/approve", ok=(402,))
    if r.status_code == 402:
        s = r.json()
        return (
            f"Not enough credits: {s['required']} needed, {s['available']} available "
            f"(short {s['shortfall']}). Suggested pack: {s['suggested_pack']}."
        )
    return _project_md(r.json())


@server.tool()
async def run_events(project_id: str, after: int = 0, include_agent: bool = True) -> str:
    """The run's event log after a cursor: jobs, metrics, heartbeats and the agent's messages.

    Returns lines and the cursor to pass as `after` next time.
    """
    events = await _get(f"/projects/{project_id}/events", after=after)
    if not include_agent:
        events = [e for e in events if e["source"] == "run"]
    if not events:
        return f"No new events after {after}."
    return "\n".join(_event_line(e) for e in events) + f"\n\nnext cursor: {events[-1]['seq']}"


@server.tool()
async def wait_for_run(project_id: str, after: int = 0, max_wait_s: int = 300) -> str:
    """Follow a run until it ends or max_wait_s passes (at most 540), returning what happened.

    Reports jobs, metrics, errors and the agent's messages, not heartbeats.
    """
    deadline = time.monotonic() + min(max(max_wait_s, 10), 540)
    lines: list[str] = []
    while True:
        events = await _get(f"/projects/{project_id}/events", after=after)
        for e in events:
            after = e["seq"]
            if e["type"] != "heartbeat" and not (e["source"] == "agent" and e["type"] == "tool"):
                lines.append(_event_line(e))
        p = await _get(f"/projects/{project_id}")
        ended = p["status"] in ("done", "failed")
        if ended or time.monotonic() > deadline:
            break
        await asyncio.sleep(10)
    run = p.get("run") or {}
    head = (
        f"Project {p['status']}; run {run.get('status')}, {run.get('gpu_seconds', 0):.0f} GPU-s, "
        f"charged {run.get('credits_charged')}."
        + ("" if ended else f" Still going: call again with after={after}.")
    )
    return head + "\n\n" + ("\n".join(lines[-80:]) or "No new events.") + f"\n\ncursor: {after}"


@server.tool()
async def findings(project_id: str) -> str:
    """A finished run's report, verdicts, and the provenance of every metric."""
    p = await _get(f"/projects/{project_id}")
    f = p.get("findings")
    if not f:
        return f"No findings yet; the project is {p['status']}."
    prov = f.get("provenance") or {}
    jobs = {j["job_id"]: j for j in prov.get("jobs", [])}
    out = [f["report_md"], "\n## Provenance"]
    for m in prov.get("metrics", []):
        j = jobs.get(m.get("job_id") or "", {})
        out.append(
            f"- {m.get('id')} = {m['value']} (baseline {m.get('baseline')}) from job "
            f"{m.get('job_id')}: `{j.get('command', '?')[:160]}` exit {j.get('exit_code')}, "
            f"{j.get('gpu_seconds', 0):.0f} GPU-s"
        )
    out.append("\n## Next directions")
    out += [f"- {d}" for d in f.get("next_directions", [])]
    return "\n".join(out)


@server.tool()
async def credits() -> str:
    """Credit balance, holds, and the packs on sale."""
    c = await _get("/credits")
    packs = ", ".join(
        f"{p['id']} ({p['credits']} for €{p['price_cents'] / 100:.2f})" for p in c["packs"]
    )
    return f"Balance {c['balance']}, held {c['held']}, available {c['available']}. Packs: {packs}."


@server.tool()
async def check_watch(project_id: str) -> str:
    """Check a finished project's watch for new papers on its topic now."""
    r = await _request("POST", f"/projects/{project_id}/watch/check", timeout=90)
    return _project_md(r.json())


@server.tool()
async def follow_up(hit_id: str) -> str:
    """Start a follow-up project from a watch hit (maps and plans it; approve separately)."""
    r = await _request("POST", f"/watch-hits/{hit_id}/follow-up")
    return _project_md(r.json())


if __name__ == "__main__":
    server.run()
