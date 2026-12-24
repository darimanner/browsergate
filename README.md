<div align="center">

# browsergate

**One websocket address for a fleet of warm headless browsers.**

Point Playwright at the gateway and get a Firefox or Chrome that is already running;
the gateway balances sessions across nodes and queues clients when every browser is busy.

![License: MIT](https://img.shields.io/badge/license-MIT-blue)
![Python 3.14](https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/client-Playwright-2EAD33?logo=playwright&logoColor=white)
![HAProxy](https://img.shields.io/badge/gateway-HAProxy%203.5-106DA9)
![Docker Compose](https://img.shields.io/badge/run-Docker%20Compose-2496ED?logo=docker&logoColor=white)

<img src=".github/banner.svg" alt="Playwright clients connect to the gateway, which queues them and routes them to a Firefox node (one browser, a context per client) or Chrome nodes (a warm pool, a fresh Chrome per client)" width="100%">

</div>

## Features

- **Warm browsers.** Nodes start browsers ahead of time, so a client connects
  without paying the launch cost.
- **Two engines.** Camoucat (a Firefox build) over the Playwright protocol, and
  the latest stable Google Chrome over CDP.
- **One entry point.** HAProxy routes by path, balances by least connections and
  queues clients instead of overloading a node.
- **Fresh state per session.** Chrome nodes kill each browser after its session
  and launch a new one; the Firefox node gives every client its own context.
- **Scales with one flag.** `docker compose up --scale chrome=3`; the gateway
  finds new replicas through Docker DNS.
- **Plain Playwright client.** Any language with a Playwright client can connect.

## Who it is for

- **Scraping and data teams** whose crawlers need a real browser for some
  pages: the crawler stays a plain Playwright client, and browsers live in one
  place where they can be sized, restarted and updated without touching the
  crawler code.
- **Several services or workers sharing browsers.** Instead of every worker
  launching its own Chrome, they all connect to one address; the gateway caps
  how many browsers run and queues the rest, so a traffic spike waits instead
  of running the host out of memory.
- **Teams that compare engines.** The same client code runs against Camoucat
  (a fingerprint per context) and stock Chrome (a fresh process per client), so
  you can see which one a site treats better.
- **End-to-end tests and automation** that want browsers already running in
  Docker, without a browser install on every CI machine or laptop.

It is not a hosted service: you run it on your own machines, and it adds no
login on the gateway, so keep port 9000 on localhost or behind your own network.
The gateway refuses requests from web pages (any request with an `Origin` header).

## How it works

```mermaid
flowchart LR
    C1[Playwright client] -->|ws| G
    C2[Playwright client] -->|ws| G
    G[HAProxy :9000<br/>leastconn + queue] --> F[firefox node<br/>shared browser]
    G --> CH1[chrome node<br/>warm pool]
    G --> CH2[chrome node<br/>warm pool]
```

Each node runs `node/agent.py`, which keeps browsers ready and bridges the
client's websocket to one of them. The engine module decides the mode:

| Mode | Engine | Behaviour | Capacity per node |
| --- | --- | --- | --- |
| `pool` | chrome | one browser process per client, killed after the client leaves and replaced by a fresh one | `CHROME_SESSIONS` clients, one Chrome process each |
| `shared` | firefox | one long-lived browser, a new context per client | `FIREFOX_SESSIONS` clients in one browser |

The engines differ because of where a browser keeps its fingerprint. Stock
Chrome has one per process, so two clients in one Chrome would look like the
same device: each client gets its own process, and processes are started ahead
of time ("warm") so a client does not wait for a launch. Camoucat gives every
context its own fingerprint, and a context opens in well under a second, so one
browser serves many clients and there is nothing to warm up.

### When a node is full

HAProxy gives every node `maxconn` equal to its capacity. With
`CHROME_SESSIONS=5` and five clients connected, a sixth client:

1. goes to another Chrome node with a free slot, if there is one;
2. otherwise waits in the gateway queue. When a client leaves, its browser is
   killed and a fresh one starts; the queued client gets the next ready
   browser, so it may wait for that launch too;
3. gets HTTP 503 if it waits longer than `timeout queue` (120 s in
   `gateway/haproxy.cfg`).

A Chrome node never runs more than `CHROME_SESSIONS` Chrome processes: ready,
launching and in use together. Firefox nodes queue the same way past
`FIREFOX_SESSIONS` clients.

### Contexts, tabs and proxies

Playwright sets a proxy per context, not per tab: every tab (page) of a context
shares its proxy, cookies and storage. So one proxy needs one context, and the
contexts are what costs memory:

| 10 pages of example.com, headless | Firefox (Camoucat) | Chrome |
| --- | --- | --- |
| 10 contexts with one page each, compared with one context with 10 pages | about 1.3x the memory | about 2.3x the memory |

Chrome gives every context its own renderer processes, which is where its
extra cost comes from; a Camoucat context is light. The numbers are one run on
macOS, summing process RSS, so treat them as a ratio, not as megabytes. Ten
pages of the same site also share one renderer in a single Chrome context;
across different sites the gap is smaller.

The gateway counts clients (websocket connections), so the nodes also cap the
contexts inside a connection: `CHROME_CONTEXTS_PER_SESSION` and
`FIREFOX_CONTEXTS_PER_SESSION`, 1 by default. A node reads the client's
requests and answers one that would open a context over the cap with a protocol
error, so it never reaches the browser; Playwright raises it from
`browser.new_context()` (or `browser.new_page()`, which opens a context too).
For another proxy, connect again: every context then takes its own slot of
`CHROME_SESSIONS` or `FIREFOX_SESSIONS`, and a node stays within its budget.
The count is per connection and does not go down when a context is closed. On
Chrome the default context that exists on connect is not counted; it has no
proxy of its own.

## Quick start

```sh
cp .env.example .env
make up        # build and start the gateway, firefox and chrome
make status    # pool stats of each node
make smoke     # open example.com through both engines
```

Run one engine or more replicas:

```sh
make up ENGINES=chrome
docker compose --profile chrome up -d --scale chrome=3
```

Rebuild with `docker compose build --pull --no-cache` to pick up the newest
browser builds.

## Connect

| Address | Engine | Client call |
| --- | --- | --- |
| `ws://localhost:9000/firefox` | Camoucat, Playwright protocol | `playwright.firefox.connect(url)` |
| `ws://localhost:9000/chrome` | Google Chrome, CDP | `playwright.chromium.connect_over_cdp(url)` |
| `http://localhost:9000/status/<engine>` | node stats | `curl` |

```python
import asyncio

from playwright.async_api import async_playwright


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.firefox.connect("ws://localhost:9000/firefox")
        context = await browser.new_context(proxy={"server": "http://host:port"})
        page = await context.new_page()
        await page.goto("https://example.com")
        print(await page.title())
        await browser.close()


asyncio.run(main())
```

The Firefox node is a Playwright server, so the client must use the same
Playwright minor version as `engines/firefox/Dockerfile` (1.62). The Chrome node
speaks CDP and works with any recent Playwright client.

## Configuration

Set in `.env` (copy `.env.example`). Every setting exists for both engines,
with a `CHROME_` or `FIREFOX_` prefix:

| Variable | Default (Chrome / Firefox) | Meaning |
| --- | --- | --- |
| `CHROME_SESSIONS`, `FIREFOX_SESSIONS` | `5` / `20` | Clients one node serves at once; the gateway queues the next one. On Chrome it is also the number of Chrome processes, one per client; on Firefox all clients share one browser. |
| `CHROME_CONTEXTS_PER_SESSION`, `FIREFOX_CONTEXTS_PER_SESSION` | `1` / `1` | New contexts a client may open over one connection; one more gets an error. `0` turns the limit off. |
| `CHROME_HEADLESS`, `FIREFOX_HEADLESS` | `0` / `1` | `1` runs the browser headless, `0` runs it headed on an Xvfb display inside the container. See [Headless or headed](#headless-or-headed). |

Inside a node these arrive without the prefix (`SESSIONS`,
`CONTEXTS_PER_SESSION`, `HEADLESS`); `compose.yml` maps them. A few more node
settings have no `.env` entry; add them to a service's `environment` in
`compose.yml`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LAUNCH_TIMEOUT` | `60` | Seconds a browser may take to start before the launch counts as failed. |
| `BROWSER_LOGS` | off | `1` passes the browser's stderr to the container log. |
| `BLOCK_IMAGES` | off | Firefox only: `1` blocks image requests. |
| `CANVAS_NOISE` | off | Firefox only: `1` adds canvas noise. |

### Headless or headed

Every node can run its browser either way. A headed browser draws on an Xvfb
display that `node/entrypoint.sh` starts inside the container; a headless one
gets no display at all.

Camoucat's display modes, as of camoucat 0.5.12:

| Launch | Status |
| --- | --- |
| `headless=True` (`FIREFOX_HEADLESS=1`) | Recommended. Current builds render on the host GPU, or in software without one, with window-like geometry, so a page sees a normal window. No Xvfb needed. |
| `headless="virtual"` or `"virtual-gpu"` (Camoucat starts its own Xvfb or Xorg) | Deprecated and due for removal; Camoucat warns at launch. Not used here. |
| `headless=False` on a display you start yourself (`FIREFOX_HEADLESS=0`, `virtual_display=":99"`) | Supported, not deprecated. On current builds it gains nothing and costs an Xvfb per node. |
| `headless=False` on a desktop | A normal window, for debugging. |

Older builds are the exception. The native headless rendering ships only in
builds that enable the Firefox pref `layers.gpu-process.allow-headless`, and
only those warn about the virtual display. On a build without it, headless mode
can still be told apart from a real window, so a headed browser on a display is
still the better choice there.

No mode promises that a page cannot detect automation; check on the sites you
target.

The gateway listens on `127.0.0.1:9000`; change the interface in `compose.yml`
to serve clients on other hosts.

## Project layout

```
gateway/haproxy.cfg     routing, balancing and the queue
node/agent.py           keeps browsers warm, bridges client websockets
node/engines/           one adapter per engine (mode, protocol, launch command)
engines/<name>/         Dockerfile of each engine node
examples/smoke.py       connect, open a page, print timings
tests/                  unit tests of the node agent
```

## Development

```sh
make lint      # ruff, hadolint, dclint, compose and HAProxy config checks
make test      # unit tests: the context limit and the pool size, no Docker needed
make format    # apply ruff fixes and formatting
```

To add an engine: write `node/engines/<name>.py` with `MODE`, `PROTOCOL`,
`argv()` and `ws_url()`, add `engines/<name>/Dockerfile` with
`ENV ENGINE=<name>`, then a `<name>` service in `compose.yml` and a `<name>`
backend in `gateway/haproxy.cfg`.

Google ships Chrome for Linux on amd64 only, so on an arm64 host the Chrome
node runs emulated.

## License

[MIT](LICENSE)
