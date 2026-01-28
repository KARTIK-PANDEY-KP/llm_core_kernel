#!/bin/bash
set -euo pipefail

: "${DISPLAY_NUM:?DISPLAY_NUM not set}"
: "${WIDTH:?WIDTH not set}"
: "${HEIGHT:?HEIGHT not set}"

export DISPLAY=":${DISPLAY_NUM}"

DPI=96
RES="${WIDTH}x${HEIGHT}x24"
LOCK="/tmp/.X${DISPLAY_NUM}-lock"
SOCK="/tmp/.X11-unix/X${DISPLAY_NUM}"

# If lock exists, verify the server is actually alive
if [ -e "$LOCK" ] || [ -S "$SOCK" ]; then
  if xdpyinfo -display "${DISPLAY}" >/dev/null 2>&1; then
    echo "Xvfb already running on ${DISPLAY}"
    exit 0
  fi

  echo "Stale X lock/socket detected for ${DISPLAY} — cleaning up"
  rm -f "$LOCK" || true
  rm -f "$SOCK" || true
fi

echo "Starting Xvfb on ${DISPLAY} (${RES})"
Xvfb "${DISPLAY}" -ac -screen 0 "${RES}" -dpi "${DPI}" -nolisten tcp -nolisten unix &
XVFB_PID=$!

# Wait for Xvfb to become ready
timeout=10
start=$(date +%s)

until xdpyinfo -display "${DISPLAY}" >/dev/null 2>&1; do
  if [ $(( $(date +%s) - start )) -gt $timeout ]; then
    echo "Xvfb failed to start within ${timeout}s"
    echo "Xvfb PID was ${XVFB_PID}"
    kill "${XVFB_PID}" >/dev/null 2>&1 || true
    exit 1
  fi
  sleep 0.1
done

echo "Xvfb ready (pid=${XVFB_PID})"
