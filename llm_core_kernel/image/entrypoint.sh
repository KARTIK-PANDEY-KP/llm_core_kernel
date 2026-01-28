#!/bin/bash
set -euo pipefail

: "${DISPLAY_NUM:=1}"
: "${CRIU_PORT:=8080}"
: "${API_PORT:=8082}"
: "${CRIU_CHECKPOINT_DIR:=/data/criu_checkpoints}"

export DISPLAY=":${DISPLAY_NUM}"

# Start virtual display (X server)
./xvfb_startup.sh

# Start window manager
./openbox_startup.sh

# Start VNC
echo "Starting VNC on port 5900..."
mkdir -p ~/.vnc
if [ ! -f ~/.vnc/passwd ]; then
  x11vnc -storepasswd vnc ~/.vnc/passwd >/dev/null 2>&1
fi

x11vnc \
  -display "${DISPLAY}" \
  -forever -shared \
  -rfbauth ~/.vnc/passwd \
  -rfbport 5900 \
  -bg -o /tmp/x11vnc.log

echo ""
echo "==================================="
echo "Desktop ready!"
echo "==================================="
echo "VNC: vnc://localhost:5900 (password: vnc)"
echo "Inner kernel (CRIU wrapper): http://localhost:${CRIU_PORT}"
echo "API: http://localhost:${API_PORT}"
echo "==================================="
echo ""

# Start inner-kernel CRIU wrapper (background)
mkdir -p "${CRIU_CHECKPOINT_DIR}" || true
(
  cd "/home/computeruse/core_kernel/inner_kernel"
  KERNEL_PORT="${CRIU_PORT}" \
  CRIU_CHECKPOINT_DIR="${CRIU_CHECKPOINT_DIR}" \
  python criu_wrapper.py
) &
CRIU_PID=$!

# Start API (background) and manage both processes
python -m uvicorn core_kernel.api_server:app \
  --host 0.0.0.0 \
  --port "${API_PORT}" &
API_PID=$!

cleanup() {
  kill "${API_PID}" "${CRIU_PID}" >/dev/null 2>&1 || true
  wait "${API_PID}" "${CRIU_PID}" >/dev/null 2>&1 || true
}
trap cleanup SIGINT SIGTERM EXIT

wait -n "${API_PID}" "${CRIU_PID}"
