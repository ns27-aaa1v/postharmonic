# Halo LoRA SFT on one Verda GPU: runbook

Checked on 3 December 2026 against Halo v1.3.0 (released 1 December; `main` at `1b236ce` differs from the tag only in RL, eval-runner and kernel code, not in SFT), the Halo docs, the Verda docs, Verda's public API and the `verda` SDK 1.25.0. Sources are linked inline; repo paths refer to the Halo or SDK source at those versions. Estimates are marked as estimates, and nothing here has run on a GPU yet.

## Summary

| Question | Answer |
|---|---|
| GPU and image | H100 with `public.ecr.aws/whitecircle/halo:hopper-1.3.0` (validated). An A100 takes `:blackwell-1.3.0` for single-GPU LoRA only, marked "not validated". |
| Image size | 14.6 GB compressed (hopper), about 30–32 GB on disk. Pull it once at box setup, never in the demo path. |
| Config | Adapt `examples/sft/qwen3/qwen3-4b-ultrachat-lora.yaml` to Qwen3-0.6B; full config below. |
| Data | JSONL, one conversation per row under `prompt`: `[{"role": "user", ...}, {"role": "assistant", ...}]`. |
| Cap | `max_steps`. Halo has no wall-clock cap, so wrap the container in `timeout`. |
| Outputs | Log: `<output_dir>/log/run.log`. Adapter and `trainer_state.json`: `<output_dir>/checkpoint-<step>/`, written only by `save_strategy`. |
| Scoring | No Halo tool scores SFT accuracy. Run a short transformers + peft script in the same container (below; not yet run). |
| Ray or launcher config | None. One process runs as plain `python`. |
| Verda | `1H100.80S.30V` at $5.508/h or `1A100.22V` at $2.545/h, billed in 10-minute blocks. The `-docker` OS images ship Docker; check the GPU runtime with one command. |
| Demo question | Does LoRA rank change how well Qwen3-0.6B learns news-topic classification from 4,000 AG News examples? Base vs r=8 vs r=64 on 500 held-out rows. |

## 1. Image and `docker run`

### Which tag

| GPU | Tag | Status |
|---|---|---|
| H100 / H200 | `halo:hopper` (pin `hopper-1.3.0`) | Validated; FA3 + FA2 |
| B200 / B300 | `halo:blackwell` (pin `blackwell-1.3.0`) | Validated; FA4 + FA2 |
| A100, RTX 3090 / 4090 | `halo:blackwell` | Single-GPU LoRA/QLoRA only; FA2 or SDPA; no DeepEP; not validated |

