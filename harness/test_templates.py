import os
import pathlib
import shutil
import subprocess

TEMPLATES = pathlib.Path(__file__).parent / "templates"

# Stand-ins for the Halo image's python and halo: they log their arguments, and halo keeps a copy
# of the config it was given and creates output_dir the way a real run does.
FAKE_PYTHON = '#!/usr/bin/env bash\necho "python $*" >> "$CALLS"\nif [ "$1" = score.py ]; then echo "{}"; fi\n'
FAKE_HALO = '#!/usr/bin/env bash\necho "halo $*" >> "$CALLS"\ncp "$3" "$CALLS.config"\nmkdir -p out\n'


def test_experiment_script_gives_halo_absolute_paths(tmp_path):
    exp, bin_dir, calls = tmp_path / "exp" / "E1", tmp_path / "bin", tmp_path / "calls"
    exp.mkdir(parents=True)
    bin_dir.mkdir()
    for name in ("experiment.sh", "config.yaml"):
        shutil.copy(TEMPLATES / name, exp / name)
    for name, body in (("python", FAKE_PYTHON), ("halo", FAKE_HALO)):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls),
           "PH_EXP_DIR": str(exp)}

    subprocess.run(["bash", "experiment.sh", "r8=out/checkpoint-80"], cwd=exp, env=env, check=True)

    config = (tmp_path / "calls.config").read_text()
    assert f"- {exp}/data/train.jsonl" in config and f"output_dir: {exp}/out" in config
    assert "./data/train.jsonl" in (exp / "config.yaml").read_text()  # the hashed input stays as written
    assert calls.read_text().splitlines() == [
        "python prep_agnews.py data 4000 500",
        "halo launch sft config.abs.yaml",
        "python score.py data/heldout.jsonl r8=out/checkpoint-80",
    ]
    assert (exp / "out" / "score.json").read_text().strip() == "{}"
