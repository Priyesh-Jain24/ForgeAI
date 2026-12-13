import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from forgeai.inspection import inspect_tree, snapshot
from forgeai.providers import live, scripted


@pytest.mark.parametrize("name", ["cart.py", "nested/offers.py"])
def test_variants(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    source = "\n" * 110 + "def discount(): raise RuntimeError"
    path.write_text(source)
    assert inspect_tree(snapshot(tmp_path), scripted("discount")) == (
        True,
        f"First literal match [{name}:111]",
    )
    assert path.read_text() == source


def test_denied_files(tmp_path: Path) -> None:
    (tmp_path / "settings.py").write_text("private")
    (tmp_path / "unsafe.py").write_text("password = 'dummy'")
    (tmp_path / "big.py").write_text("x" * 16385)
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals/hidden.py").write_text("hidden")
    assert snapshot(tmp_path) == {}


def test_hardlink(tmp_path: Path) -> None:
    (tmp_path / "settings.py").write_text("private")
    try:
        os.link(tmp_path / "settings.py", tmp_path / "link.py")
    except PermissionError:
        pytest.skip("Filesystem denies hardlink creation")
    assert snapshot(tmp_path) == {}


def test_recovery_and_evidence() -> None:
    replies = iter(
        [
            "not json",
            '{"action":"read_file","path":"../outside.py"}',
            '{"action":"complete","answer":"ok","path":"x.py","line":1}',
            '{"action":"list_directory"}',
            '{"action":"read_file","path":"x.py"}',
            '{"action":"complete","answer":"ok","path":"x.py","line":1}',
        ]
    )

    def decide(history: str) -> str:
        events = json.loads(history)
        if len(events) == 5:
            assert "error" in events[0]
            assert events[1]["result"] == "Unavailable path"
            assert "Cite" in events[2]["result"]
            assert events[3]["result"] == ["x.py"]
        return next(replies)

    assert inspect_tree({"x.py": ["x"]}, decide) == (True, "ok [x.py:1]")


def test_bounded() -> None:
    assert inspect_tree({}, lambda _: '{"action":"shell"}', steps=2) == (
        False,
        "Decision budget exhausted.",
    )
    assert not inspect_tree({}, scripted("missing"))[0]


def test_mocked_live_adapter() -> None:
    with patch("forgeai.providers.import_module") as module:
        message = SimpleNamespace(content='{"action":"blocked","reason":"empty"}')
        module.return_value.completion.return_value.choices = [SimpleNamespace(message=message)]
        assert inspect_tree({}, live("openai/test", "inspect")) == (False, "empty")
        module.return_value.completion.assert_called_once()
