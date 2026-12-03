"""One project per state, served when SERVE_FIXTURES is on, so the web lane builds before the API is real.

Every value here is placeholder content; titles say so.
"""

from datetime import UTC, datetime, timedelta

from app.schemas import (
    Credits,
    Event,
    ExperimentResult,
    Failure,
    Findings,
    Hypothesis,
    HypothesisVerdict,
    Job,
    JobFile,
    LedgerEntry,
    Limits,
    Metric,
    PackOut,
    Plan,
    PlannedExperiment,
    Project,
    Provenance,
    Run,
    RunExperiment,
    Source,
    Watch,
    WatchHit,
)

T0 = datetime(2026, 12, 3, 14, 0, tzinfo=UTC)
QUESTION = (
    "Does LoRA rank change how well Qwen3-0.6B learns news-topic classification "
    "from 4,000 labelled examples?"
)

SOURCES = [
    Source(
        id=f"S{i}",
        url=f"https://arxiv.org/abs/2600.{10000 + i}",
        title=f"[fixture] {title}",
        published_at=T0 - timedelta(days=30 * i),
        claim=claim,
        method=method,
        key_numbers=numbers,
        quote=f"[fixture] {claim}",
        fetched_url=f"https://arxiv.org/html/2600.{10000 + i}",
        chars=0 if i == 6 else 41000 + 1000 * i,
        sha256=f"{i:02d}" + "ab" * 31,
        sections_found=["Abstract"]
        if i == 6
        else ["Abstract", "Introduction", "Method", "Results"],
        read_depth="abstract" if i == 6 else "full",
        quote_verified=i != 6,
        relevance=10 - i,
    )
    for i, (title, claim, method, numbers) in enumerate(
        [
            (
                "Low-rank adaptation of large language models",
                "Rank 4 to 8 matches full fine-tuning on GLUE.",
                "LoRA on attention projections",
                "r=8: 0.5% below full FT",
            ),
            (
                "Rank matters less than you think",
                "Accuracy saturates above rank 16 for classification.",
                "Rank sweep 1 to 256",
                "+0.3 points from r=16 to r=256",
            ),
            (
                "When does LoRA rank help?",
                "Higher ranks help on tasks far from pretraining.",
                "Rank sweep on 12 tasks",
                "+4.1 points on code, +0.2 on topic",
            ),
            (
                "Small models, small adapters",
                "Sub-1B models need higher ranks for the same gain.",
                "Qwen and Llama under 1B",
                "r=64 beats r=8 by 1.8 points",
            ),
            (
                "Parameter-efficient tuning for text classification",
                "Adapters reach 94% on AG News.",
                "Adapters and LoRA on AG News",
                "94.1% accuracy",
            ),
            (
                "Scaling laws for fine-tuning data",
                "4k examples saturate simple classifiers.",
                "Data scaling 500 to 64k",
                "plateau at 4k",
            ),
            (
                "Instruction-tuned models as zero-shot classifiers",
                "Base chat models answer off-format often.",
                "Zero-shot on 8 datasets",
                "41% exact match, 78% lenient",
            ),
            (
                "LoRA learning rates by rank",
                "Alpha = 2r keeps the effective step constant.",
                "Learning-rate sweep",
                "stable at 2e-4",
            ),
        ],
        start=1,
    )
]

PLAN = Plan(
    intent=(
        "Find whether LoRA rank changes Qwen3-0.6B's topic-classification accuracy; "
        "answered by exact match on 500 held-out AG News rows for base, r=8 and r=64."
    ),
    limits=Limits(gpu_budget_seconds=570),
    hypotheses=[
        Hypothesis(id="H1", text="LoRA SFT beats the base model on exact match [S7]."),
        Hypothesis(id="H2", text="Rank 64 beats rank 8 by more than 2 points [S2] [S4]."),
    ],
    experiments=[
        PlannedExperiment(
            id="E1",
            hypothesis_id="H1",
            title="LoRA r=8 vs base",
            measures="exact match on 500 held-out rows",
            est_gpu_minutes=3,
        ),
        PlannedExperiment(
            id="E2",
            hypothesis_id="H2",
            title="LoRA r=64 vs r=8",
            measures="exact match on 500 held-out rows",
            est_gpu_minutes=4,
        ),
    ],
    est_credits=24,
    reserve_credits=29,
)

E1_METRIC = Metric(
    id="E1:exact_match", name="exact_match", value=0.862, baseline=0.412, job_id="J2"
)
E2_METRIC = Metric(
    id="E2:exact_match", name="exact_match", value=0.874, baseline=0.862, job_id="J4"
)

