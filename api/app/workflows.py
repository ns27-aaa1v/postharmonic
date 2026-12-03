"""Durable workflows (DBOS). Workflow bodies hold no I/O; every call to the outside is a step,
and every step is safe to re-run after a restart."""

import asyncio
import hashlib
from urllib.parse import urlparse

from dbos import DBOS
from sqlalchemy.orm import Session

from app import pricing
from app.clients import keenable
from app.db import get_engine
from app.llm import PlanDraft, make_plan, score_relevance, write_queries
from app.models import ProjectRow
from app.schemas import Limits, Plan, Source
from app.sources import fulltext_urls, quote_in, read_depth

MAX_SOURCES = 8
MIN_SOURCES = 3
MIN_RELEVANCE = 4
PER_HOST = 2

EXTRACT_PROMPT = (
    "From the paper's body, not its abstract: its main claim, its method, its key numbers "
    "from the results, and one sentence quoted verbatim from the results or method section."
)
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("claim", "method", "key_numbers", "quote")},
    "required": ["claim", "method", "key_numbers", "quote"],
}


def to_plan(draft: PlanDraft) -> Plan:
    p = pricing._p()
    minutes = sum(e.est_gpu_minutes for e in draft.experiments)
    reserve = pricing.reserve_credits(minutes)
    return Plan(
        intent=draft.intent,
        hypotheses=draft.hypotheses,
        experiments=draft.experiments,
        est_credits=p.base_credits + p.gpu_minute_credits * minutes,
        reserve_credits=reserve,
        limits=Limits(gpu_budget_seconds=pricing.gpu_budget_seconds(reserve)),
    )


def _update(project_id: str, **fields) -> None:
    with Session(get_engine()) as s:
        row = s.get(ProjectRow, project_id)
        for k, v in fields.items():
            setattr(row, k, v)
        s.commit()


def _pick_urls(hits: list[dict]) -> list[dict]:
    """Rank order, unique URLs, at most PER_HOST per host (the spike got 3 pages of one repo)."""
    seen, per_host, out = set(), {}, []
    for h in hits:
        url, host = h["url"], urlparse(h["url"]).netloc
        if url in seen or per_host.get(host, 0) >= PER_HOST:
            continue
        seen.add(url)
        per_host[host] = per_host.get(host, 0) + 1
        out.append(h)
    return out[: MAX_SOURCES + 4]  # spares, for pages that fail to fetch


async def _read(hit: dict) -> tuple[dict, str] | None:
    """Fetch the full text, trying each candidate URL until one reads as a full paper."""
    best: tuple[dict, str, str] | None = None
    for url in fulltext_urls(hit["url"]):
        try:
            r = await keenable.fetch(url, EXTRACT_PROMPT, EXTRACT_SCHEMA)
        except Exception:  # noqa: BLE001 - a failed candidate falls through to the next
            continue
        text = r.get("content") if isinstance(r.get("content"), str) else ""
        if r.get("error") or not text:
            continue
        if best is None or len(text) > len(best[1]):
            best = (r, text, url)
        if read_depth(text)[1] == "full":
            break
    if best is None:
        return None
    r, text, url = best
    extracted = r.get("structured") if isinstance(r.get("structured"), dict) else {}
    sections, depth = read_depth(text)
    quote = str(extracted.get("quote", ""))
    source = {
        "url": hit["url"],
        "title": r.get("title") or hit.get("title") or hit["url"],
        "published_at": hit.get("published_at"),
        "claim": str(extracted.get("claim", "")),
        "method": str(extracted.get("method", "")),
        "key_numbers": str(extracted.get("key_numbers", "")),
        "quote": quote,
        "fetched_url": url,
        "chars": len(text),
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "sections_found": sections,
        "read_depth": depth,
        "quote_verified": quote_in(quote, text),
    }
    return source, text


@DBOS.step()
async def map_step(project_id: str, question: str) -> list[dict]:
    queries = await write_queries(question)
    results = await asyncio.gather(*(keenable.search(q, 8) for q in queries))
    hits = _pick_urls([h for rs in results for h in rs])
    read = [x for x in await asyncio.gather(*(_read(h) for h in hits)) if x][:MAX_SOURCES]
    if len(read) < MIN_SOURCES:
        raise RuntimeError(f"only {len(read)} sources could be read; at least {MIN_SOURCES} needed")
    drafts = [Source(id=f"S{i}", **src) for i, (src, _) in enumerate(read, start=1)]
    scores = await score_relevance(question, drafts)
    ranked = sorted(zip(scores, read, strict=True), key=lambda x: -x[0])
    kept = [x for x in ranked if x[0] >= MIN_RELEVANCE] or ranked[:MIN_SOURCES]
    if len(kept) < MIN_SOURCES:
        kept = ranked[:MIN_SOURCES]
    sources, papers = [], {}
    for i, (score, (src, text)) in enumerate(kept, start=1):
        sid = f"S{i}"
        sources.append(Source(id=sid, relevance=score, **src).model_dump(mode="json"))
        papers[sid] = text
    _update(project_id, sources=sources, papers=papers, status="planning")
    return sources


@DBOS.step()
async def plan_step(project_id: str, question: str, sources: list[dict]) -> dict:
    draft = await make_plan(question, [Source.model_validate(s) for s in sources])
    plan = to_plan(draft).model_dump(mode="json")
    _update(project_id, plan=plan, status="planned")
    return plan


@DBOS.step()
async def fail_step(project_id: str, stage: str, service: str, message: str) -> None:
    _update(
        project_id,
        status="failed",
        failure={"stage": stage, "service": service, "message": message},
    )


@DBOS.workflow()
async def prepare_project(project_id: str, question: str) -> None:
    try:
        sources = await map_step(project_id, question)
    except Exception as e:  # noqa: BLE001 - every failure is shown on the page
        await fail_step(project_id, "map", type(e).__name__, str(e)[:300])
        return
    try:
        await plan_step(project_id, question, sources)
    except Exception as e:  # noqa: BLE001
        await fail_step(project_id, "plan", type(e).__name__, str(e)[:300])
