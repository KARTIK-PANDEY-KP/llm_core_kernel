#!/bin/sh
set -e

# Create VNC password file
mkdir -p /root/.vnc
printf "password\npassword\n" | x11vnc -storepasswd /root/.vnc/passwd

# Start Xvfb with auth file creation
Xvfb :0 -screen 0 1024x768x16 -ac +extension RANDR &
XVFB_PID=$!

# Wait for X server to be ready
sleep 2

# Set display
export DISPLAY=:0

# Start window manager
openbox &

# Start terminal
xterm &

# Start VNC server (this stays in foreground)
exec x11vnc -display :0 -rfbauth /root/.vnc/passwd -listen 0.0.0.0 -forever -noxdamage -shared
