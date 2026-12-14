"""Explicitly authorized, local paired evaluation. Only filtered source enters retrieval."""

import argparse
import ast
import ctypes
import json
import os
import re
from dataclasses import asdict
from pathlib import Path
from time import perf_counter
from typing import Any

from .coding import BudgetExceeded
from .hybrid import Dense, MiniLM, Retrieval, fuse, packet, store, words
from .index import Index, Lookup
from .inspection import DECISION, Complete, Read, inspect_tree
from .live import DEFAULT_MODEL, Live
from .resources import available_mib, local, managed

TASKS = {
    "flask": [
        ("Configure the application logger and attach a default handler", "logging.py", 58),
        ("Determine when a permanent session cookie expires", "sessions.py", 237),
        ("Render a template from inline source as a stream", "templating.py", 207),
        (
            "Let a test client modify the session before a request using a context manager",
            "testing.py",
            136,
        ),
        (
            "Choose automatic escaping based on the template filename extension",
            "sansio/app.py",
            536,
        ),
        ("Enumerate registered blueprints in registration order", "sansio/app.py", 597),
    ],
    "requests": [
        ("Turn a dictionary of cookies into a jar", "cookies.py", 521),
        ("Iterate a streamed response one line at a time", "models.py", 857),
        ("Turn HTTP client and server errors into an exception", "models.py", 999),
        ("Reapply percent quoting to a URI after unquoting", "utils.py", 650),
        ("Build the library's standard user agent header", "utils.py", 881),
        ("Infer JSON byte encoding using nulls and byte order marks", "utils.py", 947),
    ],
}


