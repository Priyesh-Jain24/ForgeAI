import json
import os
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

import pytest

from forgeai.coding import Evaluation, run
from forgeai.sandbox import Execution
from forgeai.workspace import Create, Patch, Workspace

ROOT = Path(__file__).parents[1] / "examples/shipping"
GRADE = Evaluation(("shipping", "fee", [[50]]), [0])
EDIT = '{"action":"apply_patch","path":"shipping.py","old":"return 5","new":"return 0"}'
TEST = '{"action":"run_tests"}'
DONE = '{"action":"complete"}'


@pytest.mark.parametrize(
    "name",
    [
        "../evil.py",
        "/tmp/x.py",
        r"C:\x.py",
        "a:stream.py",
        ".env",
        "evals/private.py",
        "test_shipping.py",
        "settings.py",
        "credentials.py",
        "CON.py",
        "shipping.py",
    ],
)
def test_denied(name: str) -> None:
    ws = Workspace(ROOT)
    with pytest.raises(ValueError):
        ws.edit(Create(action="create_file", path=name, content="x=1"))
    assert ws.intact() and not ws.diff()


def test_overlay() -> None:
    ws = Workspace(ROOT)
    ws.edit(Create(action="create_file", path="new.py", content="x=1\n"))
    ws.edit(Patch(action="apply_patch", path="new.py", old="1", new="2"))
    assert ws.status() == {"new.py": "A"}
    assert "+x=2" in ws.diff() and ws.intact()
    for name in ["test_shipping.py", "../outside.py", "evals/grade.py"]:
        with pytest.raises(ValueError):
            ws.edit(Patch(action="apply_patch", path=name, old="5", new="0"))


def test_link_escape(tmp_path: Path) -> None:
    root = tmp_path / "src"
    root.mkdir()
    (root / "ok.py").write_text("x=1")
    outside = tmp_path / "external"
    outside.mkdir()
    (outside / "external.py").write_text("x=2")
    link = root / "outside"
    if os.name == "nt":
        try:
            import_module("_winapi").CreateJunction(str(outside), str(link))
        except PermissionError:
            pytest.skip("Junctions disabled")
        assert link.is_junction()
    else:
        link.symlink_to(outside, target_is_directory=True)
    assert list(Workspace(root).files) == ["ok.py"]
    with pytest.raises(ValueError):
        Workspace(link)


def test_stall_and_limits() -> None:
    assert run(ROOT, lambda _: DONE, GRADE).outcome == "blocked"
    assert run(ROOT, lambda _: DONE, GRADE, seconds=0).outcome == "budget-exceeded"
    assert run(ROOT, lambda _: "bad", GRADE, steps=1).outcome == "budget-exceeded"
    with patch("forgeai.coding.execute", return_value=Execution(1, "", "failure", 1)):
        assert run(ROOT, lambda _: TEST, GRADE, retries=0).outcome == "budget-exceeded"


def test_missing_docker() -> None:
    with patch("forgeai.sandbox.subprocess.Popen", side_effect=FileNotFoundError):
        assert run(ROOT, lambda _: TEST, GRADE).outcome == "blocked"


def test_stale_and_independent() -> None:
    extra = json.dumps({"action": "create_file", "path": "other.py", "content": "x=2"})
    calls = iter([EDIT, TEST, extra, DONE])
    with patch("forgeai.coding.execute", return_value=Execution(0, "", "OK", 1)) as mocked:
        assert run(ROOT, lambda _: next(calls), GRADE, steps=4).outcome == "budget-exceeded"
        assert mocked.call_count == 1
        calls = iter([EDIT, TEST, DONE])
        assert run(ROOT, lambda _: next(calls), GRADE).outcome == "failed"
        assert "test_shipping.py" not in mocked.call_args.args[0]


def test_detect_external_change(tmp_path: Path) -> None:
    source = tmp_path / "a.py"
    source.write_text("x=0")

    def decide(_: str) -> str:
        source.write_text("x=1")
        return DONE

    assert not run(tmp_path, decide, GRADE, steps=1).original_intact
