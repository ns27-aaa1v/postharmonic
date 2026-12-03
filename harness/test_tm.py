import csv
import json
import os
import pathlib
import shutil
import subprocess

TEMPLATES = pathlib.Path(__file__).parent / "templates"


def _result(url, title, acquired, snippet=""):
    return {"title": title, "url": url, "snippet": snippet, "published_at": acquired, "acquired_at": acquired}


# Three dates; support rises from 1/3 to 1/2 to 1, so the trend is positive. The 2024-07-01 file
# holds a page acquired after its as_of date, which must be dropped, and a duplicate URL.
RAW = {
    "2024-01-01": [_result("https://a/1", "Developers adopt AI assistants", "2023-12-01"),
                   _result("https://a/2", "AI coding is hype, skeptics say", "2023-11-01"),
                   _result("https://a/3", "Security risk in generated code", "2023-10-01"),
                   _result("https://a/4", "A list of editors", "2023-09-01")],
    "2024-07-01": [_result("https://b/1", "Rollout across the bank", "2024-06-01"),
                   _result("https://b/1", "Rollout across the bank", "2024-06-01"),
                   _result("https://b/2", "Adoption slows", "2024-05-01", "growth declined, a ban and a risk"),
                   _result("https://b/3", "Leaked from the future: a surge", "2024-09-01")],
    "2025-01-01": [_result("https://c/1", "Productivity boost reported", "2024-12-01"),
                   _result("https://c/2", "Adoption goes mainstream", "2024-11-01")],
}


def _exp(tmp_path, dates=RAW):
    exp = tmp_path / "E1"
    (exp / "raw").mkdir(parents=True)
    for name in ("tm.py", "tm.sh"):
        shutil.copy(TEMPLATES / name, exp / name)
    cfg = {**json.loads((TEMPLATES / "tm.json").read_text()), "as_of": sorted(RAW)}
    (exp / "study.json").write_text(json.dumps(cfg))
    for d, results in dates.items():
        (exp / "raw" / f"{d}.json").write_text(json.dumps({"as_of": d + "T00:00:00Z", "results": results}))
    return exp


def _run(exp, *args):
    return subprocess.run(["bash", "tm.sh", *args], cwd=exp, capture_output=True, text=True)


def test_scores_support_share_per_date_and_its_trend(tmp_path):
    exp = _exp(tmp_path)
    proc = _run(exp, "study.json")
    assert proc.returncode == 0, proc.stderr
    m = json.loads((exp / "out" / "study.json").read_text())
    per = {p["as_of"]: p for p in m["per_date"]}
    assert per["2024-01-01"]["support_share"] == round(1 / 3, 4)
    assert per["2024-01-01"]["n_neutral"] == 1
    assert per["2024-07-01"]["n_results"] == 2  # the duplicate and the leak are gone
    assert per["2024-07-01"]["n_after_as_of_dropped"] == 1
    assert per["2024-07-01"]["support_share"] == 0.5
    assert per["2025-01-01"]["support_share"] == 1.0
    assert (m["support_share_first"], m["support_share_latest"]) == (round(1 / 3, 4), 1.0)
    assert m["support_share_change"] == round(1.0 - round(1 / 3, 4), 4)
    assert 0.5 < m["support_share_trend"] < 0.8  # about +0.67 over one year
    rows = list(csv.DictReader(open(exp / "out" / "study.csv")))
    assert [r["as_of"] for r in rows] == sorted(r["as_of"] for r in rows)
    assert {r["as_of"] for r in rows} == set(RAW)
    assert len((exp / "out" / "study.jsonl").read_text().splitlines()) == len(rows) == 8


def test_the_same_raw_files_give_the_same_output(tmp_path):
    exp = _exp(tmp_path)
    _run(exp, "study.json")
    first = (exp / "out" / "study.json").read_bytes(), (exp / "out" / "study.csv").read_bytes()
    _run(exp, "study.json")
    assert ((exp / "out" / "study.json").read_bytes(), (exp / "out" / "study.csv").read_bytes()) == first


def test_one_date_with_a_side_writes_no_metrics(tmp_path):
    exp = _exp(tmp_path, {"2024-01-01": RAW["2024-01-01"]})
    proc = _run(exp, "study.json")
    assert proc.returncode == 1
    assert "no trend" in proc.stderr
    assert not (exp / "out" / "study.json").exists()


def test_tm_rejects_an_unknown_option(tmp_path):
    proc = _run(_exp(tmp_path), "--render")
    assert proc.returncode == 2 and "bad argument" in proc.stderr


def test_collect_saves_one_search_per_date(tmp_path):
    exp = _exp(tmp_path, {})
    web, bin_dir = tmp_path / "web", tmp_path / "bin"
    web.mkdir()
    bin_dir.mkdir()
    # A stand-in for ph web search: writes the response where ph does and prints its path first.
    (bin_dir / "ph").write_text(f"""#!/usr/bin/env bash
n=$(ls {web} | wc -l); f={web}/W$((n + 1)).json
echo '{{"as_of": "'"$5"'T00:00:00Z", "results": []}}' > "$f"
echo "$f: 0 results, as of $5"
""")
    (bin_dir / "ph").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    proc = subprocess.run(["python3", "tm.py", "collect", "study.json"], cwd=exp, env=env, capture_output=True,
                          text=True)
    assert proc.returncode == 0, proc.stderr
    assert sorted(p.stem for p in (exp / "raw").glob("*.json")) == sorted(RAW)
    assert json.loads((exp / "raw" / "2024-07-01.json").read_text())["as_of"].startswith("2024-07-01")
