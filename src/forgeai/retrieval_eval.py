"""Opt-in paired local inspection evaluation. Grading data never enters the model context."""

import ast
import hashlib
import json
import os
import time
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .index import Index, Lookup
from .inspection import inspect_tree
from .live import DEFAULT_MODEL, Live

CASES = {
    "pytest": ["FixtureDef", "CallInfo", "Metafunc"],
    "django": ["QuerySet", "URLResolver", "QueryDict"],
}


def definitions(files: dict[str, str], *, classes: bool = False) -> dict[str, tuple[str, int]]:
    found: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for path, source in files.items():
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            continue
        for node in tree.body if classes else ast.walk(tree):
            if classes and not isinstance(node, ast.ClassDef):
                continue
            if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                found[node.name].append((path, node.lineno))
    return {k: v[0] for k, v in found.items() if len(v) == 1}


def retrieval(idx: Index, truth: dict[str, tuple[str, int]]) -> dict[str, Any]:
    names = sorted(truth, key=lambda n: hashlib.sha256(n.encode()).digest())[:100]
    rows = []
    for name in names:
        hits = idx.lookup(Lookup(action="find_symbol", query=name))
        symbols = [(h["path"], h["line"]) for h in hits]
        lexical: list[tuple[str, int]] = []
        for p, source in sorted(idx.files.items()):
            if name.casefold() in source.casefold():
                lexical.extend(
                    (p, i)
                    for i, line in enumerate(source.splitlines(), 1)
                    if name.casefold() in line.casefold()
                )
            if len(lexical) >= 5:
                break

        def rank(matches: list[tuple[str, int]], name: str = name) -> int | None:
            return matches.index(truth[name]) + 1 if truth[name] in matches[:5] else None

        rows.append(
            {
                "name": name,
                "expected": truth[name],
                "indexed": rank(symbols),
                "lexical": rank(lexical),
            }
        )
    return {"stats": idx.stats(), "ranks": rows}


NEW_CASES = {
    "pytest": ["MarkGenerator", "TerminalReporter", "ExceptionInfo"],
    "django": ["BaseHandler", "StreamingHttpResponse", "ModelForm"],
}


def evaluate(output: Path, *, include_new: bool = False) -> None:
    if os.getenv("FORGEAI_LIVE_ENABLED") != "1":
        raise ValueError("Local approval required")
    prior = (
        [json.loads(line) for line in output.read_text(encoding="utf8").splitlines()]
        if output.exists()
        else []
    )
    completed = {(r["repo"], r["name"], r["mode"]) for r in prior if "mode" in r}
    with output.open("a", encoding="utf8") as out:
        for repo, names in CASES.items():
            idx = Index.open(Path(".tools") / (repo + "-repo"))
            files = {p: s.splitlines() for p, s in idx.files.items()}
            truth = definitions(idx.files, classes=True)
            if not any(r["repo"] == repo and "ranks" in r for r in prior):
                metrics = retrieval(idx, definitions(idx.files))
                print(json.dumps({"repo": repo, **metrics}), file=out, flush=True)
            print(repo, idx.stats(), flush=True)
            for i, name in enumerate(names + (NEW_CASES[repo] if include_new else [])):
                path, line = truth[name]
                expected = files[path][line - 1].strip()
                qualifier = "top-level " if name == "ModelForm" else ""
                task = (
                    f"Locate the {qualifier}class definition of {name}. Return the exact class "
                    "declaration line as answer, including its colon, and cite path and line."
                )
                modes = ("lexical", "indexed") if i % 2 == 0 else ("indexed", "lexical")
                for mode in modes if name in names else ("indexed",):
                    if (repo, name, mode) in completed:
                        continue
                    agent = Live(
                        DEFAULT_MODEL, task, mode=mode, disable_thinking=True, tokens=25000
                    )
                    start = time.monotonic()
                    actions: list[str] = []

                    def decide(
                        history: str, agent: Live = agent, actions: list[str] = actions
                    ) -> str:
                        raw = agent(history)
                        try:
                            actions.append(json.loads(raw)["action"])
                        except (ValueError, KeyError, TypeError):
                            actions.append("invalid")
                        return raw

                    try:
                        ok, answer = inspect_tree(
                            files,
                            decide,
                            index=idx if mode == "indexed" else None,
                            compact=True,
                        )
                    except (RuntimeError, OSError):
                        ok, answer = False, "Provider error"
                    passed = ok and answer == f"{expected} [{path}:{line}]"
                    row = {
                        "new": name not in names,
                        "repo": repo,
                        "name": name,
                        "mode": mode,
                        "model": DEFAULT_MODEL,
                        "expected": expected,
                        "location": [path, line],
                        "answer": answer,
                        "passed": passed,
                        "usage": asdict(agent.usage),
                        "error": agent.error,
                        "seconds": round(time.monotonic() - start, 3),
                        "actions": actions,
                    }
                    print(json.dumps(row), file=out, flush=True)
                    print(repo, name, mode, passed, agent.usage.requests, actions, flush=True)


if __name__ == "__main__":
    evaluate(Path("docs/retrieval-trials.jsonl"))
