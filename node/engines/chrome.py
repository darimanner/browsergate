"""Stock Google Chrome, no fingerprint patches; clients drive it over CDP."""

import asyncio

from engines import cdp_ws_url, chromium_argv

MODE = "pool"
PROTOCOL = "cdp"  # client: playwright.chromium.connect_over_cdp(ws)

BINARY = "/opt/google/chrome/chrome"


def argv(port: int, profile: str, seed: int) -> list[str]:
    # No GPU in the container: without software WebGL the page sees no WebGL at all.
    extra = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    return chromium_argv(BINARY, port, profile, extra)


async def ws_url(port: int, proc: asyncio.subprocess.Process) -> str:
    return await cdp_ws_url(port, proc)
