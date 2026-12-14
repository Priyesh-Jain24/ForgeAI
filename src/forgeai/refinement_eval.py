"""Paired local retrieval only. Never expose grading metadata to retrieval."""

import ast
import hashlib
import json
from pathlib import Path
from time import perf_counter

from .hybrid import Dense, MiniLM, Retrieval, fuse, packet, store
from .hybrid_eval import TASKS, elapsed, rank
from .index import Index


def main() -> None:
    spec = Path("docs/retrieval-holdout.json").read_bytes().replace(b"\r\n", b"\n")
    if (
        hashlib.sha256(spec).hexdigest()
        != "ec2cbd5eee9e86986d223fc6941bb399730112e7222334195c1d8d5bdb4cf22f"
    ):
        raise ValueError("Changed holdout")
    model = MiniLM()
    for repo, tasks in json.loads(spec).items():
        root = Path(".tools", repo + "-repo", "django/utils" if repo == "django" else "src")
        idx = Index.open(root)
        search = Retrieval(idx)
        cases = [
            ("original", q, repo + "/" + file, line) for q, file, line in TASKS.get(repo, [])
        ]
        for q, path, symbol in tasks:
            (line,) = [
                n.lineno
                for n in ast.walk(ast.parse(idx.files[path]))
                if isinstance(n, ast.FunctionDef) and n.name == symbol
            ]
            cases.append(("holdout", q, path, line))
        with store(root) as db:
            dense = Dense(search, db, model)
            for group, q, path, line in cases:
                before = model.tokens
                start = perf_counter()
                semantic = dense.rank(q)
                dense_ms = elapsed(start)
                metrics = {}
                for method in ("baseline", "weighted", "expanded", "refined"):
                    start = perf_counter()
                    results = (
                        fuse(*search.sparse(q), semantic)
                        if method == "baseline"
                        else search.ranked(
                            q,
                            semantic,
                            expand=method != "weighted",
                            dependencies=method == "refined",
                        )
                    )
                    data = packet(results)
                    ms = elapsed(start)
                    keys = [(d["path"], d["line"]) for d in map(json.loads, data.splitlines())]
                    metrics[method] = dict(
                        rank=rank([c.key() for c in results], (path, line)),
                        packed=rank(keys, (path, line)),
                        size=len(data.encode()),
                        ms=ms,
                    )
                print(
                    json.dumps(
                        dict(
                            group=group,
                            repo=repo,
                            query=q,
                            metrics=metrics,
                            dense_ms=dense_ms,
                            query_tokens=model.tokens - before,
                            updated=dense.updated,
                            total_tokens=model.tokens,
                            digest=model.version,
                        )
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    main()
