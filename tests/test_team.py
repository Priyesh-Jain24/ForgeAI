"""Deterministic decision tests. Only Docker executes the fixture."""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from forgeai.coding import BudgetExceeded, run
from forgeai.demo import shipping_grade
from forgeai.live import DEFAULT_MODEL
from forgeai.service import Task
from forgeai.team import Plan, Team


def test_scheduler_and_scopes() -> None:
    with pytest.raises(ValueError):
        Team("openai/other", "fix")
    with pytest.raises(ValidationError):
        Task(repository="shipping", kind="find", prompt="fee", strategy="team")
    agent = Team(DEFAULT_MODEL, "fix")
    paths = {"fees.py": "def fee(): return 1", "test_fee.py": "def other(): pass"}
    assert agent.schedule([], paths, 0) == "planner"
    assert agent.symbols == ["fee"]
    agent.shared.plan = Plan(symbol="fee", acceptance="zero")
    assert agent.schedule([], paths, 0) == "researcher"
    assert agent.paths == ["fees.py"]
    history: list[dict[str, Any]] = [
        dict(action="read_file", arguments={"path": "fees.py"}, revision=0, result=["src"])
    ]
    assert agent.schedule(history, paths, 0) == "tester"
    history.append(dict(action="run_tests", result={"code": 1}, revision=0))
    assert agent.schedule(history, paths, 0) == "coder"
    assert agent.schedule(history, paths, 1) == "tester"
    history.append(dict(action="run_tests", result={"code": 0}, revision=1))
    assert agent.schedule(history, paths, 1) == "reviewer"
    assert json.loads(agent(json.dumps(history))) == {"action": "git_diff"}
    agent.shared.finding = "fix"
    assert agent.schedule(history, paths, 1) == "researcher"


def test_global_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    agent = Team(DEFAULT_MODEL, "fix", tokens=100)
    with pytest.raises(BudgetExceeded):
        agent.infer([], {})
    agent.limit = 50000
    agent.usage.requests = 20
    with pytest.raises(BudgetExceeded):
        agent.infer([], {})
    assert agent.usage.requests == 20


def test_invalid_handoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Team, "infer", lambda *_: '{"symbol":"../../x","acceptance":"edit"}')
    report = run(Path("examples/shipping"), Team(DEFAULT_MODEL, "fix"), shipping_grade())
    assert report.outcome == "blocked" and len(report.events) == 3 and not report.patch


@pytest.mark.skipif(os.getenv("FORGEAI_DOCKER_TESTS") != "1", reason="Docker opt-in")
def test_revise_and_retest(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = iter(
        [
            dict(symbol="fee", acceptance="free from 50"),
            dict(path="shipping.py"),
            dict(old="return 5", new="return 0 if total >= 50 else 5"),
            dict(decision="revise", finding="Prefer threshold first"),
            dict(old="total >= 50", new="50 <= total"),
            dict(decision="accept", finding=""),
        ]
    )
    monkeypatch.setattr(Team, "infer", lambda *_: json.dumps(next(replies)))
    agent = Team(DEFAULT_MODEL, "fix")
    report = run(Path("examples/shipping"), agent, shipping_grade())
    assert report.outcome == "verified" and "50 <= total" in report.patch
    assert [h.agent for h in agent.shared.transfers].count("tester") == 3


def test_recovery_notice_is_not_tool_evidence() -> None:
    agent = Team(DEFAULT_MODEL, "fix")
    agent.shared.plan = Plan(symbol="fee", acceptance="zero")
    events: list[dict[str, Any]] = [
        {"revision": 1, "error": "duplicate", "recovery": "try another tool"}
    ]
    assert agent.schedule(events, {"fee.py": "def fee():return 1"}, 1) == "tester"
