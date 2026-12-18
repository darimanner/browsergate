#!/bin/sh
# HEADLESS=0 runs the browser headed on one virtual display per container.
# With HEADLESS=1 no display is set: headless Firefox would draw with a display's GL.
set -e
if [ "${HEADLESS:-1}" != "1" ]; then
    # A restarted container keeps /tmp, and a stale lock stops Xvfb from starting.
    rm -f /tmp/.X99-lock
    Xvfb :99 -screen 0 1920x1080x24 -nolisten tcp >/dev/null 2>&1 &
    export DISPLAY=:99
fi
exec python /app/agent.py
