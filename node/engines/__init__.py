"""Engine adapters. Each module defines MODE, PROTOCOL, argv() and ws_url()."""

import asyncio
import os

from aiohttp import ClientError, ClientSession

# Flags every Chromium-family engine gets: a clean profile, no first-run noise,
# and WebRTC kept on the proxy so a per-context proxy does not leak the host IP.
CHROMIUM_FLAGS = [
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-dev-shm-usage",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--remote-debugging-address=127.0.0.1",
    "--window-size=1920,1080",
]


def chromium_argv(binary: str, port: int, profile: str, extra: list[str]) -> list[str]:
    """Command line for a Chromium-family browser serving CDP on `port`.

    HEADLESS=1 runs --headless=new; otherwise the browser is headed on the
    container's Xvfb display (entrypoint.sh), which hides fewer headless traits.
    """
    headless = ["--headless=new"] if os.environ.get("HEADLESS", "0") == "1" else []
    return [
        binary,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        *CHROMIUM_FLAGS,
        *headless,
        *extra,
        "about:blank",
    ]


async def cdp_ws_url(port: int, proc: asyncio.subprocess.Process) -> str:
    """Poll /json/version until the browser's CDP websocket is up."""
    async with ClientSession() as http:
        while True:
            if proc.returncode is not None:
                raise RuntimeError(f"browser exited with {proc.returncode}")
            try:
                async with http.get(f"http://127.0.0.1:{port}/json/version") as resp:
                    if resp.status == 200:
                        url: str = (await resp.json(content_type=None))["webSocketDebuggerUrl"]
                        return url
            except (ClientError, OSError, KeyError, ValueError):
                pass
            await asyncio.sleep(0.05)


async def port_open(port: int, proc: asyncio.subprocess.Process, host: str = "127.0.0.1") -> None:
    while True:
        if proc.returncode is not None:
            raise RuntimeError(f"browser exited with {proc.returncode}")
        try:
            _, writer = await asyncio.open_connection(host, port)
            writer.close()
            return
        except OSError:
            await asyncio.sleep(0.05)
