ENGINES ?= firefox chrome
# Must match the Playwright version in engines/firefox/Dockerfile.
PLAYWRIGHT ?= 1.62.0
RUFF     := uvx ruff@0.17.8
HADOLINT := docker run --rm -v "$(CURDIR):/app" -w /app hadolint/hadolint:v2.16.1 hadolint
DCLINT   := docker run --rm -v "$(CURDIR):/app" -w /app zavoloklom/dclint:3.1.0
PYTEST   := uvx --python 3.14 --with aiohttp==3.14.5 pytest@9.2.0
HAPROXY  := docker run --rm -v "$(CURDIR)/gateway/haproxy.cfg:/c.cfg:ro" -e CHROME_SESSIONS=1 -e FIREFOX_SESSIONS=1 haproxy:3.5-alpine

.PHONY: help up down status logs smoke lint test format

help: ## list targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

up: ## build and start the gateway and ENGINES
	docker compose $(ENGINES:%=--profile %) up -d --build

down: ## stop and remove every engine and the gateway
	docker compose --profile '*' down

status: ## warm pool of each engine in ENGINES
	@for e in $(ENGINES); do echo "$$e: $$(curl -s localhost:9000/status/$$e)"; done

logs: ## follow the logs of all running containers
	docker compose logs -f --tail=100

smoke: ## open a page through the gateway on both engines
	uv run --with playwright==$(PLAYWRIGHT) python examples/smoke.py ws://localhost:9000/chrome cdp
	uv run --with playwright==$(PLAYWRIGHT) python examples/smoke.py ws://localhost:9000/firefox playwright

lint: ## ruff, hadolint, dclint, compose and HAProxy config checks
	$(RUFF) check node examples tests
	$(RUFF) format --check node examples tests
	$(HADOLINT) engines/*/Dockerfile
	$(DCLINT) compose.yml
	docker compose --profile all config -q
	$(HAPROXY) haproxy -c -f /c.cfg

test: ## unit tests of the node agent, no Docker needed
	$(PYTEST) -q tests

format: ## apply ruff fixes and formatting
	$(RUFF) check --fix node examples tests
	$(RUFF) format node examples tests
