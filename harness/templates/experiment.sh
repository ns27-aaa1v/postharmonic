#!/usr/bin/env bash
# Prep, LoRA training and scoring for one experiment, run on the GPU box by
#   ph gpu <exp> -- bash -lc 'bash experiment.sh NAME=out/checkpoint-80 [NAME=ADAPTER_DIR ...]'
# The arguments go to score.py, which also scores the base model.
#
# Halo resolves ./ paths in the config from its own directory (/workspace), not the working
# directory, so it gets a copy with absolute paths. config.yaml stays as the agent wrote it,
# because ph hashes it as the job's input.
set -euo pipefail
dir="${PH_EXP_DIR:-$PWD}"
mkdir -p data
python prep_agnews.py data 4000 500
sed -e "s#\./data/#$dir/data/#g" -e "s#^output_dir: \./#output_dir: $dir/#" config.yaml > config.abs.yaml
halo launch sft config.abs.yaml
python score.py data/heldout.jsonl "$@" > out/score.json
