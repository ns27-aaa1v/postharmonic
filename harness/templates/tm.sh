#!/usr/bin/env bash
# Time Machine study for one experiment, on this VM's CPU (no GPU job):
#   python3 tm.py collect [CONFIG.json]     # first, yourself: one ph web search --as-of per date into raw/
#   ph run <exp> -- bash tm.sh [CONFIG.json]
# Scores raw/*.json against CONFIG (default tm.json) and writes the dataset to out/<CONFIG name>.csv
# and .jsonl (one row per result per as_of date) and the metrics to out/<CONFIG name>.json, so each
# configuration of an experiment keeps its own files.
set -euo pipefail
config=tm.json
for a in "$@"; do
  case $a in
    -* | *[!A-Za-z0-9._-]*) bad=1 ;;
    *.json) config=$a ;;
    *) bad=1 ;;
  esac
  if [ -n "${bad:-}" ]; then
    echo "tm.sh: bad argument '$a'; usage: tm.sh [CONFIG.json]" >&2
    exit 2
  fi
done
out="out/$(basename "$config" .json)"
mkdir -p out
python3 tm.py score "$config" "$out.json"
[ -s "$out.json" ] || { echo "tm.sh: the scorer wrote no metrics" >&2; exit 1; }
cat "$out.json"
