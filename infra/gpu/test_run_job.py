import io
import os
import pathlib
import subprocess
import sys
import tarfile

RUN_JOB = pathlib.Path(__file__).parent / "run-job"


def _call(tmp_path, command: str, stdin: bytes = b""):
    env = {**os.environ, "SSH_ORIGINAL_COMMAND": command, "PH_DATA": str(tmp_path)}
    return subprocess.run([sys.executable, str(RUN_JOB)], input=stdin, env=env, capture_output=True, check=False)


def test_rejects_anything_but_run_and_fetch(tmp_path):
    for command in ["", "bash -c id", "fetch ../x E1", "fetch run-1 E1;id", "run run-1 E1 abc -- true",
                    "run run-1 E1 60 true", "run run-1 E1 60 --"]:
        assert _call(tmp_path, command).returncode == 2, command
    assert not (tmp_path / "exp").exists()


def test_fetch_returns_a_tar_of_out(tmp_path):
    out = tmp_path / "exp" / "run-1" / "E1" / "out"
    out.mkdir(parents=True)
    (out / "score.json").write_text('{"exact": 0.86}')
    res = _call(tmp_path, "fetch run-1 E1")
    assert res.returncode == 0
    with tarfile.open(fileobj=io.BytesIO(res.stdout)) as tar:
        assert tar.extractfile("./score.json").read() == b'{"exact": 0.86}'
