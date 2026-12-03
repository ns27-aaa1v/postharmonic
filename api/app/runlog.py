import json

from app.schemas import ExperimentResult, Findings, Job, Metric, Provenance, RunExperiment


def split_complete_lines(chunk: bytes) -> tuple[list[bytes], int]:
    end = chunk.rfind(b"\n")
    if end < 0:
        return [], 0
    return [ln for ln in chunk[:end].split(b"\n") if ln.strip()], end + 1


def parse(lines: list[bytes]) -> list[dict]:
    out = []
    for ln in lines:
        try:
            obj = json.loads(ln)
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def fold(events: list[dict]) -> list[RunExperiment]:
    exps: dict[str, RunExperiment] = {}
    for e in events:
        eid = e.get("experiment_id")
        if not eid:
            continue
        x = exps.setdefault(eid, RunExperiment(id=eid, status="pending"))
        if e.get("type") == "experiment" and e.get("status") in ("running", "done", "failed"):
            x.status = e["status"]
        if e.get("type") in ("experiment", "heartbeat") and e.get("gpu_seconds") is not None:
            x.gpu_seconds = float(e["gpu_seconds"])
        if e.get("type") == "metric" and e.get("name") and e.get("value") is not None:
            x.metrics = [m for m in x.metrics if m.name != e["name"]] + [
                Metric(
                    id=e.get("id"),
                    name=e["name"],
                    value=float(e["value"]),
                    baseline=e.get("baseline"),
                    job_id=e.get("job_id"),
                )
            ]
    return list(exps.values())


def findings_from(results: dict, report_md: str, jobs: list[dict]) -> Findings:
    """Raises ValueError (pydantic's ValidationError is one) when results.json is malformed."""
    experiments = [ExperimentResult.model_validate(x) for x in results.get("experiments", [])]
    valid_jobs = []
    for j in jobs:
        try:
            valid_jobs.append(Job.model_validate(j))
        except ValueError:
            continue  # ph writes jobs.jsonl; a torn last line is not worth failing the run over
    return Findings(
        hypotheses=results.get("hypotheses", []),
        experiments=experiments,
        report_md=report_md,
        next_directions=results.get("next_directions", []),
        provenance=Provenance(jobs=valid_jobs, metrics=[m for x in experiments for m in x.metrics]),
    )
