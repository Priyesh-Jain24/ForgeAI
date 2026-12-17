"""One paired trial per sealed case. No model ever receives private probes."""

import argparse
import json
import os
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .coding import Evaluation
from .journal import digest
from .live import DEFAULT_MODEL
from .resources import managed
from .sandbox import execute
from .team_benchmark import trial
from .workspace import allowed, protected


def fixture(row: dict[str, Any]) -> dict[str, str]:
    files = dict(row["files"])
    if not all(allowed(path) and not protected(path) and "/" not in path for path in files):
        raise ValueError("Unsafe fixture")
    lines = [
        "import unittest",
        "from app import " + row["entry"],
        "class Tests(unittest.TestCase):",
    ]
    for i, (args, expected) in enumerate(row["public"]):
        lines.extend(
            [
                f"    def test_{i}(self):",
                f"        self.assertEqual({row['entry']}(*{args!r}), {expected!r})",
            ]
        )
    files["test_app.py"] = "\n".join(lines) + "\n"
    return files


def evaluation(mod: str, func: str, checks: list[Any]) -> Evaluation:
    return Evaluation((mod, func, [args for args, _ in checks]), [value for _, value in checks])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = [json.loads(s) for s in Path("benchmarks/holdout7.jsonl").read_text().splitlines()]
    if len({r["name"] for r in rows}) != len(rows):
        raise ValueError("Repeated ID")
    os.environ.update(
        HF_HUB_OFFLINE="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        LITELLM_TELEMETRY="False",
        NO_PROXY="localhost,127.0.0.1",
    )
    with (
        args.output.open("x", encoding="utf8") as out,
        managed(DEFAULT_MODEL, docker=True),
        TemporaryDirectory() as work,
    ):
        import_module("litellm")
        for i, row in enumerate(rows):
            root = Path(work) / str(i)
            root.mkdir()
            files = fixture(row)
            for path, content in files.items():
                (root / path).write_bytes(content.encode())
            regression = evaluation("app", row["entry"], [row["regression"]])
            base = execute(row["files"], 25, regression.inputs)
            if base.code or json.loads(base.stdout) != regression.expected:
                raise ValueError("Invalid regression baseline: " + row["name"])
            grade = evaluation("app", row["entry"], row["hidden"])
            helper = evaluation(row["helper"][0], row["helper"][1], row["direct"])
            for team in (bool(i % 2), not bool(i % 2)):
                result = trial(root, row["goal"], grade, team, helper, regression)
                record = dict(task=row["name"], fixture=digest(row), **result)
                print(json.dumps(record), file=out, flush=True)
                print(
                    i + 1,
                    row["name"],
                    result["strategy"],
                    result["outcome"],
                    result["seconds"],
                    flush=True,
                )


if __name__ == "__main__":
    main()
