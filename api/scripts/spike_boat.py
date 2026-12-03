"""Boat API spike: run `python scripts/spike_boat.py` from api/. Prints timings and response shapes, never keys."""
import base64
import json
import os
import time
from pathlib import Path

import httpx

env = {}
for line in (Path(__file__).parent.parent / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip("'\"")
BOAT, ANT = env["BOAT_API_KEY"], env["ANTHROPIC_API_KEY"]
c = httpx.Client(base_url="https://boat.dev/api/v1", headers={"Authorization": f"Bearer {BOAT}"}, timeout=120)
made: list[str] = []


def call(method, path, **kw):
    t = time.time()
    r = c.request(method, path, **kw)
    try:
        body = r.json()
    except Exception:
        body = r.text
    print(f"{method} {path} -> {r.status_code} {time.time()-t:.1f}s")
    return r.status_code, body


def sh(sid, cmd, **kw):
    st, b = call("POST", f"/sandboxes/{sid}/commands", json={"command": cmd, "timeoutSeconds": 120, **kw})
    if isinstance(b, dict):
        print({k: (v if k not in ("stdout", "stderr") else v[:1500]) for k, v in b.items()})
    return b


def show(label, b):
    s = json.dumps(b)
    for k in (BOAT, ANT):
        s = s.replace(k, "***")
    print(label, s[:1500])


try:
    t0 = time.time()
    st, b = call("POST", "/sandboxes", json={"ttlSeconds": 3600, "labels": {"spike": "1"}})
    show("create", b)
    sid = b["sandbox"]["id"]
    made.append(sid)
    while True:
        st, b = call("GET", f"/sandboxes/{sid}")
        if b["sandbox"]["state"] in ("ready", "idle", "running"):
            break
        time.sleep(2)
    print(f"READY after {time.time()-t0:.1f}s state={b['sandbox']['state']}")
    show("sandbox", b["sandbox"])

    sh(sid, "id; whoami; pwd; uname -a; which claude python3 ssh tar sudo; claude --version")
    sh(sid, "id; whoami", user="root")

    setup = (
        "id ph >/dev/null 2>&1 || useradd -m -d /home/ph -s /bin/bash ph; mkdir -p /work; chown ph:ph /work; "
        "sudo -u ph -H bash -lc 'whoami; which claude; claude --version'"
    )
    sh(sid, setup, user="root")

    data = base64.b64encode((("x" * 63 + "\n") * 32).encode()).decode()
    sh(sid, f"printf %s {data} | base64 -d > /work/x; wc -c /work/x; chown ph /work/x", user="root")
    big = base64.b64encode(os.urandom(300_000)).decode()
    st, b = call("POST", f"/sandboxes/{sid}/commands", json={"command": f"printf %s {big} | base64 -d | wc -c", "user": "root"})
    show("400KB-cmd", b if st != 200 else {k: v for k, v in b.items() if k in ("stdout", "exitCode")})
    st, b = call("POST", f"/sandboxes/{sid}/commands", json={"command": "wc -c; chown ph /work", "stdin": base64.b64encode(os.urandom(300_000)).decode(), "user": "root"})
    show("stdin-upload", {k: v for k, v in b.items() if k in ("stdout", "exitCode")} if st == 200 else b)

    cmd = (
        'cd /work && claude -p "Reply with the word ready and nothing else." --output-format stream-json --verbose '
        "--dangerously-skip-permissions --max-turns 2 > /work/agent.raw.jsonl 2>/work/agent.err"
    )
    st, b = call(
        "POST", f"/sandboxes/{sid}/commands",
        json={"command": f"sudo -u ph -H --preserve-env=ANTHROPIC_API_KEY bash -lc '{cmd}'", "user": "root", "detached": True, "env": {"ANTHROPIC_API_KEY": ANT}},
    )
    show("detached", b)
    pid = b["processId"]
    t = time.time()
    while True:
        st, s = call("GET", f"/sandboxes/{sid}/commands/{pid}")
        if not s["running"] or time.time() - t > 120:
            break
        time.sleep(3)
    show("status", {k: (v[:300] if isinstance(v, str) else v) for k, v in s.items()})
    off = 0
    out = sh(sid, f"tail -c +{off+1} /work/agent.raw.jsonl", user="root")
    types = []
    for ln in out["stdout"].splitlines():
        try:
            j = json.loads(ln)
            types.append((j.get("type"), j.get("subtype")))
            if j.get("type") == "result":
                print("RESULT keys", sorted(j), "cost", j.get("total_cost_usd"), "result", j.get("result"))
        except Exception:
            pass
    print("line types", types)
    sh(sid, "cat /work/agent.err | head -c 500", user="root")
    st, b = call("GET", f"/sandboxes/{sid}/files", params={"path": "/work/agent.raw.jsonl"})
    show("files-api", b if st != 200 else {k: (v[:100] if isinstance(v, str) else v) for k, v in b.items()})

    sh(sid, "timeout 5 bash -c '</dev/tcp/1.1.1.1/443' && echo ipv4-ok || echo ipv4-fail")

    st, b = call("POST", f"/sandboxes/{sid}/desktop", params={"vnc": 1})
    show("desktop", {k: ("<redacted>" if k == "desktopUrl" else v) for k, v in b.items()} if isinstance(b, dict) else b)

    st, b = call("GET", f"/sandboxes/{sid}/snapshots/latest")
    show("snap-latest", b)
    st, b = call("POST", f"/sandboxes/{sid}/fork", json={"ttlSeconds": 600, "labels": {"spike": "fork"}})
    show("fork", b)
    if st < 300:
        fid = b["id"]
        made.append(fid)
        t = time.time()
        while time.time() - t < 150:
            st, b = call("GET", f"/sandboxes/{fid}")
            if b["sandbox"]["state"] in ("ready", "idle", "running"):
                break
            time.sleep(3)
        print(f"FORK ready after {time.time()-t:.1f}s")
        sh(fid, "ls -la /work; wc -c /work/x; id ph", user="root")
finally:
    for sid in made:
        st, b = call("DELETE", f"/sandboxes/{sid}", headers={"X-Ascii-Confirm-Delete": sid})
        show("delete", b)
    time.sleep(3)
    st, b = call("GET", "/sandboxes", params={"label": "spike=1"})
    show("list-after", [(s["id"], s["state"]) for s in b.get("sandboxes", [])] if isinstance(b, dict) else b)
    st, b = call("GET", "/sandboxes", params={"label": "spike=fork"})
    show("list-after-fork", [(s["id"], s["state"]) for s in b.get("sandboxes", [])] if isinstance(b, dict) else b)
