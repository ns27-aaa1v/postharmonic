# postharmonic from Claude (MCP server)

`postharmonic_mcp.py` lets Claude Code, Claude Desktop, Codex or any other MCP client use a deployed postharmonic. You ask a question, read the map and the priced plan, approve it, follow the run, and read the findings, all from the chat. The server calls the site's web API, and nothing runs on your machine except the script.

## What you need

- [uv](https://docs.astral.sh/uv/). The script declares its own dependencies (`mcp`, `httpx`), so there is nothing else to install.
- A clone of this repo.
- The site's address and login:

| Setting | Value |
|---|---|
| `POSTHARMONIC_URL` | `https://135-181-63-168.sslip.io` (the hackathon deployment) |
| `POSTHARMONIC_USER` | the site's basic-auth user |
| `POSTHARMONIC_PASSWORD` | the site's basic-auth password |

Judges get the login with the submission. Everyone else should ask the team.

## Claude Code

From the repo root:

```sh
claude mcp add postharmonic --scope user \
  -e POSTHARMONIC_URL=https://135-181-63-168.sslip.io \
  -e POSTHARMONIC_USER=<user> \
  -e POSTHARMONIC_PASSWORD=<password> \
  -- uv run --script "$PWD/tools/postharmonic_mcp.py"
```

Check it with `claude mcp list`, which should show `postharmonic: ... Connected`. Inside a session, `/mcp` lists its tools and reconnects it after the script changes.

## Claude Desktop

Add this to `claude_desktop_config.json` (Settings → Developer → Edit Config), then restart the app. Claude Desktop does not read your shell's `PATH`, so give the full path to `uv` (from `which uv`) and to the script:

```json
{
  "mcpServers": {
    "postharmonic": {
      "command": "/full/path/to/uv",
      "args": ["run", "--script", "/full/path/to/postharmonic/tools/postharmonic_mcp.py"],
      "env": {
        "POSTHARMONIC_URL": "https://135-181-63-168.sslip.io",
        "POSTHARMONIC_USER": "<user>",
        "POSTHARMONIC_PASSWORD": "<password>"
      }
    }
  }
}
```

## Codex

In `~/.codex/config.toml`:

```toml
[mcp_servers.postharmonic]
command = "uv"
args = ["run", "--script", "/full/path/to/postharmonic/tools/postharmonic_mcp.py"]
env = { POSTHARMONIC_URL = "https://135-181-63-168.sslip.io", POSTHARMONIC_USER = "<user>", POSTHARMONIC_PASSWORD = "<password>" }
```

## Tools

| Tool | Does |
|---|---|
| `research(question)` | Starts a project, then waits up to 3 minutes for the map and the priced plan |
| `get_project(project_id)` | Sources, plan, run state, verdicts and watch hits |
| `list_projects()` | Every project, newest first |
| `approve(project_id)` | Holds the plan's credits and starts the run. **This spends credits**: the server tells Claude to show you the plan and price and ask first |
| `watch_command(project_id)` | A shell command that follows the run without blocking the chat. In Claude Code, Claude runs it with the Monitor tool and gets one notification per job, metric and error |
| `wait_for_run(project_id)` | Follows the run inside the tool call, for clients without a monitor. Returns after 2 minutes with a cursor to continue |
| `run_events(project_id, after)` | The raw event log after a cursor |
| `findings(project_id)` | The report, verdicts, where every number came from (job, command, exit code, GPU time) and links to any videos the run rendered |
| `credits()` | Balance, holds and the packs on sale |
| `check_watch(project_id)` | Looks for new papers on a finished project's topic |
| `follow_up(hit_id)` | Starts a follow-up project from a watch hit |

A first session can be as short as: "Use postharmonic to find out whether LoRA rank matters for Qwen3-0.6B on AG News. Show me the plan before approving, then watch the run."

## When something goes wrong

- **`-> 401`** in a tool error means the user or password is wrong.
- **`cannot reach postharmonic`** means the site is down or unreachable from your network. The server retries for about 12 seconds first, which covers a redeploy.
- **Not enough credits.** `approve` says so and stops. Credits are bought by a person on the site; Claude will not retry until you say you have.
- **`watch_command` without the server's environment.** It writes the site settings to `~/.cache/postharmonic/env` (readable only by you), so the shell command it returns works without them.
