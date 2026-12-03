#!/usr/bin/env bash
# MuJoCo Hopper dynamics experiment for one experiment, on this VM's CPU (no GPU job):
#   ph run <exp> -- bash mj.sh [--render] [CONFIG.json]
# Runs mj.py on CONFIG (default mj.json) and writes its metrics to out/<CONFIG name>.json; with
# --render also out/<CONFIG name>.mp4, one episode at the unseen friction. MuJoCo renders off-screen
# with OSMesa when the VM has it (the research image), else through GLFW under Xvfb.
set -euo pipefail
render=0
config=mj.json
for a in "$@"; do
  case $a in
    --render) render=1 ;;
    -* | *[!A-Za-z0-9._-]*) bad=1 ;;
    *.json) config=$a ;;
    *) bad=1 ;;
  esac
  if [ -n "${bad:-}" ]; then
    echo "mj.sh: bad argument '$a'; usage: mj.sh [--render] [CONFIG.json]" >&2
    exit 2
  fi
done
out="out/$(basename "$config" .json)"
mkdir -p out

# The research image has MuJoCo in /opt/ph/venv. Otherwise it is installed on first use into ph's
# cache, so runs that never simulate never download it.
py=/opt/ph/venv/bin/python
if ! "$py" -c "import mujoco, gymnasium, imageio" 2>/dev/null; then
  venv="$HOME/.cache/ph-mj/venv"
  py="$venv/bin/python"
  if ! "$py" -c "import mujoco, gymnasium, imageio" 2>/dev/null; then
    echo "mj.sh: installing MuJoCo (first use on this VM, about a minute)" >&2
    uv venv -q --python /usr/bin/python3 "$venv" >&2
    uv pip install -q --python "$py" mujoco "gymnasium[mujoco]" "imageio[ffmpeg]" numpy >&2
  fi
fi

rm -f "$out.json"
if [ "$render" = 0 ]; then
  "$py" mj.py "$config" "$out.json"
elif "$py" -c "import ctypes.util, sys; sys.exit(not ctypes.util.find_library('OSMesa'))"; then
  MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa "$py" mj.py "$config" "$out.json" "$out.mp4"
else
  if ! command -v xvfb-run >/dev/null; then
    sudo -n /opt/ph/install-sim-tools >&2 || true
  fi
  if command -v xvfb-run >/dev/null; then
    MUJOCO_GL=glfw xvfb-run -a -s "-screen 0 1280x720x24" "$py" mj.py "$config" "$out.json" "$out.mp4"
  else
    echo "mj.sh: no renderer on this VM, so this run writes metrics without a video" >&2
    "$py" mj.py "$config" "$out.json"
  fi
fi
[ -s "$out.json" ] || { echo "mj.sh: the simulation wrote no metrics" >&2; exit 1; }
cat "$out.json"
