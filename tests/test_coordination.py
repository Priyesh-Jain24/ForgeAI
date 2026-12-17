"""No fixture code runs on the host."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from forgeai.coding import Evaluation, run
from forgeai.coordination import Batch, Coordinator, FunctionEdit, conflicts, expand, packet
from forgeai.holdout import fixture
from forgeai.journal import Journal
from forgeai.live import DEFAULT_MODEL, Live
from forgeai.sandbox import Execution

FILES = {
    "rate.py": "def rate(x):\n    return x+1\n",
    "app.py": "from rate import rate as fee\ndef cost(x):\n    return fee(x)-2\n",
    "test_app.py": (
        "import unittest\nfrom app import cost\nclass Tests(unittest.TestCase):\n"
        "    def test_one(self): self.assertEqual(cost(1), 4)\n"
    ),
}
RATE = FunctionEdit(
    target="rate.py:rate", replacement="def rate(x, *, factor):\n    return x * factor"
)
COST = FunctionEdit(
    target="app.py:cost", replacement="def cost(x):\n    return fee(x, factor=3)+1"
)
PLAN = Batch(edits=[RATE, COST])


def test_binding_and_neighbors() -> None:
    files = FILES | {f"a{i}.py": "def other(): pass" for i in range(9)}
    code, anchors = packet(files, "cost", "app.py", "")
    assert "test_app" not in code and RATE.target in anchors and COST.target in anchors
    with pytest.raises(ValueError, match="incompatible"):
        expand(Batch(edits=[RATE]), files, anchors)
    assert len(expand(PLAN, files, anchors)) == 2
    assert conflicts({"rate.py": RATE.replacement, "app.py": "import rate as r\nr.rate(1, 2)"})
    assert not conflicts(
        {"rate.py": "def rate(x, /, *, factor=3): pass", "app.py": FILES["app.py"]}
    )


@pytest.mark.parametrize(
    "edit",
    [
        FunctionEdit(target="test_app.py:bad", replacement="pass"),
        FunctionEdit(target="../rate.py:rate", replacement="pass"),
        FunctionEdit(target=RATE.target, replacement="def rate(): pass\nextra=1"),
        FunctionEdit(target=RATE.target, replacement="def rate(:"),
        FunctionEdit(target=RATE.target, replacement=FILES["rate.py"]),
        FunctionEdit(target=RATE.target, replacement="def renamed(): pass"),
    ],
)
def test_invalid_edits(edit: FunctionEdit) -> None:
    with pytest.raises(ValueError):
        expand(Batch(edits=[edit]), FILES, packet(FILES, "", "", "")[1])


def test_context_rejects_duplicate_identifiers_and_oversize_imports() -> None:
    with pytest.raises(ValueError, match="Ambiguous"):
        packet({"a.py": "def repeated(): pass\ndef repeated(): pass"}, "", "", "")
    code, _ = packet({"a.py": "import " + "large" * 100 + "\ndef ok(): pass"}, "", "", "")
    assert "large" * 100 not in code and "a.py:ok" in code


def test_multiple_spans() -> None:
    files = {"a.py": "def a(): return 1\r\n# keep\r\ndef b(): return 2\r\n"}
    edits = [
        FunctionEdit(target=f"a.py:{n}", replacement=f"def {n}():\n    return 3") for n in "ba"
    ]
    anchors = packet(files, "", "", "")[1]
    with pytest.raises(ValueError):
        expand(Batch(edits=edits * 2), files, anchors)
    (patch,) = expand(Batch(edits=edits), files, anchors)
    assert (
        patch.old == files["a.py"]
        and patch.new.count("3\r\n") == 2
        and "# keep\r\n" in patch.new
    )


def test_replan_and_revision_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = iter([Batch(edits=[RATE]), PLAN])
    prompts = []

    def infer(self: Live, messages: list[Any], schema: dict[str, Any]) -> str:
        prompts.append(messages[-1]["content"])
        return next(replies).model_dump_json()

    monkeypatch.setattr(Live, "infer", infer)
    model = Live(DEFAULT_MODEL, "fix")
    c = Coordinator(model, FILES, {})
    assert c.decide("[]") == "{}"
    c.decide("[]")
    assert "incompatible" in prompts[-1]
    with pytest.raises(ValueError, match="Stale"):
        Coordinator(model, FILES, {"queue": c.queue}).decide("[]")


def test_holdout_isolation() -> None:
    rows = [
        json.loads(line) for line in Path("benchmarks/holdout7.jsonl").read_text().splitlines()
    ]
    assert len({row["name"] for row in rows}) == len(rows) >= 20
    for row in rows:
        files = fixture(row)
        assert len(files) >= 3 and files == fixture(
            {**row, "hidden": [], "direct": [], "regression": []}
        )
        assert row["hidden"] and row["direct"]
        public_args = [args for args, _ in row["public"]]
        assert all(args not in public_args for args, _ in row["hidden"])
        assert row["regression"][0] not in public_args
    with pytest.raises(ValueError):
        fixture({"files": {"../outside.py": ""}})


@pytest.mark.skipif(os.getenv("FORGEAI_DOCKER_TESTS") != "1", reason="Docker opt-in")
def test_resume_per_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "src"
    root.mkdir()
    for name, source in FILES.items():
        (root / name).write_bytes(source.encode())
    responses = iter([PLAN.model_dump_json()])
    monkeypatch.setattr(Live, "infer", lambda *_: next(responses))
    db = tmp_path / "db"
    j = Journal(db)
    approval = ""
    for name in ["rate.py", "app.py", ""]:
        result = run(
            root,
            Live(DEFAULT_MODEL, "fix"),
            Evaluation(("app", "cost", [[3]]), [10]),
            journal=j,
            review=True,
            approve=approval,
            container_seconds=25,
        )
        if name:
            assert result.outcome == "awaiting-approval" and name in result.proposal
            j = Journal(db, j.id)
            assert approval != j.state["approval"]
            approval = j.state["approval"]
    assert result.outcome == "verified" and result.original_intact


def test_public_feedback_replans_without_oracle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path, source in FILES.items():
        (tmp_path / path).write_bytes(source.encode())
    prompts = []
    replies = iter(
        [
            Batch(
                edits=[FunctionEdit(target=RATE.target, replacement="def rate(x): return x+2")]
            ),
            PLAN,
        ]
    )

    def infer(self: Live, messages: list[Any], schema: dict[str, Any]) -> str:
        prompts.append(messages[-1]["content"])
        return next(replies).model_dump_json()

    monkeypatch.setattr(Live, "infer", infer)
    results = iter(
        [
            Execution(1, "", "baseline failure", 0.1),
            Execution(1, "", "second failure", 0.1),
            Execution(0, "", "OK", 0.1),
            Execution(0, "[12345678]", "", 0.1),
        ]
    )
    monkeypatch.setattr("forgeai.coding.execute", lambda *args, **kwargs: next(results))
    report = run(
        tmp_path, Live(DEFAULT_MODEL, "fix"), Evaluation(("app", "cost", [[10000]]), [12345678])
    )
    assert report.outcome == "verified"
    assert len(prompts) == 2 and "second failure" in prompts[1] and "x+2" in prompts[1]
    assert "12345678" not in str(prompts) and "10000" not in str(prompts)
    assert [e["action"] for e in report.events].count("apply_patch") == 3


def test_bad_source_is_contained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for path, source in (FILES | {"rate.py": "def broken("}).items():
        (tmp_path / path).write_bytes(source.encode())
    monkeypatch.setattr(
        "forgeai.coding.execute", lambda *args, **kwargs: Execution(1, "", "SyntaxError", 0.1)
    )
    report = run(tmp_path, Live(DEFAULT_MODEL, "fix"), Evaluation(("app", "cost", [[3]]), [10]))
    assert report.outcome == "blocked" and report.original_intact
