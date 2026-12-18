ENGINES ?= firefox chrome
# Must match the Playwright version in engines/firefox/Dockerfile.
PLAYWRIGHT ?= 1.62.0

.PHONY: help up down status logs smoke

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
