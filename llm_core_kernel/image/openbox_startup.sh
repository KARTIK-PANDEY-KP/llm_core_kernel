#!/bin/bash
set -euo pipefail

: "${DISPLAY_NUM:?DISPLAY_NUM not set}"
export DISPLAY=":${DISPLAY_NUM}"

# Give a background so it doesn't look like a broken black screen
xsetroot -solid "#222222" || true

# Start Openbox if not already running
if pgrep -x openbox >/dev/null 2>&1; then
  echo "Openbox already running"
  exit 0
fi

echo "Starting Openbox..."
openbox-session >/tmp/openbox.log 2>&1 &

# Wait briefly to ensure it attached to X
sleep 0.5
if ! pgrep -x openbox >/dev/null 2>&1; then
  echo "Openbox failed to start. Log:"
  cat /tmp/openbox.log >&2 || true
  exit 1
fi

echo "Openbox ready"
