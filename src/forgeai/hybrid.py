"""Bounded retrieval from an already filtered snapshot. No target filesystem reads."""

import hashlib
import json
import math
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from .index import Index, module, resolve
from .resources import local

MODEL = "all-minilm:latest"
SIZE = 384
COLLECTION = "chunks_v1"
LIMIT = 5000


class MiniLM:
    def __init__(self) -> None:
        if os.getenv("FORGEAI_LIVE_ENABLED") != "1":
            raise RuntimeError("Local embeddings require live authorization")
        self.version = next(
            (m["digest"] for m in local("tags")["models"] if m["name"] == MODEL), ""
        )
        if not self.version:
            raise RuntimeError("Install all-minilm locally first")
        self.inputs = self.tokens = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.inputs += len(texts)
        data = local(
            "embed",
            {
                "model": MODEL,
                "input": texts,
                "options": {"num_gpu": 0},
                "keep_alive": "30s",
                "truncate": True,
            },
        )
        self.tokens += int(data.get("prompt_eval_count", 0))
        vectors: list[list[float]] = data["embeddings"]
        if len(vectors) != len(texts) or any(
            len(v) != SIZE or not all(map(math.isfinite, v)) or not any(v) for v in vectors
        ):
            raise ValueError("Invalid local vectors")
        return vectors


@dataclass(frozen=True)
class Chunk:
    path: str
    name: str
    line: int
    start: int
    body: str

    def document(self) -> str:
        return f"{self.path[-80:]} {self.name[-100:]}\n{self.body}"

    def key(self) -> tuple[str, int]:
        return self.path, self.line


def chunks(index: Index) -> Iterator[Chunk]:
    for path, source in sorted(index.files.items()):
        spans = {a: (name, a, b) for name, _, a, b in index.units[path]["symbols"]}
        stack: list[tuple[str, int, int]] = []
        body = ""
        start = 1
        owner = ("", 0)
        for i, line in enumerate(source.split("\n"), 1):
            while stack and i > stack[-1][2]:
                stack.pop()
            if i in spans:
                stack.append(spans[i])
            scope = stack[-1][:2] if stack else ("", 0)
            for offset in range(0, max(1, len(line)), 640):
                part = line[offset : offset + 640] + "\n"
                if scope != owner or len(body) + len(part) > 641:
                    if body.strip():
                        yield Chunk(path, owner[0], owner[1] or start, start, body)
                    start, body, owner = i, "", scope
                body += part
        if body.strip():
            yield Chunk(path, owner[0], owner[1] or start, start, body)


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).casefold())


def fuse(
    *lists: Sequence[Chunk], weights: tuple[float, ...] = (), offset: int = 60
) -> list[Chunk]:
    scores: dict[tuple[str, int], float] = defaultdict(float)
    first: dict[tuple[str, int], Chunk] = {}
    for weight, ranking in zip(weights or (1.0,) * len(lists), lists, strict=True):
        seen = set()
        for c in ranking:
            key = c.key()
            if key in seen:
                continue
            seen.add(key)
            first.setdefault(key, c)
            scores[key] += weight / (offset + len(seen))
            if len(seen) == 40:
                break
    return [first[k] for k in sorted(scores, key=scores.__getitem__, reverse=True)]


def packet(hits: list[Chunk], budget: int = 1200) -> str:
    """Bound the entire added prompt in UTF-8 bytes (Qwen byte fallback upper bound)."""
    if not 1 <= budget <= 2048:
        raise ValueError("Context budget must be 1..2048")
    result = ""
    for c in hits[:5]:
        for length in (120, 60, 0):
            record = (
                json.dumps(
                    dict(
                        path=c.path,
                        line=c.line,
                        name=c.name,
                        start=c.start,
                        preview=c.body[:length],
                    ),
                    ensure_ascii=False,
                )
                + "\n"
            )
            if len((result + record).encode()) <= budget:
                result += record
                break
    return result


def variants(term: str) -> set[str]:
    """Conservative English inflections. Only retain variants found in the corpus."""
    result = {term + "s"}
    if len(term) > 3:
        for suffix, replacements in (
            ("ies", ("y",)),
            ("s", ("",)),
            ("ed", ("", "e")),
            ("ing", ("", "e")),
            ("tion", ("te",)),
            ("e", ("ing", "ed")),
        ):
            if term.endswith(suffix) and len(term) - len(suffix) >= 3:
                result.update(term.removesuffix(suffix) + r for r in replacements)
    return result


