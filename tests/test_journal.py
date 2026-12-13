import json
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from forgeai.coding import run
from forgeai.demo import shipping_grade, shipping_script
from forgeai.journal import Journal
from forgeai.live import Live
from forgeai.sandbox import Execution

ROOT = Path(__file__).parents[1] / "examples/shipping"
GRADE = shipping_grade()


def test_late_action_cannot_dispatch() -> None:
    def slow(_: str) -> str:
        time.sleep(1)
        return '{"action":"run_tests"}'

    with patch("forgeai.coding.execute") as docker:
        result = run(ROOT, slow, GRADE, seconds=0.05)
        assert result.outcome == "budget-exceeded"
        docker.assert_not_called()


def test_truncated_checkpoint(tmp_path: Path) -> None:
    j = Journal(tmp_path / "db")
    run(ROOT, create, GRADE, journal=j)
    j.state["overlay"] = {"test_shipping.py": "def bypass(): pass"}
    with pytest.raises(ValueError, match="overlay"):
        run(ROOT, create, GRADE, journal=j, approve=j.state["approval"])


CREATE = '{"action":"create_file","path":"helper.py","content":"value=3"}'
EDIT = '{"action":"apply_patch","path":"shipping.py","old":"return 5","new":"return 6"}'
OK = Execution(0, "", "OK", 0.1)


def test_restart_after_interrupted_test(tmp_path: Path) -> None:
    path = tmp_path / "db"
    j = Journal(path)
    with (
        patch("forgeai.coding.execute", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        run(ROOT, shipping_script, GRADE, journal=j)
    restored = Journal(path, j.id)
    assert restored.state["testing"]
    assert "total > 50" in restored.state["overlay"]["shipping.py"]
    with patch(
        "forgeai.coding.execute",
        side_effect=[
            Execution(1, "", "FAIL: test_boundary", 1),
            OK,
            Execution(0, json.dumps(GRADE.expected), "", 1),
        ],
    ) as docker:
        result = run(ROOT, shipping_script, GRADE, journal=restored)
    assert result.outcome == "verified" and result.original_intact
    assert "total > 50" in docker.call_args_list[0].args[0]["shipping.py"]
    assert restored.state["failures"] == 2
    events = j.history(j.id)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert "return 5" not in json.dumps(events)
    assert j.history()[0]["status"] == "verified"
    with pytest.raises(ValueError):
        Journal(path, j.id)


def create(history: str) -> str:
    return CREATE if history == "[]" else '{"action":"blocked","reason":"stop"}'


@pytest.mark.parametrize("accept", [True, False])
def test_approval(tmp_path: Path, accept: bool) -> None:
    path = tmp_path / "db"
    j = Journal(path)
    first = run(ROOT, create, GRADE, journal=j)
    assert first.outcome == "awaiting-approval" and "value=3" in first.proposal
    assert not first.patch and not j.state["overlay"]
    with pytest.raises(ValueError):
        run(ROOT, create, GRADE, journal=Journal(path, j.id), approve="wrong")
    result = run(
        ROOT,
        create,
        GRADE,
        journal=Journal(path, j.id),
        approve=first.approval if accept else "",
        reject="" if accept else first.approval,
    )
    assert ("value=3" in result.patch) == accept
    assert result.original_intact
    assert ("approved" if accept else "rejected") in [e["event"] for e in j.history(j.id)]
    with pytest.raises(ValueError):
        Journal(path, j.id)


def test_expired_changed_or_stale(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "x.py"
    source.write_text("x=1")
    path = tmp_path / "db"
    j = Journal(path)
    r = run(root, create, GRADE, journal=j)
    with (
        patch("forgeai.coding.time.time", return_value=j.state["expires"] + 1),
        pytest.raises(ValueError),
    ):
        run(root, create, GRADE, journal=Journal(path, j.id), approve=r.approval)
    source.write_text("x=2")
    with pytest.raises(ValueError):
        run(root, create, GRADE, journal=Journal(path, j.id), approve=r.approval)
    stale = Journal(path, j.id)
    j.save("test")
    with pytest.raises(ValueError):
        stale.save("stale")


def test_interrupted_inference_reservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    j = Journal(tmp_path / "db")

    def model() -> Live:
        return Live("ollama_chat/test", "fix", tokens=5000)

    with (
        patch("forgeai.live.import_module", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        run(ROOT, model(), GRADE, journal=j)
    provider = model()
    with patch("forgeai.live.import_module") as client:
        result = run(ROOT, provider, GRADE, journal=Journal(j.path, j.id))
        client.assert_not_called()
    assert result.outcome == "budget-exceeded"
    assert provider.usage.reserved_tokens == 4352 and provider.usage.requests == 1


@pytest.mark.parametrize("mode", ["single", "tools"])
def test_no_post_failure_revision(mode: str) -> None:
    calls = []

    def decide(history: str) -> str:
        calls.append(history)
        return EDIT

    with patch("forgeai.coding.execute", return_value=Execution(1, "", "bad", 1)):
        result = run(ROOT, decide, GRADE, mode=mode)
    assert result.outcome == "failed" and len(calls) == 1


def test_patch_review_and_cycle(tmp_path: Path) -> None:
    j = Journal(tmp_path / "db")
    r = run(ROOT, shipping_script, GRADE, review=True, journal=j)
    assert r.outcome == "awaiting-approval" and "total > 50" in r.proposal
    reverse = json.dumps(
        {"action": "apply_patch", "path": "shipping.py", "old": "return 6", "new": "return 5"}
    )
    r = run(ROOT, lambda h: EDIT if len(json.loads(h)) % 2 == 0 else reverse, GRADE)
    assert r.outcome == "blocked" and len(r.events) == 4
