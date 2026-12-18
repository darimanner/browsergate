"""Browser node: keeps browsers warm and hands each websocket client one of them.

Two modes, chosen by the engine module:
- pool: one browser process per session. POOL_SIZE processes wait ready; a client
  takes one, and when it disconnects the process is killed and a fresh one (new
  fingerprint seed) is launched in the background.
- shared: one long-lived browser process; every client gets its own connection to
  it and creates its own context. MAX_SESSIONS caps it.
"""

import asyncio
import contextlib
import importlib
import logging
import os
import random
import shutil
import signal
import socket
import statistics
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from aiohttp import ClientSession, WSMsgType, web

ENGINE = os.environ["ENGINE"]
POOL_SIZE = int(os.environ.get("POOL_SIZE", "5"))
MAX_SESSIONS = int(os.environ.get("MAX_SESSIONS", "20"))
LAUNCH_TIMEOUT = float(os.environ.get("LAUNCH_TIMEOUT", "60"))
PORT = int(os.environ.get("PORT", "8000"))

engine = importlib.import_module(f"engines.{ENGINE}")
log = logging.getLogger("node")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class Browser:
    proc: asyncio.subprocess.Process
    ws_url: str
    profile: str
    launch_ms: float
    sessions: int = 0

    async def kill(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.proc.pid, signal.SIGKILL)
        await self.proc.wait()
        shutil.rmtree(self.profile, ignore_errors=True)


@dataclass
class Stats:
    launches: int = 0
    launch_failures: int = 0
    sessions: int = 0
    active: int = 0
    launch_ms: deque[float] = field(default_factory=lambda: deque(maxlen=200))
    wait_ms: deque[float] = field(default_factory=lambda: deque(maxlen=200))

    def summary(self, values: deque[float]) -> dict[str, float] | None:
        if not values:
            return None
        ordered = sorted(values)
        return {
            "n": len(ordered),
            "p50": round(statistics.median(ordered), 1),
            "p90": round(ordered[int(len(ordered) * 0.9) - 1 if len(ordered) > 1 else 0], 1),
            "max": round(ordered[-1], 1),
        }


stats = Stats()
ready: asyncio.Queue[Browser] = asyncio.Queue()
launching = 0
in_use = 0  # pool browsers held by clients
shared: Browser | None = None
shared_slots = asyncio.Semaphore(MAX_SESSIONS)


async def launch(proxy: str | None = None) -> Browser:
    port = free_port()
    profile = tempfile.mkdtemp(prefix=f"{ENGINE}-")
    seed = random.randint(10_000, 99_999)
    argv = engine.argv(port=port, profile=profile, seed=seed, **({"proxy": proxy} if proxy else {}))
    started = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=None if os.environ.get("BROWSER_LOGS") == "1" else asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )
    browser = Browser(proc=proc, ws_url="", profile=profile, launch_ms=0)
    try:
        browser.ws_url = await asyncio.wait_for(engine.ws_url(port, proc), LAUNCH_TIMEOUT)
    except BaseException:
        stats.launch_failures += 1
        await browser.kill()
        raise
    browser.launch_ms = (time.perf_counter() - started) * 1000
    stats.launches += 1
    stats.launch_ms.append(browser.launch_ms)
    log.info("launched %s seed=%s in %.0f ms", ENGINE, seed, browser.launch_ms)
    return browser


async def refill() -> None:
    """Keep ready + launching + in use at POOL_SIZE, so a node never runs more than POOL_SIZE browsers."""
    global launching
    while ready.qsize() + launching + in_use < POOL_SIZE:
        launching += 1
        asyncio.create_task(launch_into_pool())


async def launch_into_pool() -> None:
    global launching
    try:
        ready.put_nowait(await launch())
    except Exception:
        log.exception("launch failed")
        await asyncio.sleep(2)
    finally:
        launching -= 1
    await refill()


async def pipe(src: Any, dst: Any) -> None:
    async for msg in src:
        if msg.type == WSMsgType.TEXT:
            await dst.send_str(msg.data)
        elif msg.type == WSMsgType.BINARY:
            await dst.send_bytes(msg.data)
        else:
            break


async def bridge(request: web.Request, upstream_url: str) -> web.WebSocketResponse:
    client = web.WebSocketResponse(max_msg_size=0)
    # Upstream first: if the browser is gone the client gets an HTTP error, not a hung socket.
    async with ClientSession() as http, http.ws_connect(upstream_url, max_msg_size=0) as upstream:
        await client.prepare(request)
        tasks = [asyncio.create_task(pipe(client, upstream)), asyncio.create_task(pipe(upstream, client))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in tasks:
            task.cancel()
    await client.close()
    return client


async def session(request: web.Request) -> web.WebSocketResponse:
    global in_use
    stats.sessions += 1
    stats.active += 1
    started = time.perf_counter()
    try:
        if engine.MODE == "shared":
            async with shared_slots:
                assert shared is not None
                stats.wait_ms.append((time.perf_counter() - started) * 1000)
                shared.sessions += 1
                return await bridge(request, shared.ws_url)
        # Engines that ignore per-context proxies take the proxy at launch:
        # ?proxy=... gets a dedicated cold process instead of a warm one.
        proxy = request.query.get("proxy") if getattr(engine, "PROXY_AT_LAUNCH", False) else None
        browser = await launch(proxy) if proxy else await ready.get()
        if not proxy:
            in_use += 1
        stats.wait_ms.append((time.perf_counter() - started) * 1000)
        try:
            return await bridge(request, browser.ws_url)
        finally:
            await browser.kill()
            if not proxy:
                in_use -= 1
                await refill()
    finally:
        stats.active -= 1


async def status(_: web.Request) -> web.Response:
    return web.json_response(
        {
            "engine": ENGINE,
            "mode": engine.MODE,
            "protocol": engine.PROTOCOL,
            "pool_size": POOL_SIZE if engine.MODE == "pool" else None,
            "ready": ready.qsize() if engine.MODE == "pool" else int(shared is not None),
            "launching": launching,
            "active": stats.active,
            "sessions": stats.sessions,
            "launches": stats.launches,
            "launch_failures": stats.launch_failures,
            "launch_ms": stats.summary(stats.launch_ms),
            "wait_ms": stats.summary(stats.wait_ms),
        }
    )


async def health(_: web.Request) -> web.Response:
    # Up once the first browser came up: a busy pool still takes clients (they
    # wait for the next launch), so it must not drop out of the balancer.
    ok = shared is not None if engine.MODE == "shared" else stats.launches > 0
    return web.Response(status=200 if ok else 503, text="ok" if ok else "warming")


async def on_startup(_: web.Application) -> None:
    global shared
    if engine.MODE == "shared":
        shared = await launch()
    else:
        await refill()


async def on_cleanup(_: web.Application) -> None:
    if shared is not None:
        await shared.kill()
    while not ready.empty():
        await ready.get_nowait().kill()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app = web.Application()
    app.router.add_get("/status", status)
    app.router.add_get("/health", health)
    app.router.add_get("/{tail:.*}", session)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, port=PORT, access_log=None)


if __name__ == "__main__":
    main()
