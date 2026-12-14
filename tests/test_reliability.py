import json
from pathlib import Path
from unittest.mock import patch

import pytest

from forgeai.coding import run
from forgeai.demo import shipping_grade
from forgeai.inspection import inspect_tree
from forgeai.live import context, inspection_context
from forgeai.resources import before_docker, managed
from forgeai.sandbox import Execution

ROOT = Path(__file__).parents[1] / "examples/shipping"
TEST = '{"action":"run_tests"}'
EDIT = '{"action":"apply_patch","path":"shipping.py","old":"return 5","new":"return 6"}'


def test_duplicate_read_and_citation() -> None:
    read = '{"action":"read_file","path":"x.py"}'
    calls = iter([read, read, '{"action":"complete","path":"x.py","line":1,"answer":"yes"}'])

    def provider(h: str) -> str:
        events = json.loads(h)
        if len(events) == 2:
            assert "Duplicate" in events[-1]["error"]
        return next(calls)

    assert inspect_tree({"x.py": ["x"]}, provider) == (True, "yes [x.py:1]")


def test_no_duplicate_test_and_no_false_pass() -> None:
    calls = iter([EDIT, TEST, TEST])
    with patch(
        "forgeai.coding.execute",
        side_effect=[Execution(0, "", "OK", 1), Execution(0, "[]", "", 1)],
    ) as docker:
        result = run(ROOT, lambda _: next(calls), shipping_grade())
        assert result.outcome == "failed" and docker.call_count == 2
        assert len(docker.call_args.args) == 3


def test_recover_then_retest_changed_revision() -> None:
    calls = iter([TEST, TEST, EDIT, TEST, '{"action":"complete"}'])
    grade = shipping_grade()
    with patch(
        "forgeai.coding.execute",
        side_effect=[
            Execution(1, "", "failed", 1),
            Execution(0, "", "OK", 1),
            Execution(0, json.dumps(grade.expected), "", 1),
        ],
    ) as docker:
        result = run(ROOT, lambda _: next(calls), grade)
        assert result.outcome == "verified" and docker.call_count == 3
        assert result.events[1]["error"] == "Duplicate suppressed"


def test_bounded_exploration() -> None:
    def provider(history: str) -> str:
        return json.dumps({"action": "search_text", "query": str(len(json.loads(history)))})

    result = run(ROOT, provider, shipping_grade())
    assert result.outcome == "budget-exceeded"
    assert sum(e.get("action") == "search_text" for e in result.events) == 6


def test_selective_evidence_retained() -> None:
    events: list[dict[str, object]] = [
        {"decision": {"action": "read_file", "path": "m.py"}, "result": {"2": "class Test:"}}
    ]
    events.extend([{"error": "x" * 3000} for _ in range(6)])
    prompt, schema = inspection_context(json.dumps(events), True, "Exact declaration of Test")
    assert "class Test:" in prompt and len(prompt) < 5000
    assert len(schema["oneOf"]) == 2
    observations: list[dict[str, object]] = [
        {"action": "run_tests", "result": {"code": 1, "stderr": "assertion failed"}}
    ]
    observations.extend([{"action": "search_text", "result": "x" * 3000} for _ in range(6)])
    assert "assertion failed" in context(json.dumps(observations))[0]


def test_read_candidates_come_only_from_search_hits() -> None:
    task = "Return the exact declaration of Parcel"
    events = [
        {
            "decision": {"action": "find_symbol", "query": "Parcel"},
            "result": [{"name": "Parcel", "path": "delivery.py", "line": 83}],
        }
    ]
    prompt, schema = inspection_context(json.dumps(events), True, task)
    assert "delivery.py" in prompt
    first, second = schema["oneOf"]
    assert first["properties"]["path"]["enum"] == ["delivery.py"]
    assert first["properties"]["start"]["enum"] == [83]
    assert second["properties"]["action"]["enum"] == ["blocked"]
    assert "complete" not in json.dumps(schema)


def test_exploration_cannot_verify_an_unread_line() -> None:
    def provider(history: str) -> str:
        n = len(json.loads(history))
        if n < 8:
            return json.dumps({"action": "read_file", "path": "x.py", "start": 1 + n * 8})
        return '{"action":"complete","answer":"x","path":"x.py","line":65}'

    ok, _ = inspect_tree({"x.py": ["x"] * 70}, provider, compact=True)
    assert not ok


def test_duplicate_symbol_call_is_not_dispatched_twice() -> None:
    calls = iter(
        [
            '{"action":"find_symbol","query":"X"}',
            '{"action":"find_symbol","query":"x"}',
            '{"action":"blocked","reason":"insufficient evidence"}',
        ]
    )
    with patch("forgeai.index.Index.lookup", return_value=[]) as lookup:
        ok, _ = inspect_tree({"x.py": ["x"]}, lambda _: next(calls))
        assert not ok and lookup.call_count == 1


def test_release_on_pressure_and_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    with (
        patch("forgeai.resources.local") as client,
        patch("forgeai.resources.available_mib", return_value=100),
    ):
        with pytest.raises(RuntimeError):
            with managed():
                before_docker()
                raise RuntimeError("failed run")
        before_docker()
        assert [c.args[1]["keep_alive"] for c in client.call_args_list] == ["10m", 0, 0]


def test_fail_closed_memory_preflight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    with (
        patch("forgeai.resources.local") as client,
        patch("forgeai.resources.subprocess.run", side_effect=FileNotFoundError),
    ):
        with pytest.raises(FileNotFoundError), managed(docker=True):
            pytest.fail("must not run")
        client.assert_not_called()
