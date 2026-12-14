import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from forgeai import hybrid, main
from forgeai.hybrid import Chunk, Dense, MiniLM, Retrieval, chunks, fuse, packet, store
from forgeai.index import Index


def test_trace_redacts_model_content() -> None:
    from forgeai.hybrid_eval import Trace

    provider = Mock(packet='{"path":"a.py","line":2}\n')
    provider.side_effect = [
        '{"action":"read_file","path":"a.py","start":2}',
        "invalid private output",
        '{"action":"complete","path":"a.py","line":2,"answer":"private"}',
    ]
    trace = Trace(provider)
    for _ in range(3):
        trace("[]")
    assert trace.actions == ["read_file", "invalid", "complete"]
    assert trace.positions == [1, 1]
    assert "private" not in json.dumps([trace.actions, trace.positions])


def test_expansion_and_import_support() -> None:
    idx = Index(
        {
            "entry.py": "from lib import compress as pack\ndef archives(): return pack()",
            "lib.py": "def compress(): pass\ndef unrelated(): pass",
        }
    )
    engine = Retrieval(idx)
    assert not engine.sparse("archive")[0]
    assert engine.sparse("archive", expand=True)[0][0].name == "archives"
    anchor = next(c for c in engine.items if c.name == "archives")
    assert engine.ranked("absent", [anchor], dependencies=False) == [anchor]
    assert [c.name for c in engine.ranked("absent", [anchor])] == ["archives", "compress"]


def test_weighted_fusion_preserves_dense_leader() -> None:
    a, b, c = [Chunk("x.py", "x", i, i, "pass") for i in range(1, 4)]
    assert fuse([a, b, c], [c], [c], weights=(1.5, 1.0, 0.7), offset=5)[0] == c
    assert fuse([a], [b], [c], weights=(1.5, 1.0, 0.7), offset=5)[0] == a


def test_flat_schema_binds_citations() -> None:
    from forgeai.live import decode_location, location_context

    data = packet(
        [Chunk("a.py", "a", 1, 1, "def a(): pass"), Chunk("b.py", "b", 4, 4, "def b(): pass")]
    )
    _, schema, options = location_context("[]", data)
    assert schema["type"] == "object" and "oneOf" not in schema
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"]) == {"choice", "text"}
    for raw in [
        '{"choice":"complete","text":"b"}',
        '{"choice":"read_3","text":""}',
        '{"choice":"read_2","text":"","path":"a.py"}',
        " " * 4097,
    ]:
        assert decode_location(raw, options) == "{}"
    read = json.loads(decode_location('{"choice":"read_2","text":""}', options))
    assert read == dict(action="read_file", path="b.py", start=4)
    for result in ({}, {"3": "elsewhere"}, {"4": "def b(): pass"}):
        _, _, after = location_context(json.dumps([dict(decision=read, result=result)]), data)
        assert ("complete" in after) == ("4" in result)
    assert json.loads(decode_location('{"choice":"complete","text":"b"}', after)) == dict(
        action="complete", path="b.py", line=4, answer="b"
    )


class Fake(MiniLM):
    def __init__(self) -> None:
        self.version = "a"
        self.inputs = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.inputs += len(texts)
        return [
            [1.0, 0.0] + [0.0] * 382
            if "cat" in s or "feline" in s
            else [0.0, 1.0] + [0.0] * 382
            for s in texts
        ]


def test_ownership_and_bounds() -> None:
    source = (
        "class Example:\n    def outer(self):\n        def nested(): pass\n        return 2\n"
    )
    items = list(chunks(Index({"x.py": source + "x" * 1500})))
    assert [(c.name, c.line, c.start) for c in items[:4]] == [
        ("Example", 1, 1),
        ("Example.outer", 2, 2),
        ("Example.outer.nested", 3, 3),
        ("Example.outer", 2, 4),
    ]
    assert all(len(c.body) <= 641 for c in items)
    assert "".join(c.body.strip() for c in items[4:]) == "x" * 1500


