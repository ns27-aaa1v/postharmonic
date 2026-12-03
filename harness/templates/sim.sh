#!/usr/bin/env bash
# Cart-pole simulation for one experiment, on this VM's CPU (no GPU job):
#   ph run <exp> -- bash sim.sh [--render] [CONFIG.json]
# Runs sim.gd on CONFIG (default sim.json) and writes its metrics to out/<CONFIG name>.json, so
# each configuration of an experiment keeps its own file. With --render it also writes the run as
# a video, out/<CONFIG name>.mp4. Godot renders only with a display, so the video comes from its
# OpenGL renderer under Xvfb, drawn by Mesa on the CPU.
set -euo pipefail
render=0
config=sim.json
for a in "$@"; do
  case $a in
    --render) render=1 ;;
    -* | *[!A-Za-z0-9._-]*) bad=1 ;;
    *.json) config=$a ;;
    *) bad=1 ;;
  esac
  if [ -n "${bad:-}" ]; then
    echo "sim.sh: bad argument '$a'; usage: sim.sh [--render] [CONFIG.json]" >&2
    exit 2
  fi
done
out="out/$(basename "$config" .json)"
mkdir -p out
# Without a project in the working directory, Godot with a display opens its Project Manager over
# the scene.
printf '%s\n' 'config_version=5' '[display]' 'window/size/viewport_width=1280' \
  'window/size/viewport_height=720' '[rendering]' 'renderer/rendering_method="gl_compatibility"' > project.godot
# Godot can exit 0 after a script error, so success is the metrics file this run wrote.
rm -f "$out.json" "$out.avi"
if [ "$render" = 0 ]; then
  godot --headless --script sim.gd -- "$config" "$out.json"
else
  rm -f "$out.mp4"
  LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a -s "-screen 0 1920x1080x24" \
    godot --rendering-driver opengl3 --write-movie "$out.avi" --script sim.gd -- "$config" "$out.json"
  ffmpeg -loglevel error -y -i "$out.avi" -an -c:v libx264 -pix_fmt yuv420p -movflags +faststart "$out.mp4"
  rm -f "$out.avi"
fi
[ -s "$out.json" ] || { echo "sim.sh: the simulation wrote no metrics" >&2; exit 1; }
cat "$out.json"