def emit(**data: Any) -> None:
    peak = None
    if os.name == "nt":
        counters = (ctypes.c_uint64 * 10)()
        if ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(-1), ctypes.byref(counters), 80
        ):
            peak = counters[1] // 1048576
    models = {
        m["name"]: [m["size"] // 1048576, m["size_vram"] // 1048576]
        for m in local("ps")["models"]
    }
    print(
        json.dumps(dict(**data, peak_mib=peak, free_mib=available_mib(), models=models)),
        flush=True,
    )


def elapsed(start: float) -> float:
    return round((perf_counter() - start) * 1000, 2)


def rank(keys: list[tuple[str, int]], target: tuple[str, int]) -> int | None:
    return keys.index(target) + 1 if target in keys[:5] else None


class Trace:
    """Observe structured actions only. Never persist source, answers or reasoning."""

    def __init__(self, provider: Live):
        self.provider = provider
        self.keys = [
            (d["path"], d["line"]) for d in map(json.loads, provider.packet.splitlines())
        ]
        self.actions: list[str] = []
        self.positions: list[int | None] = []

    def __call__(self, history: str) -> str:
        raw = self.provider(history)
        try:
            decision = DECISION.validate_json(raw)
            self.actions.append(decision.action)
            if isinstance(decision, (Read, Complete)):
                line = decision.start if isinstance(decision, Read) else decision.line
                self.positions.append(rank(self.keys, (decision.path, line)))
        except ValueError:
            self.actions.append("invalid")
        return raw


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locate", action="store_true", help="Warm-cache guided comparison")
    guided = parser.parse_args().locate
    model = MiniLM()
    trials = []
    for repo, tasks in TASKS.items():
        root = Path(".tools", repo + "-repo", "src")
        idx = Index.open(root)
        start = perf_counter()
        search = Retrieval(idx)
        with store(root) as db:
            dense = Dense(search, db, model, cached_only=guided)
            emit(
                repo=repo,
                version=model.version,
                updated=dense.updated,
                build_ms=elapsed(start),
                inputs=model.inputs,
                embedding_tokens=model.tokens,
            )
        start = perf_counter()
        with store(root) as db:
            dense = Dense(Retrieval(idx), db, model, cached_only=guided)
            emit(repo=repo, warm_ms=elapsed(start), updated=dense.updated)
            for q, file, line in tasks:
                path = repo + "/" + file
                name = next(
                    n.name
                    for n in ast.walk(ast.parse(idx.files[path]))
                    if isinstance(n, ast.FunctionDef) and n.lineno == line
                )
                target = path, line
                start = perf_counter()
                hits = indexed_hits(idx, q)
                indexed_ms = elapsed(start)
                start = perf_counter()
                sparse = search.sparse(q)
                lexical = fuse(*sparse)
                sparse_ms = elapsed(start)
                start = perf_counter()
                hybrid = search.ranked(q, dense.rank(q))
                context = packet(hybrid)
                hybrid_ms = elapsed(start)
                emit(
                    repo=repo,
                    q=q,
                    indexed=rank(hits, target),
                    sparse=rank([c.key() for c in lexical], target),
                    hybrid=rank([c.key() for c in hybrid], target),
                    indexed_ms=indexed_ms,
                    sparse_ms=sparse_ms,
                    hybrid_ms=hybrid_ms,
                    inputs=model.inputs,
                    embedding_tokens=model.tokens,
                )
                declarations = {c.key(): c for c in search.items if c.start == c.line}
                baseline = packet([declarations[k] for k in hits if k in declarations])
                trials.append((idx, q, path, line, name, context, baseline))
    if model.inputs > (12 if guided else 5000) or model.tokens > (10000 if guided else 214000):
        raise RuntimeError("Evaluation budget exceeded")
    calls = 0
    used = model.tokens
    with managed():
        for i, (idx, q, path, line, name, context, baseline) in enumerate(trials):
            for arm in ["indexed", "hybrid"] if i % 2 == 0 else ["hybrid", "indexed"]:
                task = q + ". Identify the implementing Python function. Read its definition, "
                task += "then return only its short name and cite the def line. "
                task += "If given candidates, read the best match first using line as start."
                provider = Live(
                    DEFAULT_MODEL,
                    task,
                    mode="locate" if guided else "indexed",
                    disable_thinking=True,
                    tokens=16000,
                    packet=context if arm == "hybrid" else baseline if guided else "",
                )
                trace = Trace(provider)
                if guided and (calls >= 96 or used + 16000 > 250000):
                    raise RuntimeError("Comparison safety cap reached")
                start = perf_counter()
                try:
                    ok, msg = inspect_tree(
                        {p: s.splitlines() for p, s in idx.files.items()},
                        trace,
                        steps=min(10, 96 - calls) if guided else 10,
                        index=idx,
                        compact=True,
                    )
                    citation = msg.endswith(f" [{path}:{line}]")
                    correct = (
                        ok
                        and citation
                        and bool(re.search(r"\b" + name + r"\b", msg.rsplit(" [", 1)[0]))
                    )
                    status = "verified" if correct else "wrong" if ok else "unfinished"
                    if not ok:
                        status = (
                            "blocked"
                            if trace.actions[-1:] == ["blocked"]
                            else "stalled"
                            if msg.startswith("Stalled")
                            else "steps"
                        )
                except BudgetExceeded:
                    status = "budget"
                except RuntimeError:
                    status = "inference_error"
                calls += provider.usage.requests
                used += provider.usage.input_tokens + provider.usage.output_tokens
                emit(
                    q=q,
                    arm=arm,
                    status=status,
                    ms=elapsed(start),
                    usage=asdict(provider.usage),
                    actions=trace.actions,
                    positions=trace.positions,
                    candidates=len(trace.keys),
                    target_rank=rank(trace.keys, (path, line)),
                    packet_bytes=len(provider.packet.encode()),
                )


def indexed_hits(idx: Index, q: str) -> list[tuple[str, int]]:
    """Vote across the existing find_symbol tool's top ten results per query word."""
    from collections import Counter

    votes: Counter[tuple[str, int]] = Counter()
    for term in sorted(set(words(q))):
        if len(term) > 2:
            for h in idx.lookup(Lookup(action="find_symbol", query=term)):
                votes[h["path"], h["line"]] += 1
    return [k for k, _ in votes.most_common(5)]


if __name__ == "__main__":
    main()
