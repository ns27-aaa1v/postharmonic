import base64
import hashlib
import hmac
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import time

RUN_JOB = pathlib.Path(__file__).parent / "run-job"
SECRET = b"test-secret"


def _load():
    loader = importlib.machinery.SourceFileLoader("run_job", str(RUN_JOB))
    spec = importlib.util.spec_from_loader("run_job", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _env(tmp_path, command: str, **extra):
    secret = tmp_path / "job.secret"
    secret.write_bytes(SECRET)
    return {**os.environ, "SSH_ORIGINAL_COMMAND": command, "PH_DATA": str(tmp_path / "data"),
            "PH_JOB_SECRET_FILE": str(secret), "PH_GPU_COUNT": "4", **extra}


def _call(tmp_path, command: str, stdin: bytes = b"", **extra):
    return subprocess.run([sys.executable, str(RUN_JOB)], input=stdin, env=_env(tmp_path, command, **extra),
                          capture_output=True, check=False)


def mint(claims: dict, secret: bytes = SECRET) -> str:
    """The reference token minting the API must match."""
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    sig = hmac.new(secret, payload.encode(), hashlib.sha256).digest()
    return payload + "." + base64.urlsafe_b64encode(sig).rstrip(b"=").decode()


def _claims(**over):
    return {"job": "J1", "run": "run-1", "exp": "E1", "dev": [0], "mem": 0.25, "timeout": 600,
            "exp_at": time.time() + 600, **over}


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_rejects_unknown_and_malformed_commands(tmp_path):
    for command in ["", "bash -c id", "fetch ../x E1", "fetch run-1 E1;id", "run run-1 E1 abc -- true",
                    "run run-1 E1 60 true", "run run-1 E1 60 --", "job tok", "job tok true",
                    "put run-1", "put ../x d", "put run-1 d extra",
                    "get run-1", "get ../x d", "get run-1 .d"]:
        assert _call(tmp_path, command).returncode == 2, command
    assert not (tmp_path / "data" / "exp").exists()


def test_fetch_returns_a_tar_of_out(tmp_path):
    out = tmp_path / "data" / "exp" / "run-1" / "E1" / "out"
    out.mkdir(parents=True)
    (out / "score.json").write_text('{"exact": 0.86}')
    res = _call(tmp_path, "fetch run-1 E1")
    assert res.returncode == 0
    with tarfile.open(fileobj=io.BytesIO(res.stdout)) as tar:
        assert tar.extractfile("./score.json").read() == b'{"exact": 0.86}'


def test_valid_token_verifies(tmp_path, monkeypatch):
    for k, v in _env(tmp_path, "").items():
        monkeypatch.setenv(k, v)
    mod = _load()
    assert mod.verify_token(mint(_claims()))["job"] == "J1"
    assert mod.verify_token(mint(_claims(dev=[2, 3], mem=1.0)))["dev"] == [2, 3]


def test_bad_tokens_are_refused(tmp_path, monkeypatch):
    for k, v in _env(tmp_path, "").items():
        monkeypatch.setenv(k, v)
    mod = _load()
    bad = [
        mint(_claims(), secret=b"other"),             # forged
        mint(_claims(exp_at=time.time() - 1)),        # expired
        mint(_claims(dev=[4])),                       # outside the box's 4 GPUs
        mint(_claims(dev=[])),
        mint(_claims(dev=[0, 0])),
        mint(_claims(dev=[True])),
        mint(_claims(mem=0)),
        mint(_claims(mem=1.5)),
        mint(_claims(timeout=99999)),
        mint(_claims(run="../x")),
        mint({k: v for k, v in _claims().items() if k != "job"}),
        "not-a-token",
        mint(_claims()) + "x",
    ]
    for token in bad:
        assert mod.verify_token(token) is None, token


def test_job_with_bad_token_runs_nothing(tmp_path):
    token = mint(_claims(), secret=b"other")
    res = _call(tmp_path, f"job {token} -- nvidia-smi")
    assert res.returncode == 3
    assert not (tmp_path / "data" / "exp").exists()


def test_put_unpacks_a_dataset(tmp_path):
    res = _call(tmp_path, "put run-1 hopper_rand", stdin=_tar({"shard0.npz": b"abc", "meta.json": b"{}"}))
    assert res.returncode == 0, res.stderr
    d = tmp_path / "data" / "shared" / "run-1" / "hopper_rand"
    assert (d / "shard0.npz").read_bytes() == b"abc"


def test_put_refuses_escape_overwrite_and_size(tmp_path):
    assert _call(tmp_path, "put run-1 x", stdin=_tar({"../evil": b"x"})).returncode == 4
    assert not (tmp_path / "data" / "shared" / "evil").exists()
    assert not (tmp_path / "data" / "shared" / "run-1" / "x").exists()
    assert _call(tmp_path, "put run-1 ok", stdin=_tar({"a": b"1"})).returncode == 0
    assert _call(tmp_path, "put run-1 ok", stdin=_tar({"a": b"2"})).returncode == 4
    big = _call(tmp_path, "put run-1 big", stdin=_tar({"a": b"x" * 4096}), PH_PUT_CAP_BYTES="1024")
    assert big.returncode == 4
    leftovers = [p.name for p in (tmp_path / "data" / "shared" / "run-1").iterdir()]
    assert sorted(leftovers) == ["ok"]


def test_get_returns_a_put_dataset_and_refuses_missing(tmp_path):
    assert _call(tmp_path, "put run-1 ds", stdin=_tar({"shard0.npz": b"abc"})).returncode == 0
    res = _call(tmp_path, "get run-1 ds")
    assert res.returncode == 0, res.stderr
    with tarfile.open(fileobj=io.BytesIO(res.stdout)) as tar:
        assert tar.extractfile("./shard0.npz").read() == b"abc"
    assert _call(tmp_path, "get run-1 nope").returncode == 5
    assert not (tmp_path / "data" / "shared" / "run-1" / "nope").exists()
