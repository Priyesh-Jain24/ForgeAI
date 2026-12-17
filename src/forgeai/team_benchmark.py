"""Six serial local trials. New fixture inputs are never imported on the host."""

import argparse
import json
import os
import time
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from typing import Any

from .coding import Evaluation, run
from .journal import Journal, digest
from .live import DEFAULT_MODEL, Live
from .resources import available_mib, local, managed
from .team import Team

type Case = tuple[str, str, str, str, list[tuple[int, int, int]]]
CASES: list[Case] = [
    (
        "clamp",
        "x, high",
        "min(x, high)",
        "Clamp x to the inclusive range zero to high.",
        [(-2, 8, 0), (4, 8, 4), (11, 8, 8), (-99, 0, 0), (42, 42, 42), (1, 0, 0)],
    ),
    (
        "distance",
        "a, b",
        "a - b",
        "Return the nonnegative distance between two integer coordinates.",
        [(1, 3, 2), (9, 4, 5), (3, 3, 0), (-8, 1, 9), (-3, -9, 6), (0, -4, 4)],
    ),
    (
        "multiple",
        "x, step",
        "x // step * step",
        "Round x up to the nearest multiple of positive step, preserving exact multiples.",
        [(5, 3, 6), (9, 3, 9), (0, 4, 0), (17, 7, 21), (1, 10, 10), (42, 6, 42)],
    ),
]


HOLDOUT: list[Case] = [
    (
        "overage",
        "used, quota",
        "quota - used",
        "Charge 3 per unit above quota and zero otherwise.",
        [(3, 5, 0), (6, 5, 3), (10, 5, 15), (0, 0, 0), (100, 99, 3), (2, 0, 6)],
    ),
    (
        "same_sign",
        "a, b",
        "a + b > 0",
        "Return true only if both numbers are strictly positive or both strictly negative.",
        [
            (2, 3, True),
            (-1, -2, True),
            (1, -1, False),
            (0, -8, False),
            (-3, 10, False),
            (0, 0, False),
        ],
    ),
    (
        "wrap",
        "start, delta",
        "start + delta",
        "Return the hour after adding signed delta on a 24-hour clock, always in 0 through 23.",
        [(23, 2, 1), (0, -1, 23), (12, 0, 12), (9, -60, 21), (22, 55, 5), (0, 24, 0)],
    ),
]


def trial(
    root: Path,
    task: str,
    grade: Evaluation,
    team: bool,
    helper: Evaluation | None = None,
    regression: Evaluation | None = None,
) -> dict[str, Any]:
    provider = (
        Team(DEFAULT_MODEL, task)
        if team
        else Live(DEFAULT_MODEL, task, disable_thinking=True, coding_index=True)
    )
    stop = Event()
    free: list[int] = []

    def sample() -> None:
        while not stop.is_set():
            value = available_mib()
            if value is not None:
                free.append(value)
            stop.wait(0.25)

    sampler = Thread(target=sample, daemon=True)
    sampler.start()
    from .sandbox import execute
    from .workspace import Workspace, protected

    journal = Journal(root.parent / "trial.db")
    started = time.monotonic()
    try:
        report = run(
            root,
            provider,
            grade,
            journal=journal,
            steps=20,
            seconds=150,
            container_seconds=25,
        )
        extra: dict[str, Any] = {}
        if regression:
            extra["changed_files"] = sorted(journal.state.get("overlay", {}))
            files = Workspace(root).base | journal.state.get("overlay", {})
            try:
                probe = execute(
                    {p: s for p, s in files.items() if not protected(p)},
                    25,
                    regression.inputs,
                    deadline=started + 150,
                )
                extra["regression"] = probe.code != 0 or json.dumps(
                    json.loads(probe.stdout)
                ) != json.dumps(regression.expected)
            except (RuntimeError, TimeoutError):
                extra["regression"] = None
            except (ValueError, RecursionError):
                extra["regression"] = True
            if report.outcome == "verified" and extra["regression"] is not False:
                report.outcome = "failed"
                report.reason = "Regression check did not pass"
        if helper and report.outcome == "verified":
            overlay = journal.verified(journal.id)["overlay"]
            extra["changed_files"] = sorted(overlay)
            files = Workspace(root).base | overlay
            ok = False
            try:
                result = execute(
                    {p: s for p, s in files.items() if not protected(p)},
                    25,
                    helper.inputs,
                    deadline=started + 150,
                )
                ok = result.code == 0 and json.dumps(json.loads(result.stdout)) == json.dumps(
                    helper.expected
                )
            except (ValueError, TimeoutError, RuntimeError, RecursionError):
                pass
            if not ok:
                report.outcome = "failed"
                report.reason = "Independent helper checks failed"
    finally:
        stop.set()
        sampler.join()
    seconds = time.monotonic() - started
    resident: dict[str, Any] = next(
        (m for m in local("ps")["models"] if m["name"] == "qwen3:4b"), {}
    )
    return dict(
        **extra,
        strategy="team" if team else "single",
        seconds=round(seconds, 2),
        outcome=report.outcome,
        reason=report.reason,
        usage=asdict(provider.usage),
        model_bytes=resident.get("size"),
        vram_bytes=resident.get("size_vram"),
        min_available_mib=min(free, default=None),
        intact=report.original_intact,
        actions=[e.get("action") for e in report.events],
        agents=[h.agent for h in provider.shared.transfers]
        if isinstance(provider, Team)
        else [],
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true")
    holdout = parser.parse_args().holdout
    os.environ.update(
        HF_HUB_OFFLINE="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        LITELLM_TELEMETRY="False",
        NO_PROXY="localhost,127.0.0.1",
    )
    from importlib import import_module

    import_module("litellm")
    with managed(DEFAULT_MODEL, docker=True), TemporaryDirectory() as folder:
        for i, (name, args, expr, goal, cases) in enumerate(HOLDOUT if holdout else CASES):
            root = Path(folder) / name
            root.mkdir()
            source = f"def {name}({args}):\n    return {expr}\n"
            tests = f"import unittest\nfrom shipping import {name}\n"
            tests += "class Tests(unittest.TestCase):\n"
            for j, (a, b, y) in enumerate(cases[:3]):
                tests += (
                    f"    def test_{j}(self):\n        self.assertEqual({name}({a},{b}),{y})\n"
                )
            (root / "shipping.py").write_bytes(source.encode())
            (root / "test_shipping.py").write_bytes(tests.encode())
            grade = Evaluation(
                ("shipping", name, [[a, b] for a, b, _ in cases[3:]]),
                [y for _, _, y in cases[3:]],
            )
            task = f"Fix {name} in shipping.py. {goal} Read source, reproduce, patch and test."
            for team in (bool(i % 2) ^ holdout, not (bool(i % 2) ^ holdout)):
                row = trial(root, task, grade, team)
                print(
                    json.dumps(dict(task=name, fixture=digest([source, tests]), **row)),
                    flush=True,
                )


if __name__ == "__main__":
    main()
