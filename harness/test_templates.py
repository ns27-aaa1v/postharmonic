import os
import pathlib
import shutil
import subprocess

TEMPLATES = pathlib.Path(__file__).parent / "templates"

# Stand-ins for the Halo image's python and halo: they log their arguments, and halo keeps a copy
# of the config it was given and writes a checkpoint under its output_dir the way a real run does.
# Like Halo's run_setup, it refuses an output_dir that already exists; like score.py, the fake
# fails on a NAME=ADAPTER_DIR whose directory is missing.
FAKE_PYTHON = """#!/usr/bin/env bash
echo "python $*" >> "$CALLS"
if [ "$1" = score.py ]; then
  for a in "$@"; do
    case "$a" in *=*) [ -d "${a#*=}" ] || { echo "adapter ${a#*=} missing" >&2; exit 1; } ;; esac
  done
  echo "{}"
fi
"""
FAKE_HALO = """#!/usr/bin/env bash
echo "halo $*" >> "$CALLS"
cp "$3" "$CALLS.$3"
out="$(sed -n 's/^output_dir: //p' "$3")"
if [ -e "$out" ]; then echo "output_dir $out already exists" >&2; exit 1; fi
mkdir -p "$out/checkpoint-80"
"""


def _run(tmp_path, *args, check=True):
    exp, bin_dir, calls = tmp_path / "exp" / "E1", tmp_path / "bin", tmp_path / "calls"
    if not exp.exists():
        exp.mkdir(parents=True)
        bin_dir.mkdir()
        for name in ("experiment.sh", "config.yaml"):
            shutil.copy(TEMPLATES / name, exp / name)
        for name, body in (("python", FAKE_PYTHON), ("halo", FAKE_HALO)):
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls),
           "PH_EXP_DIR": str(exp)}
    return subprocess.run(["bash", "experiment.sh", *args], cwd=exp, env=env, check=check, capture_output=True,
                          text=True)


def _experiment(tmp_path, *args):
    _run(tmp_path, *args)
    return tmp_path / "exp" / "E1", tmp_path / "calls"


def test_a_retry_replaces_the_earlier_output(tmp_path):
    _run(tmp_path, "8")
    _run(tmp_path, "8")
    assert (tmp_path / "exp" / "E1" / "out" / "r8" / "checkpoint-80").is_dir()


def test_a_single_config_retry_replaces_the_earlier_output(tmp_path):
    _run(tmp_path, "tuned=out/checkpoint-80")
    _run(tmp_path, "tuned=out/checkpoint-80")


def test_a_single_config_run_refuses_to_delete_an_earlier_sweep(tmp_path):
    _run(tmp_path, "8")
    res = _run(tmp_path, "old=out/r8/checkpoint-80", check=False)
    assert res.returncode == 2 and "sweep" in res.stderr
    assert (tmp_path / "exp" / "E1" / "out" / "r8" / "checkpoint-80").is_dir()


def test_an_unknown_argument_fails_before_any_work(tmp_path):
    res = _run(tmp_path, "8", "--no-base", check=False)
    assert res.returncode == 2 and "--no-base" in res.stderr
    assert not (tmp_path / "calls").exists()


def test_experiment_script_gives_halo_absolute_paths(tmp_path):
    exp, calls = _experiment(tmp_path, "r8=out/checkpoint-80")

    config = (tmp_path / "calls.config.abs.yaml").read_text()
    assert f"- {exp}/data/train.jsonl" in config and f"output_dir: {exp}/out" in config
    assert "./data/train.jsonl" in (exp / "config.yaml").read_text()  # the hashed input stays as written
    assert calls.read_text().splitlines() == [
        "python prep_agnews.py data 4000 500",
        "halo launch sft config.abs.yaml",
        "python score.py data/heldout.jsonl r8=out/checkpoint-80",
    ]
    assert (exp / "out" / "score.json").read_text().strip() == "{}"


def test_experiment_script_sweeps_ranks_in_one_job(tmp_path):
    (tmp_path / "exp" / "E0" / "out" / "r8" / "checkpoint-80").mkdir(parents=True)
    exp, calls = _experiment(tmp_path, "4", "16", "r8=../E0/out/r8/checkpoint-80")

    config = (tmp_path / "calls.config.r16.yaml").read_text()
    assert "lora_r: 16\n" in config and "lora_alpha: 32\n" in config
    assert f"output_dir: {exp}/out/r16\n" in config and f"- {exp}/data/train.jsonl" in config
    assert calls.read_text().splitlines() == [
        "python prep_agnews.py data 4000 500",
        "halo launch sft config.r4.yaml",
        "halo launch sft config.r16.yaml",
        ("python score.py data/heldout.jsonl r8=../E0/out/r8/checkpoint-80 r4=out/r4/checkpoint-80 "
         "r16=out/r16/checkpoint-80"),
    ]
    assert (exp / "out" / "score.json").exists()
