import time

from keenable import Keenable

from app.config import get_settings

Q = "Does LoRA rank change how well Qwen3-0.6B learns news-topic classification from 4,000 labelled examples?"
k = Keenable(api_key=get_settings().keenable_api_key.get_secret_value())
made = []


def show(label, v):
    print(label, repr(v)[:900], flush=True)


try:
    m = k.monitors.create(search={"query": Q, "max_results": 8}, name="spike")
    made.append(m.id)
    show("create no-webhook raw keys:", list(m.raw))
    show("  status/schedule/webhook:", (m.status, m.schedule, m.webhook))
    run = k.monitors.trigger(m.id)
    show("trigger 1:", (run.id, run.status))
    t0 = time.time()
    while time.time() - t0 < 60:
        rl = k.monitors.results(m.id)
        rr = k.monitors.run(m.id, run.id)
        show(f"  poll {time.time()-t0:.0f}s run.status:", rr.status)
        if rl.data if hasattr(rl, "data") else list(rl):
            break
        if rr.status in ("completed", "failed", "succeeded"):
            break
        time.sleep(5)
    show("results type/fields:", type(rl))
    items = getattr(rl, "data", None) or getattr(rl, "results", None) or list(rl)
    show("n results:", len(items))
    if items:
        show("first result raw:", getattr(items[0], "raw", items[0]))
    try:
        r2 = k.monitors.trigger(m.id)
        show("trigger 2 (immediate):", (r2.id, r2.status))
    except Exception as e:
        show("trigger 2 error:", e)
    w = k.monitors.create(search={"query": Q, "max_results": 8}, name="spike-wh",
                          webhook={"url": "https://example.com/hook", "events": ["monitor.result.found"]})
    made.append(w.id)
    sec = w.webhook.secret if w.webhook else None
    show("webhook create: secret at monitor.webhook.secret, prefix:", sec[:6] if sec else None)
    show("  raw webhook keys:", {kk: (v if kk != "secret" else "<hidden>") for kk, v in (w.raw.get("webhook") or {}).items()})
    show("  top-level raw keys:", list(w.raw))
finally:
    for i in made:
        try:
            k.monitors.delete(i)
            print("deleted", i)
        except Exception as e:
            print("delete failed", i, e)
