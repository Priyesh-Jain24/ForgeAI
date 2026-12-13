"""Python structure extracted from approved snapshots only. Never import target modules."""

import hashlib
import json
import sqlite3
from contextlib import closing
from itertools import islice
from pathlib import Path
from typing import Any, Literal

import tree_sitter_python
from pydantic import BaseModel, ConfigDict, Field
from tree_sitter import Language, Node, Parser

PYTHON = Language(tree_sitter_python.language())


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["find_symbol", "find_references", "imports", "dependencies", "dependents"]
    query: str = Field(min_length=1, max_length=240)


def text(node: Node) -> str:
    return (node.text or b"").decode("utf8")


def parse(source: str) -> dict[str, Any]:
    tree = Parser(PYTHON).parse(source.encode())
    symbols = []
    imports = []
    refs: dict[str, list[int]] = {}
    stack = [(tree.root_node, "")]
    while stack:
        node, scope = stack.pop()
        kind = node.type
        line = node.start_point.row + 1
        if kind in {"function_definition", "class_definition"}:
            name = node.child_by_field_name("name")
            if name:
                scope = scope + ("." if scope else "") + text(name)
                symbols.append([scope, kind.split("_")[0], line, node.end_point.row + 1])
        elif kind == "identifier":
            key = text(node)
            if len(key) <= 240:
                refs.setdefault(key, []).append(line)
        elif kind in {"import_statement", "import_from_statement"}:
            base = node.child_by_field_name("module_name")
            names = node.children_by_field_name("name")
            if not names and base:
                imports.append([text(base), "*", "", line])
            for item in names:
                alias = item.child_by_field_name("alias")
                target = item.child_by_field_name("name") or item
                imports.append(
                    [
                        text(base) if base else text(target),
                        text(target) if base else "",
                        text(alias) if alias else "",
                        line,
                    ]
                )
        stack.extend((child, scope) for child in reversed(node.named_children))
    return dict(symbols=symbols, imports=imports, refs=refs, error=tree.root_node.has_error)


def module(path: str) -> str:
    parts = path.removesuffix(".py").split("/")
    if parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def resolve(path: str, base: str, name: str, modules: dict[str, str]) -> str | None:
    depth = len(base) - len(base.lstrip("."))
    if depth:
        parent = module(path).split(".")
        if not path.endswith("__init__.py"):
            parent.pop()
        if depth > len(parent) + 1:
            return None
        base = ".".join(parent[: len(parent) - depth + 1] + [base[depth:]]).strip(".")
    return modules.get((base + "." + name).strip(".")) or modules.get(base)


class Index:
    def __init__(self, files: dict[str, str], cache: Path | None = None, repo: str = ""):
        self.files = files
        self.units: dict[str, dict[str, Any]] = {}
        self.parsed = 0
        self.removed = 0
        if cache:
            if any(p.is_symlink() or p.is_junction() for p in (cache, *cache.parents)) or (
                cache.exists() and cache.stat().st_nlink != 1
            ):
                raise ValueError("Linked index path")
            cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(cache or ":memory:")) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS units_v1(repo,path,hash,data,"
                "PRIMARY KEY(repo,path))"
            )
            db.execute("BEGIN IMMEDIATE")
            stale = {
                p for (p,) in db.execute("SELECT path FROM units_v1 WHERE repo=?", (repo,))
            } - files.keys()
            self.removed = len(stale)
            db.executemany(
                "DELETE FROM units_v1 WHERE repo=? AND path=?", ((repo, p) for p in stale)
            )
            for path, source in sorted(files.items()):
                sha = hashlib.sha256(source.encode()).hexdigest()
                row = db.execute(
                    "SELECT data FROM units_v1 WHERE repo=? AND path=? AND hash=?",
                    (repo, path, sha),
                ).fetchone()
                if row:
                    unit = json.loads(row[0])
                else:
                    unit = parse(source)
                    self.parsed += 1
                    db.execute(
                        "INSERT OR REPLACE INTO units_v1 VALUES(?,?,?,?)",
                        (repo, path, sha, json.dumps(unit)),
                    )
                self.units[path] = unit
        modules = {module(p): p for p in self.units}
        self.edges: dict[str, set[str]] = {p: set() for p in files}
        for p, unit in self.units.items():
            for base, name, _, _ in unit["imports"]:
                target = resolve(p, base, name, modules)
                if target and target != p:
                    self.edges[p].add(target)

    @classmethod
    def open(cls, root: Path, cache: Path = Path(".forgeai/index.sqlite3")) -> "Index":
        from .inspection import sources

        return cls(sources(root, indexing=True), cache, str(root.resolve()))

    def stats(self) -> dict[str, int]:
        return {
            "files": len(self.units),
            "parsed": self.parsed,
            "removed": self.removed,
            "symbols": sum(len(u["symbols"]) for u in self.units.values()),
            "edges": sum(map(len, self.edges.values())),
            "syntax_errors": sum(u["error"] for u in self.units.values()),
        }

    def lookup(self, tool: Lookup) -> list[Any]:
        q = tool.query
        if tool.action == "imports":
            return [
                dict(module=b, name=n, alias=a, line=i)
                for b, n, a, i in self.units.get(q, {}).get("imports", [])[:20]
            ]
        if tool.action == "dependencies":
            return sorted(self.edges.get(q, set()))[:20]
        if tool.action == "dependents":
            return sorted(p for p, deps in self.edges.items() if q in deps)[:20]
        if tool.action == "find_references":
            return list(
                islice(
                    (
                        dict(path=p, line=i)
                        for p, u in self.units.items()
                        for i in sorted(set(u["refs"].get(q, [])))
                    ),
                    20,
                )
            )
        hits = []
        for p, u in self.units.items():
            for name, kind, start, end in u["symbols"]:
                short = name.split(".")[-1]
                if q.casefold() in name.casefold():
                    rank = (
                        name != q,
                        short != q,
                        short.casefold() != q.casefold(),
                        len(name),
                        p,
                        start,
                    )
                    hits.append((rank, dict(path=p, name=name, kind=kind, line=start, end=end)))
        return [hit for _, hit in sorted(hits, key=lambda pair: pair[0])[:10]]