def test_fusion_and_budget() -> None:
    a, b, c = [Chunk("x.py", "π", i, i, "😀" * 100) for i in range(1, 4)]
    assert fuse([a, a, b], [c, b])[0] == b
    assert fuse([a, a, b], [b, a]) == [a, b]
    for limit in [1, 120, 512, 1200]:
        data = packet([a, b, c], limit)
        assert len(data.encode()) <= limit
        for line in data.splitlines():
            assert json.loads(line)["path"] == "x.py"
    with pytest.raises(ValueError):
        packet([a], 2049)


def test_disk_incremental_and_semantic(tmp_path: Path) -> None:
    model = Fake()
    source = "def dog(): pass\ndef cat(): pass"

    def search(text: str) -> Retrieval:
        return Retrieval(Index({"a.py": text}))

    with store(tmp_path, tmp_path / "cache") as db:
        engine = search(source)
        dense = Dense(engine, db, model)
        assert dense.updated == 2
        assert engine.sparse("feline") == ([], [])
        assert dense.rank("feline")[0].name == "cat"
        assert fuse(*engine.sparse("dog"))[0].name == "dog"
    with store(tmp_path, tmp_path / "cache") as db:
        shifted = Dense(search("\n" + source), db, model)
        assert shifted.updated == 0
        assert shifted.rank("feline")[0].line == 3
        changed = Dense(search(source.replace("dog", "fox")), db, model)
        assert (changed.updated, changed.removed) == (1, 1)
        model.version = "b"
        assert Dense(search(source), db, model).updated == 2
        empty = Dense(search(""), db, model)
        assert empty.removed == 2 and not empty.rank("cat")


def test_guardrails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("FORGEAI_LIVE_ENABLED", raising=False)
    with pytest.raises(RuntimeError):
        MiniLM()
    monkeypatch.setattr(hybrid, "LIMIT", 1)
    with pytest.raises(ValueError):
        Retrieval(Index({"a.py": "def a(): pass\ndef b(): pass"}))
    cache = tmp_path / "cache"
    cache.mkdir()
    marker = tmp_path / "file"
    marker.write_text("untouched")
    with store(tmp_path, cache):
        pass
    (next(cache.iterdir()) / "link").hardlink_to(marker)
    with pytest.raises(ValueError), store(tmp_path, cache):
        pytest.fail()
    assert marker.read_text() == "untouched"


def test_model_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    def local(path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if path == "tags":
            return {"models": [{"name": hybrid.MODEL, "digest": "sha"}]}
        assert path == "embed" and body and body["options"] == {"num_gpu": 0}
        return {"embeddings": [[float("nan")] * 384]}

    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    monkeypatch.setattr(hybrid, "local", local)
    with pytest.raises(ValueError):
        MiniLM().embed(["test"])


@pytest.mark.parametrize(
    "args",
    [
        ["--find", "x"],
        ["--task", "x"],
        ["--task", "x", "--model", "openai/example", "--allow-disclosure"],
    ],
)
def test_cli_refuses_unauthorized(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["forgeai", "inspect", ".", "--hybrid", *args])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_guided_read_and_citation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from forgeai.live import Live, decode_location, location_context

    source = tmp_path / "src"
    source.mkdir()
    (source / "cats.py").write_text("def cat(): pass")
    (source / "secrets.py").write_text("def feline(): pass")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FORGEAI_LIVE_ENABLED", "1")
    monkeypatch.setattr(hybrid, "MiniLM", Fake)

    def choose(provider: Live, history: str) -> str:
        assert provider.mode == "locate"
        assert "cats.py" in provider.packet and "secrets.py" not in provider.packet
        _, schema, actions = location_context(history, provider.packet)
        choice = schema["properties"]["choice"]["enum"][0]
        assert choice == ("complete" if json.loads(history) else "read_1")
        return decode_location(json.dumps(dict(choice=choice, text="cat")), actions)

    monkeypatch.setattr(Live, "__call__", choose)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "forgeai",
            "inspect",
            "src",
            "--task",
            "feline",
            "--hybrid",
            "--locate",
            "--allow-disclosure",
        ],
    )
    main()
    assert "cat [cats.py:1]" in capsys.readouterr().out
