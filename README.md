# browsergate

A self-hosted gateway for headless browsers. Clients connect to one websocket
address and drive a warm browser through the Playwright API; the gateway spreads
sessions over browser nodes and queues clients when every browser is busy.

```
client (Playwright) --ws--> HAProxy :9000 --leastconn--> node (agent.py) --> browser
                                  |                          |
                                  +-- queue when full        +-- warm pool / shared browser
```

## Engines

| Address | Browser | Client call |
| --- | --- | --- |
| `ws://localhost:9000/firefox` | Camoucat (Firefox), Playwright protocol | `playwright.firefox.connect(url)` |
| `ws://localhost:9000/chrome` | Google Chrome stable, CDP | `playwright.chromium.connect_over_cdp(url)` |
| `http://localhost:9000/status/<engine>` | pool stats of a node | `curl` |

The Firefox node is a Playwright server, so the client's Playwright version must
match the one in `engines/firefox/Dockerfile` (1.62). The Chrome node speaks CDP
and works with any recent Playwright or Patchright client.

## Node modes

Each engine module in `node/engines/` picks one:

- **pool** (chrome): one browser process per session. `POOL_SIZE` processes wait
  ready; a client takes one, and when it disconnects the process is killed and a
  fresh one is launched in the background.
- **shared** (firefox): one long-lived browser; each client opens its own
  context in it. `MAX_SESSIONS` caps the node.

HAProxy gives each node `maxconn` equal to its capacity, so extra clients wait
in the queue instead of overloading a node.

## Run

```sh
cp .env.example .env
make up                      # gateway + firefox + chrome
make status
make smoke                   # open example.com through both engines
make up ENGINES=chrome       # one engine only
docker compose --profile chrome up -d --scale chrome=3
docker compose build --pull --no-cache    # pick up the newest browser builds
```

Google ships Chrome for Linux on amd64 only, so on an arm64 host the Chrome
node runs emulated.

## Use from Python

```python
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as pw:
        browser = await pw.firefox.connect("ws://localhost:9000/firefox")
        context = await browser.new_context(proxy={"server": "http://host:port"})
        page = await context.new_page()
        await page.goto("https://example.com")
        print(await page.title())
        await browser.close()

asyncio.run(main())
```

## Add an engine

1. `node/engines/<name>.py` with `MODE`, `PROTOCOL`, `argv()` and `ws_url()`.
2. `engines/<name>/Dockerfile` with `ENV ENGINE=<name>`.
3. A service `<name>` in `compose.yml` and a backend `<name>` in `gateway/haproxy.cfg`.

## License

MIT
