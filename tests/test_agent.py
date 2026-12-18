import asyncio
import json
from types import SimpleNamespace

import agent
import pytest

NEW_CONTEXT = {"cdp": "Target.createBrowserContext", "playwright": "newContext"}


@pytest.fixture(params=["cdp", "playwright"])
def protocol(request, monkeypatch):
    monkeypatch.setattr(agent, "engine", SimpleNamespace(PROTOCOL=request.param))
    monkeypatch.setattr(agent, "NEW_CONTEXT", NEW_CONTEXT[request.param])
    monkeypatch.setattr(agent, "CONTEXTS_PER_SESSION", 1)
    return request.param


def new_context(protocol: str, msg_id: int) -> str:
    return json.dumps({"id": msg_id, "method": NEW_CONTEXT[protocol], "params": {}})


def test_first_context_passes_second_is_refused(protocol):
    limit = agent.ContextLimit()

    assert limit.refusal(new_context(protocol, 1)) is None
    reply = json.loads(limit.refusal(new_context(protocol, 2)))

    assert reply["id"] == 2
    if protocol == "cdp":
        assert "per connection" in reply["error"]["message"]
    else:
        # The Playwright client hangs unless name, message and stack are all present.
        assert set(reply["error"]["error"]) == {"name", "message", "stack"}


def test_other_messages_pass(protocol):
    limit = agent.ContextLimit()
    limit.refusal(new_context(protocol, 1))
    # The method name inside params is not a request to open a context.
    other = json.dumps({"id": 2, "method": "Page.navigate", "params": {"note": NEW_CONTEXT[protocol]}})

    assert limit.refusal(other) is None
    assert limit.refusal('{"id": 3, "method": "Browser.getVersion"}') is None


def test_cdp_refusal_keeps_session_id(protocol):
    if protocol != "cdp":
        pytest.skip("CDP only")
    limit = agent.ContextLimit()
    limit.refusal(new_context(protocol, 1))
    msg = json.dumps({"id": 2, "method": NEW_CONTEXT["cdp"], "sessionId": "abc"})

    assert json.loads(limit.refusal(msg))["sessionId"] == "abc"


def test_zero_turns_the_limit_off(protocol, monkeypatch):
    monkeypatch.setattr(agent, "CONTEXTS_PER_SESSION", 0)
    limit = agent.ContextLimit()

    assert all(limit.refusal(new_context(protocol, i)) is None for i in range(10))


def test_pool_never_runs_more_than_sessions(monkeypatch):
    launched = []

    async def fake_launch():
        launched.append(1)
        return object()

    async def settle():
        while agent.launching:
            await asyncio.sleep(0)

    async def scenario():
        monkeypatch.setattr(agent, "ready", asyncio.Queue())
        monkeypatch.setattr(agent, "launch", fake_launch)
        monkeypatch.setattr(agent, "SESSIONS", 2)
        monkeypatch.setattr(agent, "in_use", 0)
        monkeypatch.setattr(agent, "launching", 0)

        await agent.refill()
        await settle()
        assert agent.ready.qsize() == 2

        agent.ready.get_nowait()  # a client takes a browser
        agent.in_use = 1
        await agent.refill()
        await settle()
        assert agent.ready.qsize() == 1  # one ready + one in use, no third
        assert len(launched) == 2

        agent.in_use = 0  # the client leaves and its browser is killed
        await agent.refill()
        await settle()
        assert agent.ready.qsize() == 2
        assert len(launched) == 3

    asyncio.run(scenario())
