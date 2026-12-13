"""Matched local shipping trial. Every arm opens a clean source overlay."""

import json
import time
from dataclasses import asdict
from pathlib import Path

from .coding import run
from .demo import shipping_grade
from .journal import Journal, digest
from .live import Live
from .workspace import Workspace


def compare(
    root: Path, model: str, task: str, *, tokens: int = 50000, seconds: float = 240
) -> list[dict[str, object]]:
    if model not in {"ollama_chat/qwen2.5:3b", "ollama_chat/qwen3:4b"}:
        raise ValueError("Comparison restricted to local Qwen models")
    original = Workspace(root)
    if set(original.files) != {"shipping.py", "test_shipping.py"}:
        raise ValueError("Use only the shipping fixture")
    packet = "Initial source: " + json.dumps(original.files, sort_keys=True) + "\n"
    rows: list[dict[str, object]] = []
    for mode in ("single", "tools", "correcting"):
        if not original.intact():
            raise ValueError("Fixture changed")
        provider = Live(
            model,
            task,
            mode=mode,
            packet=packet,
            tokens=tokens,
            seconds=seconds,
            disable_thinking=model.startswith("ollama_chat/qwen3"),
        )
        start = time.monotonic()
        report = run(
            root,
            provider,
            shipping_grade(),
            mode=mode,
            journal=Journal(),
            steps=20,
            container_seconds=45,
            seconds=seconds,
        )
        rows.append(
            {
                "mode": mode,
                "model": model,
                "source_hash": digest(original.files),
                "task": task,
                "elapsed": round(time.monotonic() - start, 3),
                "usage": asdict(provider.usage),
                "provider_error": provider.error,
                **asdict(report),
            }
        )
    return rows
