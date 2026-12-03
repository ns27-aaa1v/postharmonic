#!/usr/bin/env bash
# Prepares a Boat VM for runs: when BOAT_BASE_SNAPSHOT is empty, and once to make that snapshot.
# Run as root from a directory that holds ph and run.sh, with PH_GPU_KEY_B64 set to the GPU
# box key, base64-encoded. Runs happen as user ph because Claude Code refuses
# --dangerously-skip-permissions as root.
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"

id ph >/dev/null 2>&1 || useradd --create-home --shell /bin/bash ph
mkdir -p /work /opt/ph /home/ph/.ssh
install -m 755 "$src/ph" "$src/run.sh" /opt/ph/
ln -sf /opt/ph/ph /usr/local/bin/ph
printf '%s' "$PH_GPU_KEY_B64" | base64 -d > /home/ph/.ssh/gpu
chmod 700 /home/ph/.ssh
chmod 600 /home/ph/.ssh/gpu
chown -R ph:ph /work /home/ph

# Boat's image installs claude for its default user; a native install under that user's home is
# not reachable by ph, so copy the binary onto the shared PATH.
if ! sudo -u ph -H bash -lc 'command -v claude' >/dev/null; then
  found="$(command -v claude || sudo -u user -H bash -lc 'command -v claude' || true)"
  [ -n "$found" ] || { echo "bootstrap: claude is not installed" >&2; exit 1; }
  install -m 755 "$(readlink -f "$found")" /usr/local/bin/claude
fi
# The cart-pole template (templates/sim.*): Godot, plus Xvfb, Mesa and ffmpeg for its video.
# Optional, so a failed download leaves a VM that still runs every other experiment.
GODOT_ZIP=Godot_v4.7-stable_linux.x86_64.zip
GODOT_SHA512=b639ca9c1ddea39bb3df89bd5283a51ca6047467abe6b25e9436566f2b2082ede633025073989ecf39c7d5d3c2493d80ea13e3af6dd5e261bbf89e462d6d2214
install_sim() {
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends unzip xvfb xauth \
    libgl1 libgl1-mesa-dri libglx-mesa0 libfontconfig1 libxcursor1 libxinerama1 libxrandr2 libxi6 ffmpeg \
    || { apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
      unzip xvfb xauth libgl1 libgl1-mesa-dri libglx-mesa0 libfontconfig1 libxcursor1 libxinerama1 \
      libxrandr2 libxi6 ffmpeg; }
  local tmp
  tmp="$(mktemp -d)"
  curl -fsSL -o "$tmp/$GODOT_ZIP" "https://github.com/godotengine/godot/releases/download/4.7-stable/$GODOT_ZIP"
  echo "$GODOT_SHA512  $tmp/$GODOT_ZIP" | sha512sum -c --quiet
  unzip -q -o "$tmp/$GODOT_ZIP" -d "$tmp"
  install -m 755 "$tmp/${GODOT_ZIP%.zip}" /usr/local/bin/godot
  rm -rf "$tmp"
}
command -v godot >/dev/null || install_sim || echo "bootstrap: the sim template's tools did not install" >&2

for tool in claude python3 ssh tar; do
  sudo -u ph -H bash -lc "command -v $tool" >/dev/null || { echo "bootstrap: $tool is not on ph's PATH" >&2; exit 1; }
done
sudo -u ph -H bash -lc 'claude --version'
