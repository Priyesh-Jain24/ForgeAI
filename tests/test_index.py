import json
from pathlib import Path

from forgeai.coding import run
from forgeai.demo import shipping_grade
from forgeai.index import Index, Lookup
from forgeai.inspection import inspect_tree
from forgeai.live import DEFAULT_MODEL, context
from forgeai.retrieval_eval import definitions, retrieval


def test_structure_and_locations() -> None:
    source = """# Target
class Target:
    @staticmethod
    async def run():
        def inner(): pass
        return inner()
value = 'Target'
other = Target()
"""
    idx = Index({"a.py": source, "broken.py": "def oops(:"})
    assert idx.stats()["syntax_errors"] == 1
    assert idx.lookup(Lookup(action="find_symbol", query="Target.run"))[0] == {
        "name": "Target.run",
        "kind": "function",
        "line": 4,
        "end": 6,
        "path": "a.py",
    }
    assert (
        idx.lookup(Lookup(action="find_symbol", query="inner"))[0]["name"] == "Target.run.inner"
    )
    assert idx.lookup(Lookup(action="find_references", query="Target")) == [
        {"path": "a.py", "line": 2},
        {"path": "a.py", "line": 8},
    ]
    assert idx.lookup(Lookup(action="dependencies", query="../outside.py")) == []


def test_dependencies() -> None:
    files = {
        "src/pkg/__init__.py": "from . import api",
        "src/pkg/api.py": "from .sub.util import task as t\nimport os, pkg.data as d",
        "src/pkg/sub/util.py": "from .. import data\ndef task(): pass",
        "src/pkg/data.py": "import pkg.api",
    }
    idx = Index(files)
    assert idx.edges["src/pkg/__init__.py"] == {"src/pkg/api.py"}
    assert idx.lookup(Lookup(action="dependencies", query="src/pkg/api.py")) == [
        "src/pkg/data.py",
        "src/pkg/sub/util.py",
    ]
    assert idx.lookup(Lookup(action="dependents", query="src/pkg/data.py")) == [
        "src/pkg/api.py",
        "src/pkg/sub/util.py",
    ]
    imports = idx.lookup(Lookup(action="imports", query="src/pkg/api.py"))
    assert [i["alias"] for i in imports] == ["t", "", "d"]


def test_incremental(tmp_path: Path) -> None:
    cache = tmp_path / "index.sqlite"
    files = {"a.py": "import b", "b.py": "def old(): pass"}
    assert Index(files, cache, "a").parsed == 2
    assert Index(files, cache, "a").parsed == 0
    assert Index(files, cache, "b").parsed == 2
    files["b.py"] = "def new(): pass"
    idx = Index(files, cache, "a")
    assert idx.parsed == 1 and not idx.lookup(Lookup(action="find_symbol", query="old"))
    files["c.py"] = files.pop("b.py")
    idx = Index(files, cache, "a")
    assert idx.removed == 1 and idx.parsed == 1 and not idx.edges["a.py"]


def test_index_security(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / "large.py").write_text("#" * 20000 + "\ndef visible(): pass")
    (root / "secret.py").write_text("class Hidden: pass")
    (root / "unsafe.py").write_text("password = 'dummy'")
    (root / "evals").mkdir()
    (root / "evals/hidden.py").write_text("raise RuntimeError")
    (root / "big.py").write_bytes(b"x" * 262145)
    idx = Index.open(root, tmp_path / "db")
    assert list(idx.files) == ["large.py"]
    assert idx.lookup(Lookup(action="find_symbol", query="visible"))[0]["line"] == 2


def test_inspection_citation() -> None:
    calls = iter(
        [
            '{"action":"find_symbol","query":"Hello"}',
            '{"action":"complete","answer":"premature","path":"a.py","line":1}',
            '{"action":"read_file","path":"a.py","start":1}',
            '{"action":"complete","answer":"ok","path":"a.py","line":1}',
        ]
    )
    assert inspect_tree({"a.py": ["class Hello: pass"]}, lambda _: next(calls)) == (
        True,
        "ok [a.py:1]",
    )


def test_coding_invalidates_overlay(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("def old(): pass")
    calls = iter(
        [
            {"action": "find_symbol", "query": "old"},
            {"action": "apply_patch", "path": "a.py", "old": "old", "new": "new"},
            {"action": "find_symbol", "query": "new"},
            {"action": "blocked", "reason": "done"},
        ]
    )
    result = run(tmp_path, lambda _: json.dumps(next(calls)), shipping_grade())
    assert "new" in str(result.events[2]["result"])
    assert "old" in (tmp_path / "a.py").read_text()


def test_scoring_and_default() -> None:
    idx = Index({"a.py": "# Name\nclass Name: pass\n"})
    ranks = retrieval(idx, definitions(idx.files))["ranks"]
    assert ranks[0]["indexed"] == 1 and ranks[0]["lexical"] == 2
    assert DEFAULT_MODEL == "ollama_chat/qwen3:4b"
    assert "find_symbol" in context("[]", coding_index=True)[0]