class Retrieval:
    def __init__(self, index: Index):
        self.index = index
        self.modules = {module(p): p for p in index.units}
        self.items: list[Chunk] = []
        for c in chunks(index):
            if len(self.items) >= LIMIT:
                raise ValueError("Select a smaller subtree for retrieval")
            self.items.append(c)
        self.freq = [Counter(words(c.body)) for c in self.items]
        self.df = Counter(w for f in self.freq for w in f)
        self.avg = sum(f.total() for f in self.freq) / max(1, len(self.items)) or 1

    def sparse(self, query: str, *, expand: bool = False) -> tuple[list[Chunk], list[Chunk]]:
        terms = set(words(query)) - set(
            "a an the of to and for is in on how where does by".split()
        )
        weights = {t: 1.0 for t in terms}
        if expand:
            for t in sorted(terms)[:32]:
                for alt in variants(t):
                    if alt in self.df:
                        weights.setdefault(alt, 0.45)
        lexical = {}
        symbols = {}
        for c, f in zip(self.items, self.freq, strict=True):
            norm = 1.2 * (0.25 + 0.75 * f.total() / self.avg)
            if score := sum(
                weights[t]
                * math.log((len(self.items) + 1) / (self.df[t] + 0.5))
                * f[t]
                / (f[t] + norm)
                for t in sorted(weights.keys() & f.keys())
            ):
                lexical[c] = score
            names = set(words(c.name.split(".")[-1]))
            if common := names & weights.keys():
                symbols[c] = sum(weights[t] for t in sorted(common)) / math.sqrt(
                    len(names)
                ) + 2 * (query == c.name)
        return sorted(lexical, key=lexical.__getitem__, reverse=True), sorted(
            symbols, key=symbols.__getitem__, reverse=True
        )

    def ranked(
        self,
        query: str,
        semantic: list[Chunk],
        *,
        expand: bool = True,
        dependencies: bool = True,
    ) -> list[Chunk]:
        lexical, symbols = self.sparse(query, expand=expand)
        # Steeper decay preserves strong first hits even without a symbol match.
        ranks = [semantic, lexical, symbols]
        weights: tuple[float, ...] = (1.5, 1.0, 0.7)
        if dependencies:
            # Follow explicit imports from high-ranking chunks only when referenced
            # in the chunk. No traversal or filesystem lookup from extracted text.
            support: Counter[tuple[str, str]] = Counter()
            for anchor in fuse(semantic, lexical, offset=5)[:5]:
                identifiers = set(re.findall(r"\b\w+\b", anchor.body))
                unit = self.index.units[anchor.path]
                for base, name, alias, _ in unit["imports"]:
                    if name and (alias or name) in identifiers:
                        path = resolve(anchor.path, base, name, self.modules)
                        if path and path in self.index.edges[anchor.path]:
                            support[path, name] += 1
            if support:
                linked = [c for c in self.items if (c.path, c.name) in support]
                linked.sort(key=lambda c: -support[c.path, c.name])
                ranks.append(linked[:20])
                weights = (*weights, 0.25)
        return fuse(*ranks, weights=weights, offset=5)


@contextmanager
def store(root: Path, base: Path = Path(".forgeai/vectors")) -> Iterator[QdrantClient]:
    folder = base / hashlib.sha256(str(root.resolve()).encode()).hexdigest()

    def check(p: Path) -> None:
        if p.is_symlink() or p.is_junction() or (p.is_file() and p.stat().st_nlink != 1):
            raise ValueError("Linked vector cache")

    for p in (folder, *folder.parents):
        check(p)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for directory, dirs, files in folder.walk():
        for entry in dirs + files:
            check(directory / entry)
    db = QdrantClient(path=str(folder))
    try:
        yield db
    finally:
        db.close()


class Dense:
    def __init__(
        self, search: Retrieval, db: QdrantClient, model: MiniLM, *, cached_only: bool = False
    ):
        self.db, self.model = db, model
        self.points = {
            str(uuid5(NAMESPACE_URL, model.version + "\n" + c.path + "\n" + c.document())): c
            for c in search.items
        }
        if not db.collection_exists(COLLECTION):
            db.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(size=SIZE, distance=models.Distance.COSINE),
            )
        known: set[str] = set()
        offset = None
        while True:
            rows, offset = db.scroll(COLLECTION, limit=256, offset=offset, with_payload=False)
            known.update(str(r.id) for r in rows)
            if offset is None:
                break
        stale = sorted(known - self.points.keys())
        if cached_only and known != self.points.keys():
            raise ValueError("Warm index required")
        if stale:
            db.delete(COLLECTION, models.PointIdsList(points=[*stale]))
        missing = sorted(self.points.keys() - known)
        self.updated, self.removed = len(missing), len(stale)
        for batch in batched(missing, 16):
            vectors = model.embed([self.points[k].document() for k in batch])
            db.upsert(
                COLLECTION,
                points=[
                    models.PointStruct(id=k, vector=v)
                    for k, v in zip(batch, vectors, strict=True)
                ],
            )

    def rank(self, query: str) -> list[Chunk]:
        if not self.points:
            return []
        vector = self.model.embed([query])[0]
        rows = self.db.query_points(COLLECTION, query=vector, limit=80, with_payload=False)
        return [self.points[str(r.id)] for r in rows.points if str(r.id) in self.points]


def retrieve(root: Path, index: Index, query: str, budget: int) -> str:
    if not query.strip() or len(query) > 1200 or not 1 <= budget <= 2048:
        raise ValueError("Invalid retrieval limits")
    search = Retrieval(index)
    with store(root) as db:
        dense = Dense(search, db, MiniLM())
        return packet(search.ranked(query, dense.rank(query)), budget)
