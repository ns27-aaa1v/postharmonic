import asyncio
import json
import time

import httpx
from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from app.config import get_settings

Q = "Does LoRA rank change how well Qwen3-0.6B learns news-topic classification from 4,000 labelled examples?"
s = get_settings()
KH = {"X-API-Key": s.keenable_api_key.get_secret_value()}
KB = "https://api.keenable.ai"
SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("claim", "method", "key_numbers", "quote")},
    "required": ["claim", "method", "key_numbers", "quote"],
}
PROMPT = "Extract the main claim, the method, key numbers and one short verbatim quote."


def model(name):
    p = OpenAIProvider(base_url=s.verda_inference_base_url, api_key=s.verda_inference_key.get_secret_value())
    return OpenAIChatModel(name, provider=p)


class Hyp(BaseModel):
    id: str
    text: str


class Exp(BaseModel):
    id: str
    hypothesis_id: str
    title: str
    measures: str
    est_gpu_minutes: float


class PlanDraft(BaseModel):
    hypotheses: list[Hyp]
    experiments: list[Exp]


def t(label, t0):
    print(f"[{time.time() - t0:6.2f}s] {label}", flush=True)


async def fetch(c, url):
    t0 = time.time()
    out = {}
    for form, body in (("schema", {"urls": [url], "content": {"prompt": PROMPT, "schema": SCHEMA}}),
                       ("prompt-only", {"urls": [url], "content": {"prompt": PROMPT}})):
        try:
            r = await c.post(f"{KB}/v1/fetch", json=body, headers=KH, timeout=60)
            out = {"form": form, "status": r.status_code, "secs": round(time.time() - t0, 1), "body": r.text[:3000]}
            if r.status_code == 200:
                try:
                    j = r.json()
                    out["json"] = j
                except ValueError:
                    pass
                break
        except Exception as e:
            out = {"form": form, "exc": repr(e), "secs": round(time.time() - t0, 1)}
    return url, out


async def main():
    T = time.time()
    # 1
    t0 = time.time()
    try:
        r = await Agent(model("deepseek-4-1-flash-1017"), output_type=list[str],
                        instructions="Write 3 web search queries for the research question.",
                        model_settings={"max_tokens": 500}).run(Q)
        queries = r.output
    except Exception as e:
        print("QUERY WRITER ERROR:", repr(e)[:800])
        queries = [Q]
    t("1 queries (%.1fs): %s" % (time.time() - t0, queries), T)
    async with httpx.AsyncClient() as c:
        # 2
        t0 = time.time()
        rs = await asyncio.gather(*[c.post(f"{KB}/v1/search", headers=KH, timeout=60,
                                           json={"query": q, "mode": "pro", "max_results": 8}) for q in queries])
        t("2 search (%.1fs)" % (time.time() - t0), T)
        urls = []
        for q, r in zip(queries, rs):
            j = r.json()
            print(" search", r.status_code, "top keys:", list(j) if isinstance(j, dict) else type(j))
            res = j.get("results", []) if isinstance(j, dict) else j
            if res:
                print("  result keys:", list(res[0]), json.dumps(res[0])[:400])
            for h in res:
                if h.get("url") not in urls:
                    urls.append(h.get("url"))
        urls = urls[:8]
        # 3
        t0 = time.time()
        outs = await asyncio.gather(*[fetch(c, u) for u in urls])
        t("3 fetch x%d (%.1fs wall)" % (len(urls), time.time() - t0), T)
        srcs = []
        for u, o in outs:
            j = o.get("json")
            print(" fetch", u[:70], o.get("form"), o.get("status"), o.get("secs"), "s",
                  "keys:", list(j) if isinstance(j, dict) else None, o.get("exc", ""))
            if j is not None:
                print("   ", json.dumps(j)[:500])
                srcs.append(j)
            else:
                print("    raw:", o.get("body", "")[:300])
    # 4
    plan_in = f"Question: {Q}\nSources:\n" + "\n".join(f"S{i+1}: {json.dumps(x)[:600]}" for i, x in enumerate(srcs))
    for name in ("kimi-k3-1-pro", "deepseek-4-1-flash-1017"):
        t0 = time.time()
        try:
            r = await Agent(model(name), output_type=PlanDraft,
                            instructions="Plan hypotheses and experiments (total est_gpu_minutes <= 10). Cite [S#] in hypothesis text.",
                            model_settings={"openai_reasoning_effort": "low", "max_tokens": 4000}).run(plan_in)
            t("4 planner %s OK (%.1fs): %s" % (name, time.time() - t0, r.output.model_dump_json()[:600]), T)
            break
        except Exception as e:
            t("4 planner %s FAILED (%.1fs): %s" % (name, time.time() - t0, repr(e)[:800]), T)
    t("TOTAL", T)


asyncio.run(main())
