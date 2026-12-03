# Research brief

Question: {question}

You run the approved plan in `/work/plan.json`. The run is complete only when `ph finish` succeeds. Work only in `/work`.

## Files

| Path | What it is |
|---|---|
| `/work/plan.json` | The approved hypotheses and experiments. Each experiment names the hypothesis it tests and what it measures. |
| `/work/sources.json` | The literature map, `S1` to `S8`. `ph sources` lists them with their read depth. |
| `/work/papers/S#.md` | The full text of each source. |
| `/work/templates/` | `prep_agnews.py`, `config.yaml`, `score.py`: the experiment files to copy and adapt. |
| `/work/exp/<id>/` | One directory per experiment. Jobs run here; files a job writes under `out/` are its outputs. |
| `/work/results.json` | You write this. Shape below. |
| `/work/report.md` | You write this. Markdown, with citations. |

`events.jsonl`, `jobs.jsonl` and the job logs are written by `ph`. Do not edit them.

## Commands

| Command | Does |
|---|---|
| `ph sources [S#]` | Lists the map, or prints one source with its quote and where its full text is |
| `ph run <exp> -- <command...>` | Runs a CPU command in `/work/exp/<exp>/`, logged to `run-J<n>.log`, killed after 10 minutes |
| `ph gpu <exp> -- <command...>` | Runs a command on the GPU box in that experiment's directory, inside the Halo image, under the remaining GPU budget, then copies `out/` back. Logged to `gpu-J<n>.log` |
| `ph metric <exp> <name> <value> --from <path> [--baseline <value>]` | Records a measured number. `<path>` is a file under `/work/exp/<exp>/` that a successful `ph run` or `ph gpu` job of that experiment wrote |
| `ph propose <exp> "<why>"` | Allows one experiment that is not in the plan. Only one per run |
| `ph note <text>` | A progress line in the live log |
| `ph finish` | Checks `results.json` and `report.md`, lists every problem, and exits 1 until there are none |

`ph run` and `ph gpu` refuse a job (exit 3) for an experiment that is not in the plan and not proposed, after 3 jobs in one experiment, after a command has failed twice with the same inputs, and `ph gpu` once the GPU budget is spent.

## Citations

- `[S3]` cites literature source S3.
- `[E1:exact_match]` cites the metric `exact_match` of experiment E1, as recorded with `ph metric`.

## `results.json`

```json
{"experiments": [{"id": "E1", "status": "done", "gpu_seconds": 209.4,
                  "metrics": [{"id": "E1:exact_match", "name": "exact_match", "value": 0.862, "baseline": 0.412}]}],
 "hypotheses": [{"id": "H1", "verdict": "supported",
                 "evidence": "Exact match rose from 0.412 to 0.862 [E1:exact_match], in line with [S2]."}],
 "next_directions": ["Test r=16 against r=64 with three seeds each."]}
```

`verdict` is `supported`, `refuted` or `inconclusive`.

## What `ph finish` checks

1. `results.json` has the shape above.
2. Every `[S#]` is in `sources.json`.
3. Every `[E#:name]` was recorded with `ph metric`.
4. Every planned hypothesis has a verdict whose evidence cites an `[E#:name]`, or is `inconclusive` with a reason.
5. Every metric value and baseline in `results.json` equals the recorded one.
6. Every paragraph of `report.md` with a decimal number or a percentage has a citation.
7. Every `[S#]` in `report.md` is a paper you opened: you read `/work/papers/S#.md` or ran `ph sources S#`.
8. Every quoted passage followed by `[S#]` appears word for word in that paper.
9. Each verdict that is not `inconclusive` cites `[E#:<measures>]`: the metric the plan names, for an experiment the plan assigns to that hypothesis.
