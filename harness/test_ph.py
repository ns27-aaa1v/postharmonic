import importlib.machinery
import importlib.util
import json
import os
import pathlib

HERE = pathlib.Path(__file__).parent
_loader = importlib.machinery.SourceFileLoader("ph", str(HERE / "ph"))
_spec = importlib.util.spec_from_loader("ph", _loader)
ph = importlib.util.module_from_spec(_spec)
_loader.exec_module(ph)

# Stands in for `ssh ph@gpu-box`: plays run-job's `run` and `fetch` against a local directory.
FAKE_SSH = """#!/usr/bin/env python3
import os, shlex, subprocess, sys
args = shlex.split(sys.argv[-1])
d = os.path.join(os.environ["FAKE_REMOTE"], args[1], args[2])
if args[0] == "run":
    os.makedirs(d, exist_ok=True)
    subprocess.run(["tar", "-C", d, "-xf", "-"], stdin=sys.stdin, check=True)
    sys.exit(subprocess.call(["bash", "-c", shlex.join(args[args.index("--") + 1:])], cwd=d))
os.makedirs(os.path.join(d, "out"), exist_ok=True)
sys.exit(subprocess.call(["tar", "-C", os.path.join(d, "out"), "-cf", "-", "."]))
"""


def _events(tmp_path):
    return [json.loads(x) for x in (tmp_path / "events.jsonl").read_text().splitlines()]


def _jobs(tmp_path):
    return [json.loads(x) for x in (tmp_path / "jobs.jsonl").read_text().splitlines()]


def test_event_appends_one_valid_line(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    ph.main(["event", "metric", "exact match", "--experiment_id", "E1", "--name", "exact_match", "--value", "0.86"])
    line = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])
    assert line["type"] == "metric" and line["value"] == 0.86 and line["experiment_id"] == "E1"


def test_remaining_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    monkeypatch.setenv("PH_GPU_BUDGET_S", "570")
    (tmp_path / ".gpu_used").write_text("500.5")
    assert ph.remaining_budget() == 69


def test_gpu_refuses_when_budget_spent(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    monkeypatch.setenv("PH_GPU_BUDGET_S", "570")
    (tmp_path / ".gpu_used").write_text("570")
    assert ph.main(["gpu", "E1", "--", "true"]) == 3
    assert json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])["type"] == "error"


def test_filter_agent_keeps_text_and_truncated_tool_calls():
    lines = [
        json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Planning E1"}]}}),
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "x" * 900}}]}}),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "huge"}]}}),
        json.dumps({"type": "result", "total_cost_usd": 0.42, "num_turns": 12}),
    ]
    out = [json.loads(o) for o in ph.filter_lines(lines)]
    assert [o["type"] for o in out] == ["text", "tool", "result"]
    assert len(out[1]["message"]) <= 520 and out[2]["cost_usd"] == 0.42


def _base(tmp_path, monkeypatch):
    monkeypatch.setenv("PH_WORK", str(tmp_path))
    (tmp_path / "sources.json").write_text(json.dumps([
        {"id": "S2", "title": "LoRA", "url": "u", "quote": "q", "read_depth": "full"},
        {"id": "S7", "title": "Abstract only", "url": "v", "quote": "r", "read_depth": "abstract"},
    ]))
    (tmp_path / "plan.json").write_text(json.dumps({
        "hypotheses": [{"id": "H1", "text": "x"}],
        "experiments": [{"id": "E1", "hypothesis_id": "H1", "measures": "exact_match"},
                        {"id": "E2", "hypothesis_id": "H1", "measures": "exact_match"}],
    }))


def _job(tmp_path, exp="E1", out_name="score.json", payload='{"exact": 0.862}'):
    exp_dir = tmp_path / "exp" / exp
    (exp_dir / "out").mkdir(parents=True, exist_ok=True)
    (exp_dir / "make.sh").write_text(f"echo '{payload}' > out/{out_name}\n")
    assert ph.main(["run", exp, "--", "bash", "make.sh"]) == 0


