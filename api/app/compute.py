"""What compute a run can buy, what it costs, and what the GPU pool is doing right now.

GET /api/compute lists the two things credits pay for (a sandbox per track and quarter-GPU shares)
with their prices, the caller's credits, and the pool live from the GPU box (`run-job queue`, over
the same forced-command key the API already uses to copy artifacts). If the box cannot be reached
the price list still answers and `pool.reachable` is false.
"""

import asyncio
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import ledger, pricing
from app.config import get_settings
from app.db import get_engine
from app.models import RunRow
from app.schemas import Compute, ComputeOffer, GpuJob, GpuPool

router = APIRouter(prefix="/api")

POOL_TTL_S = 5  # the page polls; one ssh per few seconds is plenty
_cache: tuple[float, GpuPool] | None = None
_SHARD = re.compile(r"shard:(\d+)")


def parse_queue(lines: str, shares_total: int) -> list[GpuJob]:
    """run-job's queue verb: one JSON object per Slurm job named ph-<run>-<exp>[-<job>]."""
    jobs = []
    for line in lines.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        m = _SHARD.search(row.get("gres", ""))
        # A job without shards is a legacy whole-node job: it holds every share.
        shares = int(m.group(1)) if m else shares_total * max(1, int(row.get("nodes", 1)))
        parts = row.get("name", "").split("-")
        jobs.append(
            GpuJob(
                name=row.get("name", ""),
                state=row.get("state", ""),
                shares=shares,
                run_id=parts[1] if len(parts) > 1 else None,
                experiment_id=parts[2] if len(parts) > 2 else None,
                elapsed=row.get("elapsed", ""),
            )
        )
    return jobs


def _ssh_queue(host: str, key: str) -> str:
    target = host.split("@", 1)[-1]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "gpu"
        path.write_text(key.strip() + "\n")
        os.chmod(path, 0o600)
        out = subprocess.run(
            [
                "ssh",
                "-i",
                str(path),
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=4",
                "-o",
                "StrictHostKeyChecking=accept-new",
                f"ph@{target}",
                "queue",
            ],
            capture_output=True,
            text=True,
            timeout=8,
        )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[-200:] or f"exit {out.returncode}")
    return out.stdout


async def pool() -> GpuPool:
    global _cache
    st = get_settings()
    if _cache and time.monotonic() - _cache[0] < POOL_TTL_S:
        return _cache[1]
    total = st.gpu_shares
    result = GpuPool(gpu=st.gpu_name, shares_total=total, reachable=False)
    key = st.gpu_ssh_private_key.get_secret_value()
    if st.gpu_host and key:
        try:
            jobs = parse_queue(await asyncio.to_thread(_ssh_queue, st.gpu_host, key), total)
            running = [j for j in jobs if j.state == "running"]
            result = GpuPool(
                gpu=st.gpu_name,
                shares_total=total,
                shares_busy=min(total, sum(j.shares for j in running)),
                reachable=True,
                jobs=jobs,
            )
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            pass
    _cache = (time.monotonic(), result)
    return result


@router.get("/compute")
async def get_compute() -> Compute:
    st = get_settings()
    p = st.pricing
    cheapest = min(p.packs, key=lambda k: k.price_cents / k.credits) if p.packs else None
    with Session(get_engine()) as s:
        available = ledger.totals(s)[2]
        # A run with tracks has no VM itself; each track run (or a single run) has one.
        live = s.scalar(
            select(func.count())
            .select_from(RunRow)
            .where(RunRow.status.in_(("starting", "running")), RunRow.sandbox_id.is_not(None))
        )
    # The smallest run: one sandbox and one GPU minute, with the hold's margin, so "unlocked"
    # means approve will not answer 402 for it.
    min_run = pricing.reserve_credits(1)
    return Compute(
        offers=[
            ComputeOffer(
                id="sandbox",
                title="Research sandbox",
                unit="per run",
                credits=p.base_credits,
                detail=(
                    "A Boat VM per hypothesis, up to "
                    f"{st.max_tracks} at once: a Claude agent with Keenable search and the Time "
                    "Machine, MuJoCo, Godot, dm_control and CPU torch. Charged once per run."
                ),
            ),
            ComputeOffer(
                id="gpu_share",
                title=f"GPU share (a quarter {st.gpu_name})",
                unit="per share-minute",
                credits=p.gpu_minute_credits / 4,
                detail=(
                    f"{total_text(st.gpu_shares, st.gpu_name)}, scheduled by Slurm. Parallel "
                    "tracks split the pool; a single run takes whole GPUs. Only used minutes "
                    "are charged."
                ),
            ),
            ComputeOffer(
                id="gpu_minute",
                title=f"Whole {st.gpu_name}",
                unit="per GPU-minute",
                credits=p.gpu_minute_credits,
                detail="Four shares. Held at approve, charged by the second at the end.",
            ),
        ],
        credit_cents=round(cheapest.price_cents / cheapest.credits, 2) if cheapest else None,
        available_credits=available,
        min_run_credits=min_run,
        unlocked=available >= min_run,
        sandboxes_live=live,
        max_tracks=st.max_tracks,
        pool=await pool(),
    )


def total_text(shares: int, gpu: str) -> str:
    gpus = max(1, shares // 4)
    return f"{shares} shares on {gpus} {gpu}{'s' if gpus > 1 else ''}"
