#!/usr/bin/env bash
# Started detached by the API as user ph (contracts.md, Boat base VM). The EXIT trap writes the
# done line even when a variable is unset or Claude Code crashes, so the API always learns the
# run ended.
set -u
code=1
trap 'ph event done "agent exited" --code "$code"' EXIT
cd "${PH_WORK:-/work}" || exit
claude -p "$(cat BRIEF.md)" --output-format stream-json --verbose \
  --model "$PH_MODEL" --max-turns "$PH_MAX_TURNS" \
  --dangerously-skip-permissions --disallowedTools "WebFetch,WebSearch" \
  2>> agent.err | ph filter-agent >> agent.jsonl
code=${PIPESTATUS[0]}