Source: [installation.md, "Get the image"](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/installation.md#2-get-the-image) and [supported-matrix.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/supported-matrix.md). The `whitehalo` launcher maps compute capability 8.x (A100) to `blackwell` with the flag `UNVALIDATED_LEGACY` and 9.x (H100) to `hopper` as validated (`packages/whitehalo/src/whitehalo/probe.py`, `recommend_arch_for_compute_cap`).

**Prefer H100**, because it is the validated path. Use the A100 only if no H100 is available.

The images live on Amazon ECR Public and pull anonymously. There is no `latest` tag. `:hopper` and `:blackwell` move with each release, and `-1.3.0` pins it.

```bash
docker pull public.ecr.aws/whitecircle/halo:hopper-1.3.0
docker tag  public.ecr.aws/whitecircle/halo:hopper-1.3.0 halo:hopper-1.3.0
```

### Size and pull time

Compressed sizes, summed from the registry manifests today:

| Tag | Compressed |
|---|---|
| `hopper-1.3.0` | 14.6 GB |
| `blackwell-1.3.0` | 14.3 GB |
| `vllm-0.32.0-1.3.0` (not needed) | 9.5 GB |

On disk "either training image is ~30–32 GB" ([agent-docs/infrastructure/docker.md](https://github.com/whitecircle/halo/blob/v1.3.0/agent-docs/infrastructure/docker.md)). Pull time was not measured. Downloading 14.6 GB and extracting about 31 GB is an estimated 5–15 minutes, so the box setup script pulls it, and the 12:30 smoke job confirms it is there.

### Host requirements

- NVIDIA driver R580 or newer, Docker with the NVIDIA Container Toolkit, x86_64 ([installation.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/installation.md)).
- The image carries the Halo source in `/workspace`: the Dockerfile copies `halo/`, `scripts/`, `examples/`, `jinja-templates/` and `launcher-configs/` there and installs it editable (`Dockerfile`, lines 326–337). **The GPU box needs no Halo checkout.** Mount only the experiment directory and a cache.
- Neither Qwen3-0.6B nor `fancyzhx/ag_news` is gated (Hub API, `gated: false`), so no `HF_TOKEN` is needed.

### The command `ph gpu` should run

```bash
# On the GPU box. /data is the large disk; /data/exp/<id> is what ph syncs.
timeout 540 docker run --rm --gpus all \
  --shm-size=16g \
  -e HF_HOME=/data/hf -e HF_DATASETS_CACHE=/data/hf/datasets -e TMPDIR=/data/tmp \
  -v /data:/data -w /workspace \
  halo:hopper-1.3.0 \
  bash -lc "halo launch sft /data/exp/<id>/config.yaml"
```

Why each flag is there:

- `--ipc=host` and both ulimits serve NCCL across GPUs, a rollout server and the RL sandbox. "If you run one process on one GPU, you need none of them" ([installation.md, "Start a container"](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/installation.md#5-start-a-container)).
- `--shm-size` is needed only when DataLoader workers' batches outgrow Docker's 64 MB `/dev/shm`; a worker that does not fit logs `unable to allocate shared memory(shm)` and the run hangs ([docker.md](https://github.com/whitecircle/halo/blob/v1.3.0/agent-docs/infrastructure/docker.md#standard-training-launch)). 16 GB covers two workers with room to spare.
- `bash -lc` because only the login shell exports `TORCH_CUDA_ARCH_LIST` (docker.md); the docs launch detached runs the same way.
- `HF_HOME` on the mounted disk keeps the model and dataset cached between runs, so only the first run downloads them.
- `timeout 540` because nothing in Halo caps wall-clock time.

`whitehalo` (PyPI 1.3.0, Python 3.12+, no torch) can write these flags for you: `uvx whitehalo doctor` checks the driver floor, toolkit, disk and GPU architecture, and `uvx whitehalo setup` pulls and retags the right image ([whitehalo.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/whitehalo.md)). Run `doctor` and `setup` in the GPU box setup script. For the job itself the plain `docker run` above is simpler, because `whitehalo launch` mounts only `./checkpoints` and needs `--mount` for any data outside a Halo checkout.

## 2. The LoRA SFT config

### Starting point

The smallest single-GPU LoRA example that ships is [`examples/sft/qwen3/qwen3-4b-ultrachat-lora.yaml`](https://github.com/whitecircle/halo/blob/v1.3.0/examples/sft/qwen3/qwen3-4b-ultrachat-lora.yaml): Qwen3-4B-Instruct-2507 on UltraChat, 25.4 GiB peak, one full epoch of 200K rows. That is far over 10 minutes.

No sub-1B example ships, but Qwen3-0.6B is Halo's own small test model: "LoRA ran on release checkpoints for … Qwen3-0.6B" ([supported-matrix.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/supported-matrix.md)), and `tests/gpu/data/test_tree_packing_e2e.py` trains it through `scripts/training/sft.py`.

### Data format

One row is one conversation under the column named by `conversation_field` (default `prompt`). Local JSON/JSONL, Parquet, CSV or a `save_to_disk` directory all load; write a local path as absolute or `./…`, because a bare `org/name` is read as a Hub ID ([data.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/data.md)).

```jsonl
{"prompt": [{"role": "user", "content": "Classify the topic ... Sci/Tech.\n\n<article>"}, {"role": "assistant", "content": "Sports"}]}
```

A row longer than `max_length` is dropped, not truncated ([sft.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/training-methods/sft.md)).

### `config.yaml` for the demo

```yaml
model_name_or_path: Qwen/Qwen3-0.6B

dataset:
- /data/exp/<id>/data/train.jsonl
conversation_field: prompt
assistant_message_template: "<|im_start|>assistant\n"
test_size: 0.05            # 200 rows for eval_loss; the accuracy set is separate

use_peft: true
lora_r: 16                 # the swept variable
lora_alpha: 32             # keep alpha = 2r so only capacity changes
lora_target_modules: [q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj]

max_steps: 80              # about one epoch; see "Step count" below
per_device_train_batch_size: 2
per_device_eval_batch_size: 2
gradient_accumulation_steps: 1
learning_rate: 2.0e-04
lr_scheduler_type: cosine
warmup_steps: 5
gradient_checkpointing_kwargs:
  use_reentrant: false

max_length: 2048
packing: true

output_dir: /data/exp/<id>/out
eval_on_start: true        # step-0 eval = the base model, since LoRA's B starts at zero
eval_strategy: steps
eval_steps: 80             # = max_steps, so the final step is evaluated
save_strategy: steps
save_steps: 80             # = max_steps, so the final adapter is saved
save_only_model: true

logging_steps: 5
logging_first_step: true
report_to: none
dataloader_num_workers: 2
```

Points that decide whether this works:

- **The final adapter exists only if `save_strategy` writes it.** Halo's `run_trainer` (`halo/entrypoints/script.py`) calls `trainer.train()` and never `save_model()`. Setting `save_steps` equal to `max_steps` makes the last step a save step.
- **`eval_steps` equal to `max_steps`** gives the final eval, and `eval_on_start: true` gives the step-0 eval. PEFT initialises LoRA's B matrix to zero, so step 0 is exactly the base model. That yields base vs tuned held-out loss with no extra tooling. `eval_on_start` is a standard trainer field that Halo already sets itself for MTP runs (`scripts/training/sft.py`, line 515); passing it from YAML has not been run.
- **`assistant_message_template` must byte-match** what the chat template renders at the start of an assistant turn, or completion-only masking misses the row and the loss stays flat; each miss logs "Could not find response key" ([sft.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/training-methods/sft.md)). Qwen3-0.6B is a hybrid-thinking release: its template renders the final assistant turn as `<|im_start|>assistant\n<think>\n\n</think>\n\nSports`, and the same empty think block opens generation when scoring with `enable_thinking=False`, so training and scoring match. Set `log_decoded_samples: true` on the smoke run to see one rendered row.
- **`report_to: none`.** The shipped example sets `report_to: wandb`, which fails without `WANDB_API_KEY` ([quickstart.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/quickstart.md)).
- LoRA must not target `lm_head` or `embed_tokens` on Qwen3-0.6B, whose two are tied ([agent-docs/optimization/peft.md](https://github.com/whitecircle/halo/blob/v1.3.0/agent-docs/optimization/peft.md#tied-embedding-pairs)). The list above leaves them out.

### Step count

Measured today with Qwen3-0.6B's tokenizer on 200 rows from `prep_agnews.py`: a rendered row averages 91 tokens, the longest 196, so `max_length: 2048` drops nothing. 3,800 training rows (after the 5% eval split) are about 345K tokens, or about 170 packed 2,048-token blocks. At batch 2 one epoch is about 85 steps, so `max_steps: 80` is one pass over the data. Training time per step on an H100 was not measured.

### Smoke flags

The docs' smoke override is `--max_steps=5 --save_strategy=no --report_to=none` ([sft.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/training-methods/sft.md)). Overrides ride after the config path: `halo launch sft config.yaml --max_steps=5 --save_strategy=no`. `dataset` can only be set in the YAML ([quickstart.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/quickstart.md)).

### Where results land

| What | Path |
|---|---|
| Console, including `{'loss': …}` lines every `logging_steps` | `<output_dir>/log/run.log`, written by rank 0 ([monitoring.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/monitoring.md)) |
| LoRA adapter | `<output_dir>/checkpoint-80/adapter_model.safetensors` and `adapter_config.json` ([checkpoints.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/checkpoints.md)) |
| Loss and eval-loss history as JSON | `<output_dir>/checkpoint-80/trainer_state.json`, key `log_history`. A step directory without it is an incomplete save. |

For `ph` events, read `log_history` from `trainer_state.json` rather than parsing `run.log`: it is structured and holds `loss`, `eval_loss` and `step`.

## 3. Scoring base vs fine-tuned

Halo has no held-out accuracy tool for SFT. `halo run --list` covers checkpoint tools, data prep, batched generation against an endpoint, and `eval-env`, which scores RL environments over an OpenAI-compatible endpoint. `generate_eval_examples` only logs sample generations ([cli.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/cli.md), [monitoring.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/monitoring.md)).

The fastest path is a short script in the same container. The image pins transformers 5.24.1, peft 0.22.0 and trl 1.14.2 (`uv.lock`), and a LoRA run "saves an adapter. Load it with `PeftModel.from_pretrained`" ([quickstart.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/quickstart.md)). 500 rows at 8 new tokens on a 0.6B model is an estimated well under a minute per model on an H100.

vLLM with the LoRA was rejected: it needs the separate 9.5 GB `vllm-0.32.0-1.3.0` image and a server start, which costs more than it saves for 500 short answers.

The secondary metric is free: `eval_loss` at step 0 (base) and at the last step, from `trainer_state.json`.

### `prep_agnews.py`

Writes `train.jsonl` (conversations) and `heldout.jsonl` (prompt and label). Held-out rows come from AG News's test split, so none can leak from training.

```python
"""Write AG News as Halo SFT data: train.jsonl (conversations) and heldout.jsonl (prompt + label).

Usage: python prep_agnews.py OUT_DIR [N_TRAIN] [N_HELDOUT]
"""

import json
import sys

from datasets import load_dataset

LABELS = ["World", "Sports", "Business", "Sci/Tech"]
PROMPT = (
    "Classify the topic of this news article. "
    "Answer with exactly one of: World, Sports, Business, Sci/Tech.\n\n{text}"
)


def main(out_dir: str, n_train: int = 4000, n_heldout: int = 500, seed: int = 0) -> None:
    ds = load_dataset("fancyzhx/ag_news")
    # Held-out rows come from the test split, so no training row can leak into scoring.
    train = ds["train"].shuffle(seed=seed).select(range(n_train))
    heldout = ds["test"].shuffle(seed=seed).select(range(n_heldout))
    with open(f"{out_dir}/train.jsonl", "w") as f:
        for r in train:
            convo = [
                {"role": "user", "content": PROMPT.format(text=r["text"])},
                {"role": "assistant", "content": LABELS[r["label"]]},
            ]
            f.write(json.dumps({"prompt": convo}) + "\n")
    with open(f"{out_dir}/heldout.jsonl", "w") as f:
        for r in heldout:
            f.write(json.dumps({"prompt": PROMPT.format(text=r["text"]), "label": LABELS[r["label"]]}) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:]))
```

### `score.py`

Prints exact-match and lenient accuracy for the base model and each adapter. Exact match measures whether the model answers in the label format; lenient takes the first label keyword in the answer, so the base model is not marked wrong for "The topic is Sports".

```python
"""Score the base model and any LoRA adapters on held-out AG News rows. Prints one JSON object.

Usage: python score.py HELDOUT_JSONL [NAME=ADAPTER_DIR ...] [--base MODEL] [--limit N]
"""

import argparse
import json

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

LABELS = ["World", "Sports", "Business", "Sci/Tech"]
# Lenient parse: the label whose keyword appears first, so the base model is not marked wrong for "The topic is Sports".
KEYWORDS = {"World": ["world"], "Sports": ["sport"], "Business": ["business"], "Sci/Tech": ["sci", "tech"]}


def parse(answer: str) -> str | None:
    text = answer.lower()
    hits = [(text.find(k), label) for label, keys in KEYWORDS.items() for k in keys if k in text]
    return min(hits)[1] if hits else None


def predict(model, tok, prompts: list[str], batch_size: int = 64) -> list[str]:
    out = []
    for i in range(0, len(prompts), batch_size):
        texts = [
            tok.apply_chat_template(
                [{"role": "user", "content": p}], tokenize=False, add_generation_prompt=True, enable_thinking=False
            )
            for p in prompts[i : i + batch_size]
        ]
        enc = tok(texts, return_tensors="pt", padding=True).to(model.device)
        with torch.no_grad():
            gen = model.generate(**enc, max_new_tokens=8, do_sample=False)
        out += tok.batch_decode(gen[:, enc["input_ids"].shape[1] :], skip_special_tokens=True)
    return out


def score(model, tok, rows: list[dict]) -> dict:
    answers = predict(model, tok, [r["prompt"] for r in rows])
    n = len(rows)
    return {
        "exact": sum(a.strip() == r["label"] for a, r in zip(answers, rows)) / n,
        "lenient": sum(parse(a) == r["label"] for a, r in zip(answers, rows)) / n,
        "samples": answers[:3],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("heldout")
    ap.add_argument("adapters", nargs="*", help="NAME=ADAPTER_DIR")
    ap.add_argument("--base", default="Qwen/Qwen3-0.6B")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()

    rows = [json.loads(line) for line in open(args.heldout)][: args.limit]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(args.base, padding_side="left")

    def load_base():
        return AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.bfloat16).to(device).eval()

    results = {"n": len(rows), "base": score(load_base(), tok, rows)}
    for spec in args.adapters:
        name, path = spec.split("=", 1)
        results[name] = score(PeftModel.from_pretrained(load_base(), path).eval(), tok, rows)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
```

### What ran and what did not

`prep_agnews.py` ran today on CPU with the image's pinned library versions (transformers 5.24.1, peft 0.22.0) and wrote rows in the format shown above. Rendering those rows through Qwen3-0.6B's chat template produced `…<|im_start|>assistant\n<think>\n\n</think>\n\nWorld<|im_end|>`, which confirms the masking marker and the think-block behaviour described in section 2.

`score.py` has **not** run. The CPU smoke test was stopped for low memory on the workstation before it loaded the model. Run it first with `--limit 16` and no adapters at the 12:30 checkpoint.

On this workstation the first download of `Qwen/Qwen3-0.6B` failed on Hugging Face's Xet CDN (`CAS Client Error … error sending request`). If the GPU box hits the same error, add `-e HF_HUB_DISABLE_XET=1` to `docker run`; whether that fixes it was not confirmed here.

## 4. Ray and launcher config

None for this run. `halo launch` uses plain `python` for one process, `torchrun` only for `--nproc` above 1, and `accelerate launch` only with `--accelerate` ([cli.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/cli.md)). "Without -n the run uses one GPU, however many the container sees" ([quickstart.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/quickstart.md)). Ray appears only in async GRPO with environments, which needs "trainer + vLLM + Ray" ([quickstart.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/quickstart.md), [async-grpo-environments.md](https://github.com/whitecircle/halo/blob/v1.3.0/human-docs/training-methods/async-grpo-environments.md)).

## 5. Verda GPU instance

### Types and prices

From Verda's public `GET https://api.verda.com/v1/instance-types` today. **Prices are in USD**, not EUR.

| Type | GPU | vCPU / RAM | On-demand | Spot |
|---|---|---|---|---|
| `1H100.80S.30V` | H100 80 GB SXM | 30 / 120 GB | $5.508/h | $2.754/h |
| `1H100.80S.32V` | H100 80 GB SXM | 32 / 170 GB | $5.508/h | $2.754/h |
| `1A100.22V` | A100 80 GB | 22 / 120 GB | $2.545/h | $1.273/h |
| `1A100.40S.22V` | A100 40 GB | 22 / 120 GB | $1.759/h | $0.880/h |

Both 80 GB types are listed for FIN-01, FIN-02, FIN-03 and us-southwest-1. An A100 minute is $0.042 and an H100 minute $0.092. The spec's price of 1 credit (€0.10) per GPU minute keeps its margin on an A100 but leaves almost none on an H100.

On-demand billing runs in "pre-paid 10-minute increments", and an instance terminated before its billed period ends is refunded the unused part ([create-an-instance](https://docs.verda.com/instances/create-an-instance/)). Spot instances "can be evicted by Verda at any point without warning", so the warm demo box is on-demand.

Live stock needs credentials (the availability endpoint returns 401 without them) and was not checked:

```bash
verda availability --location FIN-01
```

```python
verda.instances.is_available("1H100.80S.30V", location_code="FIN-01")
```

### OS image: Docker and the NVIDIA runtime

Each type's `supported_os` list in the same API response includes Docker images such as `ubuntu-24.04-cuda-13.0-open-docker`, `24.04.cuda13.4.docker` and `26.04.cuda13.4.docker`. Verda's CLI docs use `ubuntu-24.04-cuda-13.0-open-docker` in their example ([CLI instances](https://docs.verda.com/developer-tools/verda-cli/reference/instances/)), and `verda images --type 1H100.80S.30V` lists what a type accepts.

- **Docker:** the SkyPilot integration page describes `ubuntu-24.04-cuda-12.8-open-docker` as "Ubuntu 24.04 with CUDA 12.8 and Docker pre-installed" ([SkyPilot](https://docs.verda.com/developer-tools/integrations/skypilot/)).
- **NVIDIA Container Toolkit:** no instance page states it outright. Verda's own [model registry tutorial](https://docs.verda.com/serverless-containers/tutorials/guide-model-registry/) runs `docker run --rm --gpus all` on a GPU instance created from a "CUDA 13.1, Docker" image, tested on A100 and B200, which works only with the toolkit present. Confirm on the box with `docker run --rm --gpus all ubuntu nvidia-smi`, or with `uvx whitehalo doctor`.
- **Driver:** Halo needs R580 or newer. CUDA 13.0 requires a 580-series driver, so pick a CUDA 13.x Docker image and check `nvidia-smi`.

Give the OS volume at least 200 GB: the image is about 31 GB extracted plus its compressed layers during the pull, then the Hugging Face cache and checkpoints.

SSH in as `root` ([connecting](https://docs.verda.com/instances/connecting-to-your-instance/)).

### Create the box with the Python SDK

`pip install verda` (1.25.0, 25 November 2026). Credentials come from `VERDA_CLIENT_ID` and `VERDA_CLIENT_SECRET` ([sdk-python README](https://github.com/verda-cloud/sdk-python)). Method names below are from `verda/instances/_instances.py`, `verda/ssh_keys` and `verda/startup_scripts` in the SDK repo.

```python
import os, time
from verda import VerdaClient
from verda.constants import InstanceStatus

v = VerdaClient(os.environ["VERDA_CLIENT_ID"], os.environ["VERDA_CLIENT_SECRET"])

key = v.ssh_keys.create("postharmonic-gpu", open(os.path.expanduser("~/.ssh/ph_gpu.pub")).read())
setup = v.startup_scripts.create("halo-pull", """#!/bin/bash
mkdir -p /data/hf /data/tmp /data/exp
docker pull public.ecr.aws/whitecircle/halo:hopper-1.3.0
docker tag public.ecr.aws/whitecircle/halo:hopper-1.3.0 halo:hopper-1.3.0
""")

assert v.instances.is_available("1H100.80S.30V", location_code="FIN-01")
inst = v.instances.create(
    instance_type="1H100.80S.30V",
    image="ubuntu-24.04-cuda-13.0-open-docker",
    hostname="ph-gpu",
    description="postharmonic GPU box",
    ssh_key_ids=[key.id],
    location="FIN-01",
    startup_script_id=setup.id,
    os_volume={"name": "ph-gpu-os", "size": 200},
)
while inst.status != InstanceStatus.RUNNING:
    time.sleep(5)
    inst = v.instances.get_by_id(inst.id)
print(inst.ip)
```

`create()` waits by default until the instance leaves `ordered`, up to 180 s (`wait_for_status`, `max_wait_time`). A startup script runs once, at first boot. The paths above put `/data` on the OS disk; an attached volume would need mounting first.

### Or with the CLI

```bash
curl -sSL https://raw.githubusercontent.com/verda-cloud/verda-cli/main/scripts/install.sh | sh
verda auth login                      # or export VERDA_CLIENT_ID / VERDA_CLIENT_SECRET
verda ssh-key add                     # prompts for a name and the public key
verda startup-script add              # prompts for a name and the script
verda vm create --kind gpu --instance-type 1H100.80S.30V --location FIN-01 \
  --os ubuntu-24.04-cuda-13.0-open-docker --os-volume-size 200 \
  --hostname ph-gpu --wait
verda ssh ph-gpu
```

Sources: [CLI overview](https://docs.verda.com/developer-tools/verda-cli/), [CLI instances](https://docs.verda.com/developer-tools/verda-cli/reference/instances/), [CLI SSH keys and startup scripts](https://docs.verda.com/developer-tools/verda-cli/reference/ssh-keys-and-startup-scripts/). The `ssh-key add` and `startup-script add` commands prompt; the docs show no flags for them, so scripted setup should use the SDK.

## 6. The demo research question

> Does LoRA rank change how well Qwen3-0.6B learns news-topic classification from 4,000 labelled examples?

| | |
|---|---|
| Model | `Qwen/Qwen3-0.6B` (not gated) |
| Data | `fancyzhx/ag_news` (not gated): 4,000 training rows from `train`, 500 held-out rows from `test`, 4 balanced classes |
| Conditions | Base model (no training), LoRA r=8, LoRA r=64; alpha = 2r; everything else fixed |
| Primary metric | Exact-match and lenient accuracy on the 500 held-out rows (`score.py`) |
| Secondary metric | Held-out `eval_loss`, step 0 vs last step, from `trainer_state.json` |
| Hypotheses | H1: LoRA SFT beats the base model on exact match. H2: r=64 beats r=8 by more than 2 points. |

It suits the demo for three reasons. The result is a number per condition, so the findings page gets a bar chart. The comparison is the kind the literature map can cite (rank studies in LoRA papers). And either outcome for H2 is a finding: if rank barely matters, the report says so.

### Time budget (estimates)

None of these were measured on a GPU. Run the whole sequence once at the 12:30 checkpoint, which also fills the model and dataset caches.

| Step | Estimate |
|---|---|
| Data prep | under 30 s |
| Per LoRA run: container start, imports, model load, tokenize and pack | 1–2 min |
| Per LoRA run: 80 steps plus two evals on 200 rows | under 1 min |
| Scoring: base and two adapters on 500 rows | 1–2 min |
| Total for two runs | about 5–8 min |

The first run on a fresh box also downloads Qwen3-0.6B (1.5 GB).

If the first warm run shows the two-run plan over budget, drop to one condition (r=16) against the base, which keeps H1 and the chart.

## Run order on the box

`$E` holds `prep_agnews.py`, `score.py`, `config-r8.yaml` and `config-r64.yaml`. Each config is the one above with `<id>` set to `demo`, and with its own `lora_r`, `lora_alpha` and `output_dir` (`$E/out-r8`, `$E/out-r64`).

```bash
E=/data/exp/demo; mkdir -p $E/data
# 1. Data (seconds; runs in the image, which has datasets installed)
docker run --rm -v /data:/data -e HF_HOME=/data/hf -w /workspace halo:hopper-1.3.0 \
  python $E/prep_agnews.py $E/data 4000 500
# 2. Two LoRA runs
for r in 8 64; do
  timeout 540 docker run --rm --gpus all --shm-size=16g -v /data:/data -w /workspace \
    -e HF_HOME=/data/hf -e HF_DATASETS_CACHE=/data/hf/datasets -e TMPDIR=/data/tmp \
    halo:hopper-1.3.0 bash -lc "halo launch sft $E/config-r$r.yaml"
done
# 3. Score base and both adapters
docker run --rm --gpus all -v /data:/data -e HF_HOME=/data/hf -w /workspace halo:hopper-1.3.0 \
  python $E/score.py $E/data/heldout.jsonl r8=$E/out-r8/checkpoint-80 r64=$E/out-r64/checkpoint-80
```

## Not verified today

- Pull time for the 14.6 GB image on a Verda box.
- Live H100 and A100 stock (needs credentials).
- Whether the Verda Docker images ship the NVIDIA Container Toolkit; the evidence is indirect (a Verda tutorial running `--gpus all`).
- A Halo GPU run of this config, including `eval_on_start` from YAML and Qwen3-0.6B on the A100 image.
- `score.py`, including the transformers 5 `dtype=` argument and loading a Halo-saved adapter with `PeftModel.from_pretrained`.