REPORT = """# LoRA rank on Qwen3-0.6B, AG News topic classification

The base model answers in the label format only 41.2% of the time [E1:exact_match], close to what [S7] reports for chat models used as zero-shot classifiers.

A rank-8 LoRA trained on 4,000 rows lifts exact match to 86.2% [E1:exact_match], so H1 is supported.

Rank 64 reaches 87.4% [E2:exact_match], 1.2 points above rank 8. That is below the 2-point bar in H2, which matches the saturation [S2] describes for classification.

[S4] found larger gains from rank on sub-1B models; with one seed per condition this run cannot rule that out.

Next: three seeds per rank, and rank 16.
"""

JOBS = [
    Job(
        job_id="J2",
        experiment_id="E1",
        kind="gpu",
        command="halo launch sft config.yaml && python score.py",
        inputs=[
            JobFile(path="config.yaml", sha256="9f2c" + "0" * 60, bytes=1204),
            JobFile(path="data/train.jsonl", sha256=None, bytes=1893340),
        ],
        started_at=T0 + timedelta(minutes=2),
        ended_at=T0 + timedelta(minutes=5, seconds=29),
        exit_code=0,
        gpu_seconds=209.4,
        log_path="exp/E1/gpu-J2.log",
        outputs=[JobFile(path="out/score.json", sha256="41aa" + "0" * 60, bytes=512)],
        log_tail=["{'loss': '0.0412', 'step': 80}", "exact 0.862 lenient 0.901"],
    ),
    Job(
        job_id="J4",
        experiment_id="E2",
        kind="gpu",
        command="halo launch sft config.yaml && python score.py",
        inputs=[
            JobFile(path="config.yaml", sha256="7b1e" + "0" * 60, bytes=1204),
            JobFile(path="data/train.jsonl", sha256=None, bytes=1893340),
        ],
        started_at=T0 + timedelta(minutes=6),
        ended_at=T0 + timedelta(minutes=10, seconds=2),
        exit_code=0,
        gpu_seconds=242.0,
        log_path="exp/E2/gpu-J4.log",
        outputs=[JobFile(path="out/score.json", sha256="c03d" + "0" * 60, bytes=512)],
        log_tail=["{'loss': '0.0388', 'step': 80}", "exact 0.874 lenient 0.905"],
    ),
]

FINDINGS = Findings(
    hypotheses=[
        HypothesisVerdict(
            id="H1",
            verdict="supported",
            evidence="Exact match rose from 0.412 to 0.862 [E1:exact_match], as [S7] predicts.",
        ),
        HypothesisVerdict(
            id="H2",
            verdict="refuted",
            evidence="Rank 64 gained 1.2 points [E2:exact_match], under the 2-point bar; consistent with [S2].",
        ),
    ],
    experiments=[
        ExperimentResult(id="E1", metrics=[E1_METRIC]),
        ExperimentResult(id="E2", metrics=[E2_METRIC]),
    ],
    report_md=REPORT,
    next_directions=["Three seeds per rank.", "Add rank 16."],
    provenance=Provenance(jobs=JOBS, metrics=[E1_METRIC, E2_METRIC]),
)

RUN_RUNNING = Run(
    status="running",
    started_at=T0,
    last_event_at=T0 + timedelta(minutes=7),
    gpu_seconds=290.0,
    gpu_budget_seconds=570,
    credits_reserved=29,
    experiments=[
        RunExperiment(id="E1", status="done", gpu_seconds=209.4, metrics=[E1_METRIC]),
        RunExperiment(id="E2", status="running", gpu_seconds=80.6),
    ],
)

RUN_DONE = Run(
    status="done",
    started_at=T0,
    ended_at=T0 + timedelta(minutes=11),
    last_event_at=T0 + timedelta(minutes=11),
    gpu_seconds=451.4,
    gpu_budget_seconds=570,
    credits_reserved=29,
    credits_charged=26,
    experiments=[
        RunExperiment(id="E1", status="done", gpu_seconds=209.4, metrics=[E1_METRIC]),
        RunExperiment(id="E2", status="done", gpu_seconds=242.0, metrics=[E2_METRIC]),
    ],
)

WATCH = Watch(
    status="active",
    last_checked_at=T0 + timedelta(minutes=40),
    hits=[
        WatchHit(
            id="hit-1",
            url="https://arxiv.org/abs/2612.00042",
            title="[fixture] Rank-adaptive LoRA for small models",
            published_at=T0 + timedelta(minutes=30),
            relevance_note="Reports rank gains on sub-1B models, which bears directly on H2.",
        )
    ],
)


