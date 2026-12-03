#!/bin/bash
# Runs the runbook's sequence on the test box and times each step. Progress goes to stderr; scores to scores.json.
set -uo pipefail
E=/data/exp/demo
IMG=halo:hopper-1.3.0
DR=(docker run --rm -v /data:/data -w /workspace -e HF_HOME=/data/hf -e HF_DATASETS_CACHE=/data/hf/datasets -e TMPDIR=/data/tmp)

log() { echo "[$(date +%T)] $*" >&2; }
timed() {
  local s rc
  s=$(date +%s)
  "$@"
  rc=$?
  log "STEP took $(($(date +%s) - s))s rc=$rc: ${*: -1}"
  return $rc
}

log "GPU: $(nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader)"
log "docker: $(docker --version)"
log "disk: $(df -h / | tail -1)"
timed docker run --rm --gpus all ubuntu:24.04 nvidia-smi -L >&2 || log "TOOLKIT CHECK FAILED"

timed docker pull -q public.ecr.aws/whitecircle/halo:hopper-1.3.0 >&2 || { log "PULL FAILED"; exit 1; }
docker tag public.ecr.aws/whitecircle/halo:hopper-1.3.0 $IMG
log "image: $(docker image ls --format '{{.Repository}}:{{.Tag}} {{.Size}}' $IMG)"

mkdir -p /data/hf /data/tmp $E/data
timed "${DR[@]}" $IMG python $E/prep_agnews.py $E/data 4000 500 >&2 || { log "PREP FAILED"; exit 1; }
timed "${DR[@]}" --gpus all $IMG python $E/score.py $E/data/heldout.jsonl --limit 16 >&2 || log "SCORE SMOKE FAILED"

for r in 8 64; do
  timed timeout 540 "${DR[@]}" --gpus all --shm-size=16g $IMG bash -lc "halo launch sft $E/config-r$r.yaml" >&2 \
    || log "TRAIN r$r FAILED"
done

timed "${DR[@]}" --gpus all $IMG python $E/score.py $E/data/heldout.jsonl \
  r8=$E/out-r8/checkpoint-80 r64=$E/out-r64/checkpoint-80 > $E/scores.json || log "SCORE FAILED"
cat $E/scores.json >&2
log "ALL DONE"
