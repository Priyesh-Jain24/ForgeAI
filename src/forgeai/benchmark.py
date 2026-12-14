"""Opt-in local model comparison, one resident model and one trial at a time."""

import argparse
import json
import os
import time
from contextlib import ExitStack
from dataclasses import asdict
from importlib import import_module
from pathlib import Path
from typing import Any

from .coding import TOOL, Evaluation, run
from .demo import shipping_grade
from .journal import Journal, digest
from .live import Live, context
from .resources import local, managed
from .workspace import Workspace

MODELS = ("qwen2.5:3b", "qwen3:4b")
TASKS = {
    "shipping": (
        "Fix fee so orders meeting the free shipping threshold pay nothing "
        "and smaller orders pay the flat fee.",
        shipping_grade(),
    ),
    "cartons": (
        "Fix cartons so it returns the minimum number of cartons for all items, "
        "including a partially filled carton.",
        Evaluation(
            (
                "shipping",
                "cartons",
                [[0, 1], [1, 9], [40, 10], [41, 10], [20, 3], [1001, 1000]],
            ),
            [0, 1, 4, 5, 7, 2],
        ),
    ),
    "tracking": (
        "Fix longest_delay so it returns the longest consecutive run of ones "
        "anywhere in a binary scan list.",
        Evaluation(
            (
                "shipping",
                "longest_delay",
                [
                    [[]],
                    [[0, 0]],
                    [[1, 0]],
                    [[1, 1, 0, 1, 0]],
                    [[0, 1, 1, 1, 0]],
                    [[1, 0, 1, 1, 1, 1]],
                ],
            ),
            [0, 0, 1, 2, 3, 4],
        ),
    ),
}


class Measured(Live):
    def __init__(self, model: str, task: str, packet: str):
        if model not in MODELS:
            raise ValueError("Local benchmark model required")
        super().__init__("ollama_chat/" + model, task, packet=packet, disable_thinking=True)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, history: str) -> str:
        raw = super().__call__(history)
        _, schema = context(history)
        valid = False
        action = "invalid"
        try:
            tool = TOOL.validate_json(raw)
            action = tool.action
            obj = json.loads(raw)
            for option in schema["oneOf"]:
                props = option["properties"]
                if set(obj) == set(props) and all(
                    isinstance(v, str) and v in props[k].get("enum", [v])
                    for k, v in obj.items()
                ):
                    valid = True
                    break
        except ValueError:
            pass
        self.calls.append({"action": action, "valid": valid, "schema_hash": digest(schema)})
        return raw


def schedule() -> list[tuple[int, str, str]]:
    names = list(TASKS)
    return [
        (i + 1, model, name)
        for i in range(3)
        for model in (MODELS if i % 2 == 0 else MODELS[::-1])
        for name in names[i:] + names[:i]
    ]


NEW_TASKS = {
    "discount": (
        "Fix discount to calculate the percentage reduction rounded down to whole cents.",
        Evaluation(
            (
                "shipping",
                "discount",
                [[12, 0], [999, 20], [150, 50], [23, 100], [0, 30], [450, 5]],
            ),
            [0, 199, 75, 23, 0, 22],
        ),
    ),
    "duplicates": (
        "Fix distinct_count to count distinct parcel identifiers even when repeated.",
        Evaluation(
            (
                "shipping",
                "distinct_count",
                [[[]], [[1]], [[2, 2]], [[1, 2, 1, 3]], [[0, 0, 0, 0]], [[3, 5, 8]]],
            ),
            [0, 1, 1, 3, 1, 3],
        ),
    ),
    "overlap": (
        "Fix overlap so it measures the shared duration of two half-open time intervals.",
        Evaluation(
            (
                "shipping",
                "overlap",
                [
                    [0, 5, 2, 8],
                    [2, 3, 1, 8],
                    [4, 6, 6, 9],
                    [4, 5, 0, 1],
                    [1, 7, 2, 4],
                    [3, 3, 2, 8],
                ],
            ),
            [3, 1, 0, 0, 2, 0],
        ),
    ),
}


def run_benchmark(output: Path, *, include_new: bool = False) -> None:
    if os.getenv("FORGEAI_LIVE_ENABLED") != "1":
        raise ValueError("Explicit opt-in required")
    os.environ.update(
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        HF_HUB_OFFLINE="1",
        LITELLM_TELEMETRY="False",
        NO_PROXY="localhost,127.0.0.1",
    )
    import_module("litellm")
    installed = {m["name"]: m for m in local("tags")["models"]}
    if not all(m in installed for m in MODELS):
        raise RuntimeError("Missing local weights")
    previous = ""
    jobs = schedule()
    if include_new:
        jobs.extend((1, "qwen3:4b", name) for name in NEW_TASKS)
    with output.open("x", encoding="utf-8") as out, ExitStack() as resources:
        for trial, model, name in jobs:
            if previous != model:
                resources.close()
                print("Loading", model, flush=True)
                resources.enter_context(managed(model, docker=True))
                previous = model
            root = Path("examples") / name
            ws = Workspace(root)
            if set(ws.files) != {"shipping.py", "test_shipping.py"}:
                raise ValueError("Unexpected fixture")
            objective, grade = (TASKS | NEW_TASKS)[name]
            task = (
                objective
                + " Read code and reproduce failures. Make a minimal fix. Verify with tests."
            )
            packet = "Initial source: " + json.dumps(ws.files, sort_keys=True) + "\n"
            provider = Measured(model, task, packet)
            journal = Journal()
            started_at = time.time()
            start = time.monotonic()
            report = run(
                root,
                provider,
                grade,
                journal=journal,
                steps=20,
                seconds=240,
                container_seconds=45,
            )
            elapsed = round(time.monotonic() - start, 3)
            memory: dict[str, Any] = next(
                (m for m in local("ps")["models"] if m["name"] == model), {}
            )
            row = {
                "trial": trial,
                "model": model,
                "digest": installed[model]["digest"],
                "quantization": installed[model]["details"]["quantization_level"],
                "task": name,
                "prompt": task,
                "source_hash": digest(ws.files),
                "model_bytes": memory.get("size"),
                "vram_bytes": memory.get("size_vram"),
                "seconds": elapsed,
                "started_at": started_at,
                "calls": provider.calls,
                "usage": asdict(provider.usage),
                "error": provider.error,
                **asdict(report),
            }
            print(json.dumps(row), file=out, flush=True)
            print(
                trial,
                model,
                name,
                report.outcome,
                elapsed,
                provider.usage.requests,
                row["model_bytes"],
                flush=True,
            )
            if not report.original_intact or not ws.intact():
                raise RuntimeError("Fixture changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved-local-output", type=Path, required=True)
    run_benchmark(parser.parse_args().approved_local_output)