def _project(pid: str, status, **extra) -> Project:
    return Project(
        id=pid, question=QUESTION, status=status, created_at=T0 - timedelta(minutes=3), **extra
    )


PROJECTS = {
    p.id: p
    for p in [
        _project("fx-mapping", "mapping", sources=SOURCES[:3]),
        _project("fx-planning", "planning", sources=SOURCES),
        _project("fx-planned", "planned", sources=SOURCES, plan=PLAN),
        _project("fx-running", "running", sources=SOURCES, plan=PLAN, run=RUN_RUNNING),
        _project(
            "fx-done",
            "done",
            sources=SOURCES,
            plan=PLAN,
            run=RUN_DONE,
            findings=FINDINGS,
            watch=WATCH,
        ),
        _project(
            "fx-failed",
            "failed",
            sources=[],
            failure=Failure(stage="map", service="keenable", message="fetch timed out after 20 s"),
        ),
    ]
}

_AGENT_LINES = [
    ("text", "Reading the plan: two experiments, E1 (r=8) and E2 (r=64)."),
    ("tool", 'Bash {"command": "ph sources S7"}'),
    ("tool", 'Bash {"command": "mkdir -p exp/E1 && cp templates/* exp/E1/"}'),
    ("tool", 'Edit {"file_path": "exp/E1/config.yaml", "old": "lora_r: 16", "new": "lora_r: 8"}'),
    (
        "tool",
        'Bash {"command": "ph gpu E1 -- bash -lc \\"python prep_agnews.py data 4000 500 && halo launch sft config.yaml\\""}',
    ),
    ("text", "E1 finished. Recording exact match from out/score.json."),
    (
        "tool",
        'Bash {"command": "ph metric E1 exact_match 0.862 --from out/score.json --baseline 0.412"}',
    ),
    (
        "tool",
        'Bash {"command": "cp -r exp/E1/data exp/E2/ && sed -i s/lora_r: 8/lora_r: 64/ exp/E2/config.yaml"}',
    ),
]
_RUN_LINES = [
    ("experiment", "J2 started", "E1", "running", None),
    ("heartbeat", "GPU job running", "E1", None, 30.0),
    ("heartbeat", "GPU job running", "E1", None, 60.0),
    ("experiment", "GPU job done (exit 0)", "E1", "done", 209.4),
    ("metric", "exact_match 0.862 vs 0.412", "E1", None, None),
    ("experiment", "J4 started", "E2", "running", None),
    ("heartbeat", "GPU job running", "E2", None, 30.0),
    ("heartbeat", "GPU job running", "E2", None, 60.0),
]


def _events() -> list[Event]:
    events: list[Event] = []
    for i in range(30):
        ts = T0 + timedelta(seconds=15 * i)
        if i % 2 == 0:
            kind, msg = _AGENT_LINES[(i // 2) % len(_AGENT_LINES)]
            events.append(Event(seq=i + 1, ts=ts, source="agent", type=kind, message=msg))
        else:
            kind, msg, exp, status, gpu = _RUN_LINES[(i // 2) % len(_RUN_LINES)]
            metric = kind == "metric"
            events.append(
                Event(
                    seq=i + 1,
                    ts=ts,
                    source="run",
                    type=kind,
                    message=msg,
                    experiment_id=exp,
                    status=status,
                    gpu_seconds=gpu,
                    name="exact_match" if metric else None,
                    value=0.862 if metric else None,
                )
            )
    return events


EVENTS = _events()

CREDITS = Credits(
    balance=74,
    held=0,
    available=74,
    ledger=[
        LedgerEntry(
            id=4, ts=T0 + timedelta(minutes=11), kind="release", credits=29, project_id="fx-done"
        ),
        LedgerEntry(
            id=3,
            ts=T0 + timedelta(minutes=11),
            kind="charge",
            credits=26,
            project_id="fx-done",
            creem_ref="run-fx-done:settle",
        ),
        LedgerEntry(id=2, ts=T0, kind="hold", credits=29, project_id="fx-done"),
        LedgerEntry(
            id=1, ts=T0 - timedelta(minutes=1), kind="grant", credits=100, creem_ref="chk_fixture"
        ),
    ],
    packs=[
        PackOut(id="starter", credits=100, price_cents=1000),
        PackOut(id="lab", credits=500, price_cents=4500),
    ],
)
