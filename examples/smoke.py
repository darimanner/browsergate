"""Smoke test one node or the gateway: connect, open a context, load a page.

uv run --with playwright==1.62.0 python examples/smoke.py ws://localhost:9000/chrome cdp
uv run --with playwright==1.62.0 python examples/smoke.py ws://localhost:9000/firefox playwright
"""

import asyncio
import sys
import time

from playwright.async_api import async_playwright


async def main(url: str, protocol: str, target: str) -> None:
    async with async_playwright() as pw:
        t0 = time.perf_counter()
        if protocol == "cdp":
            browser = await pw.chromium.connect_over_cdp(url)
        else:
            browser = await pw.firefox.connect(url)
        t1 = time.perf_counter()
        context = await browser.new_context()
        page = await context.new_page()
        t2 = time.perf_counter()
        await page.goto(target, wait_until="domcontentloaded")
        t3 = time.perf_counter()
        ua = await page.evaluate("navigator.userAgent")
        print(f"title={await page.title()!r}")
        print(f"ua={ua}")
        print(f"connect_ms={(t1 - t0) * 1000:.0f} context_ms={(t2 - t1) * 1000:.0f} goto_ms={(t3 - t2) * 1000:.0f}")
        await context.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "https://example.com"))