def test_gpu_runs_remotely_records_the_job_and_fetches_out(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    bin_dir, remote = tmp_path / "bin", tmp_path / "remote"
    bin_dir.mkdir()
    (bin_dir / "ssh").write_text(FAKE_SSH)
    (bin_dir / "ssh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_REMOTE", str(remote))
    for k, v in {"PH_GPU_HOST": "ph@gpu", "PH_GPU_KEY": "/dev/null", "PH_RUN_ID": "run-abc", "PH_GPU_BUDGET_S": "600"}.items():
        monkeypatch.setenv(k, v)
    exp_dir = tmp_path / "exp" / "E1"
    exp_dir.mkdir(parents=True)
    (exp_dir / "train.sh").write_text("mkdir -p out && echo '{\"exact\": 0.9}' > out/score.json && echo trained\n")

    assert ph.main(["gpu", "E1", "--", "bash", "train.sh"]) == 0

    job = _jobs(tmp_path)[-1]
    assert (job["job_id"], job["kind"], job["exit_code"]) == ("J1", "gpu", 0)
    assert [i["path"] for i in job["inputs"]] == ["train.sh"]
    assert [o["path"] for o in job["outputs"]] == ["out/score.json"]
    assert job["log_path"] == "exp/E1/gpu-J1.log" and "trained" in (exp_dir / "gpu-J1.log").read_text()
    assert (exp_dir / "out" / "score.json").exists() and float((tmp_path / ".gpu_used").read_text()) > 0
    assert ph.main(["metric", "E1", "exact_match", "0.9", "--from", "out/score.json"]) == 0
    assert _events(tmp_path)[-1]["job_id"] == "J1"


def test_run_records_a_job_with_hashed_inputs_and_outputs(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    job = json.loads((tmp_path / "jobs.jsonl").read_text().splitlines()[-1])
    assert job["job_id"] == "J1" and job["exit_code"] == 0 and job["kind"] == "cpu"
    assert [i["path"] for i in job["inputs"]] == ["make.sh"] and job["inputs"][0]["sha256"]
    assert [o["path"] for o in job["outputs"]] == ["out/score.json"]


def test_metric_requires_an_artifact_a_job_produced(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    (tmp_path / "exp" / "E1" / "out" / "forged.json").write_text("{}")
    assert ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/forged.json"]) == 1
    assert ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/score.json", "--baseline", "0.412"]) == 0
    m = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])
    assert (m["id"], m["job_id"], m["baseline"]) == ("E1:exact_match", "J1", 0.412)


def _results(value=0.862, cite="[E1:exact_match]"):
    return {"experiments": [{"id": "E1", "status": "done", "gpu_seconds": 0,
                             "metrics": [{"id": "E1:exact_match", "name": "exact_match", "value": value, "baseline": 0.412}]}],
            "hypotheses": [{"id": "H1", "verdict": "supported", "evidence": f"Rose to 0.862 {cite}, as [S2] found."}],
            "next_directions": ["more seeds"]}


def _measured(tmp_path, monkeypatch, results=None, report="# Result\n\nExact match reached 0.862 [E1:exact_match].\n"):
    _base(tmp_path, monkeypatch)
    _job(tmp_path)
    ph.main(["metric", "E1", "exact_match", "0.862", "--from", "out/score.json", "--baseline", "0.412"])
    (tmp_path / "results.json").write_text(json.dumps(results or _results()))
    (tmp_path / "report.md").write_text(report)


def test_finish_passes_a_cited_consistent_result(tmp_path, monkeypatch):
    _measured(tmp_path, monkeypatch)
    assert ph.check_results(tmp_path) == []
    assert ph.main(["finish"]) == 0
    assert _events(tmp_path)[-1]["type"] == "finished"


def test_finish_lists_every_problem(tmp_path, monkeypatch):
    _measured(tmp_path, monkeypatch, results=_results(value=0.9, cite="[E9:made_up]"),
              report="Accuracy went up 12.5% overall.\n\nSee [S8].\n")
    problems = "\n".join(ph.check_results(tmp_path))
    for needle in ("[S8]", "[E9:made_up]", "0.9", "paragraph 1"):
        assert needle in problems
    assert ph.main(["finish"]) == 1


def test_finish_reports_a_malformed_results_file(tmp_path, monkeypatch):
    bad = _results()
    bad["hypotheses"][0]["verdict"] = "probably"
    _measured(tmp_path, monkeypatch, results=bad)
    assert any("verdict" in p for p in ph.check_results(tmp_path))


def test_numbers_inside_names_need_no_citation(tmp_path, monkeypatch):
    _measured(tmp_path, monkeypatch, report="We tuned Qwen3-0.6B with halo 1.3.0.\n\n```\nlearning_rate: 0.0002\n```\n")
    assert ph.check_results(tmp_path) == []


def test_sources_lists_read_depth(tmp_path, monkeypatch, capsys):
    _base(tmp_path, monkeypatch)
    assert ph.main(["sources"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert any("S2" in x and "full" in x for x in lines) and any("S7" in x and "abstract" in x for x in lines)


def test_propose_allows_one_unplanned_experiment(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    assert ph.main(["run", "E9", "--", "true"]) == 3
    assert ph.main(["propose", "E1", "already planned"]) == 3
    assert ph.main(["propose", "E3", "r=16 sits between the two ranks"]) == 0
    assert ph.main(["propose", "E4", "one more"]) == 3
    deviation = [e for e in _events(tmp_path) if e["type"] == "deviation"]
    assert len(deviation) == 1 and deviation[0]["experiment_id"] == "E3"
    assert ph.main(["run", "E3", "--", "true"]) == 0


def test_cpu_job_times_out(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    monkeypatch.setattr(ph, "CPU_TIMEOUT_S", 1)
    (tmp_path / "exp" / "E1").mkdir(parents=True)
    assert ph.main(["run", "E1", "--", "sleep", "5"]) == 124
    assert _jobs(tmp_path)[-1]["exit_code"] == 124


def test_at_most_three_jobs_per_experiment(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    for _ in range(3):
        _job(tmp_path)
    assert ph.main(["run", "E1", "--", "bash", "make.sh"]) == 3
    assert len(_jobs(tmp_path)) == 3


def test_identical_failing_command_is_refused_after_two_failures(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    exp_dir = tmp_path / "exp" / "E1"
    exp_dir.mkdir(parents=True)
    (exp_dir / "go.sh").write_text("exit 1\n")
    assert ph.main(["run", "E1", "--", "bash", "go.sh"]) == 1
    assert ph.main(["run", "E1", "--", "bash", "go.sh"]) == 1
    assert ph.main(["run", "E1", "--", "bash", "go.sh"]) == 3
    (exp_dir / "go.sh").write_text("exit 0\n")
    assert ph.main(["run", "E1", "--", "bash", "go.sh"]) == 0


def test_finish_requires_cited_papers_to_be_opened(tmp_path, monkeypatch):
    _measured(tmp_path, monkeypatch, report="Exact match reached 0.862 [E1:exact_match], as in [S2].\n")
    assert any("[S2]" in p and "opened" in p for p in ph.check_results(tmp_path))
    read = {"type": "tool", "name": "Read", "message": json.dumps({"file_path": "/work/papers/S2.md"})}
    (tmp_path / "agent.jsonl").write_text(json.dumps(read) + "\n")
    assert ph.check_results(tmp_path) == []
    bash = {"type": "tool", "name": "Bash", "message": json.dumps({"command": "ph sources S2"})}
    (tmp_path / "agent.jsonl").write_text(json.dumps(bash) + "\n")
    assert ph.check_results(tmp_path) == []


def test_finish_checks_quotes_against_the_paper(tmp_path, monkeypatch):
    opened = json.dumps({"type": "tool", "name": "Read", "message": '{"file_path": "/work/papers/S2.md"}'})
    _measured(tmp_path, monkeypatch, report='LoRA "matches full fine-tuning" [S2] and we saw 0.862 [E1:exact_match].\n')
    (tmp_path / "agent.jsonl").write_text(opened + "\n")
    (tmp_path / "papers").mkdir()
    (tmp_path / "papers" / "S2.md").write_text("# Results\n\nLoRA matches   full\nfine-tuning on most tasks.\n")
    assert ph.check_results(tmp_path) == []
    (tmp_path / "report.md").write_text('LoRA "beats full fine-tuning" [S2], and 0.862 [E1:exact_match].\n')
    assert any("beats full fine-tuning" in p for p in ph.check_results(tmp_path))


def test_finish_requires_the_planned_metric_per_hypothesis(tmp_path, monkeypatch):
    plan = {"hypotheses": [{"id": "H1", "text": "x"}, {"id": "H2", "text": "y"}],
            "experiments": [{"id": "E1", "hypothesis_id": "H1", "measures": "exact_match"},
                            {"id": "E2", "hypothesis_id": "H2", "measures": "exact_match"}]}
    results = _results()
    results["hypotheses"].append({"id": "H2", "verdict": "refuted", "evidence": "No gain [E1:exact_match]."})
    _measured(tmp_path, monkeypatch, results=results)
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    problems = ph.check_results(tmp_path)
    assert any("H2" in p and "E2" in p for p in problems) and not any("H1" in p for p in problems)


def test_finish_requires_the_metric_the_plan_names(tmp_path, monkeypatch):
    results = _results(cite="[E1:lenient_match]")
    _measured(tmp_path, monkeypatch, results=results)
    ph.main(["metric", "E1", "lenient_match", "0.87", "--from", "out/score.json"])
    assert any("H1" in p and "[E1:exact_match]" in p for p in ph.check_results(tmp_path))


def test_check_9_accepts_a_per_rank_metric_of_the_planned_measure(tmp_path, monkeypatch):
    _measured(tmp_path, monkeypatch, results=_results(cite="[E1:exact_match_r16]"))
    ph.main(["metric", "E1", "exact_match_r16", "0.9", "--from", "out/score.json"])
    ph.main(["metric", "E1", "exact_matches", "0.9", "--from", "out/score.json"])
    assert not any("H1" in p for p in ph.check_results(tmp_path))
    (tmp_path / "results.json").write_text(json.dumps(_results(cite="[E1:exact_matches]")))
    assert any("H1" in p for p in ph.check_results(tmp_path))
