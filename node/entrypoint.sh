#!/bin/sh
# Headed Chrome shares one virtual display per container.
set -e
if [ "${XVFB:-0}" = "1" ]; then
    # A restarted container keeps /tmp, and a stale lock stops Xvfb from starting.
    rm -f /tmp/.X99-lock
    Xvfb :99 -screen 0 1920x1080x24 -nolisten tcp >/dev/null 2>&1 &
    export DISPLAY=:99
fi
exec python /app/agent.py
