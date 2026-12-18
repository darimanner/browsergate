"""Camoucat: one long-lived Firefox; the client opens a new context per session."""

import asyncio
import json
import os
import sys

from engines import port_open

MODE = "shared"
PROTOCOL = "playwright"  # client: playwright.firefox.connect(ws)


def argv(port: int, profile: str, seed: int) -> list[str]:
    del profile, seed  # Playwright server: per-context identity comes from the client
    headless = os.environ.get("HEADLESS", "1") == "1"
    opts = {
        # Headed runs on the Xvfb display entrypoint.sh starts; Camoucat's own
        # headless="virtual" display mode is deprecated.
        "headless": headless,
        **({} if headless else {"virtual_display": os.environ["DISPLAY"]}),
        "port": port,
        "ws_path": "pw",
        # The image keeps only Linux fonts, so the fingerprint must claim Linux too.
        "os": "linux",
        # Noise would let it claim another OS than this Linux host, but it reads
        # as a privacy-hardened Firefox.
        "canvas_noise": os.environ.get("CANVAS_NOISE", "0") == "1",
        "i_know_what_im_doing": True,
        "block_images": os.environ.get("BLOCK_IMAGES") == "1",
    }
    code = f"import json; from camoucat.server import launch_server; launch_server(**json.loads({json.dumps(opts)!r}))"
    return [sys.executable, "-c", code]


async def ws_url(port: int, proc: asyncio.subprocess.Process) -> str:
    # Playwright's launchServer binds "localhost", which Node resolves to ::1 here
    # (and aiohttp would resolve to 127.0.0.1).
    await port_open(port, proc, host="::1")
    return f"ws://[::1]:{port}/pw"
