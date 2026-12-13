from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pytest

from forgeai.benchmark import MODELS, TASKS, Measured, run_benchmark, schedule
from forgeai.live import Live
from forgeai.workspace import Workspace


def test_schedule() -> None:
    trials = schedule()
    assert len(trials) == len(set(trials)) == 18
    assert Counter((m, t) for _, m, t in trials) == {(m, t): 3 for m in MODELS for t in TASKS}
    for m in MODELS:
        order = [t for _, model, t in trials if model == m]
        assert set(order[::3]) == set(TASKS)


def test_fixture_boundaries() -> None:
    for name, (_, grader) in TASKS.items():
        ws = Workspace(Path("examples") / name)
        assert set(ws.files) == {"shipping.py", "test_shipping.py"}
        assert len(grader.inputs[2]) == len(grader.expected) == 6


def test_no_unapproved_requests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FORGEAI_LIVE_ENABLED", raising=False)
    with patch("forgeai.benchmark.local") as client, pytest.raises(ValueError):
        run_benchmark(tmp_path / "out")
    client.assert_not_called()
    with pytest.raises(ValueError):
        Measured("openai/test", "fix", "")


@pytest.mark.parametrize(
    "raw,valid",
    [
        ('{"action":"read_file","path":"shipping.py"}', True),
        ('{"action":"read_file","path":"../outside.py"}', False),
        ('{"action":"run_tests","command":"ls"}', False),
        ('{"action":"complete"}', False),
        ("bad", False),
    ],
)
def test_tool_metric(raw: str, valid: bool) -> None:
    hashes = []
    for m in MODELS:
        measured = Measured(m, "same", "same")
        with patch.object(Live, "__call__", return_value=raw):
            assert measured("[]") == raw
        assert measured.calls[0]["valid"] is valid
        hashes.append(measured.calls[0]["schema_hash"])
    assert hashes[0] == hashes[1]
