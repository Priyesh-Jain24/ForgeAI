"""Bounded read-only inspection of a static Python tree."""

import json
import os
import re
import stat
from collections.abc import Callable
from itertools import islice
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from .index import Index, Lookup


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ListFiles(Action):
    action: Literal["list_directory"]


class Search(Action):
    action: Literal["search_text"]
    query: str = Field(min_length=1, max_length=120)


class Read(Action):
    action: Literal["read_file"]
    start: int = Field(default=1, ge=1, le=16385)
    path: str = Field(min_length=1, max_length=300)


class Complete(Action):
    action: Literal["complete"]
    answer: str = Field(min_length=1, max_length=800)
    path: str
    line: int = Field(ge=1)


class Blocked(Action):
    action: Literal["blocked"]
    reason: str = Field(min_length=1, max_length=300)


DECISION = TypeAdapter(
    Annotated[
        ListFiles | Search | Read | Complete | Blocked | Lookup, Field(discriminator="action")
    ]
)
PRIVATE = re.compile(r"secret|credential|password|token|^config|^settings|private.key", re.I)
SECRET = re.compile(
    r"(?i)api[_-]?key|password\s*=|-{5}BEGIN .*PRIVATE KEY|sk-[\w-]{16,}|"
    r"gsk_[\w-]{12,}|gh[pousr]_\w{12,}|github_pat_\w+|AKIA[A-Z0-9]{16}|"
    r"bearer\s+[\w.-]{16,}"
)


SENSITIVE = re.compile(
    r"(?i)bearer\s+|gsk_[\w-]+|gh[pousr]_\w+|github_pat_|AKIA[A-Z0-9]{16}|"
    r"(?:password|token|secret|authorization|credential)\s*[:=]|://[^/\s]+:[^/\s]+@"
)


def sensitive(text: str) -> bool:
    return bool(
        SECRET.search(text)
        or SENSITIVE.search(text)
        or any(
            os.getenv(k) and os.environ[k] in text
            for k in (
                "FORGEAI_API_TOKEN",
                "FORGEAI_REVIEW_TOKEN",
                "FORGEAI_GITHUB_TOKEN",
                "GROQ_API_KEY",
                "OPENAI_API_KEY",
                "ANTHROPIC_API_KEY",
            )
        )
    )


def sources(root: Path, *, indexing: bool = False) -> dict[str, str]:
    """Only host-selected entries can enter the model's in-memory view."""
    files: dict[str, str] = {}
    if any(p.is_symlink() or p.is_junction() for p in (root, *root.parents)):
        raise ValueError("Linked root")
    pending = [root]
    remaining = 30000 if indexing else 3000
    max_size = 262144 if indexing else 16384
    total = 0
    while pending:
        folder = pending.pop()
        if folder.is_symlink() or folder.is_junction():
            continue
        with os.scandir(folder) as entries:
            for entry in entries:
                remaining -= 1
                if remaining < 0 or len(files) >= (5000 if indexing else 100):
                    raise ValueError("Tree too large. Select a smaller directory.")
                name = entry.name
                if not re.fullmatch(r"[\w-][\w.-]*", name) or PRIVATE.search(name):
                    continue
                path = Path(entry.path)
                info = path.lstat()
                if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if name.lower() not in {
                        "__pycache__",
                        "node_modules",
                        "venv",
                        "evals",
                        "graders",
                        "evaluation",
                    }:
                        pending.append(path)
                elif (
                    stat.S_ISREG(info.st_mode)
                    and info.st_nlink == 1
                    and path.suffix == ".py"
                    and info.st_size <= max_size
                ):
                    with path.open("rb") as stream:
                        opened = os.fstat(stream.fileno())
                        if opened.st_nlink != 1 or not os.path.samestat(info, opened):
                            raise ValueError("Source changed during snapshot")
                        data = stream.read(max_size + 1)
                    total += len(data)
                    if total > 32 * 1024 * 1024:
                        raise ValueError("Snapshot exceeds 32 MiB")
                    if len(data) > max_size or b"\0" in data:
                        continue
                    try:
                        content = data.decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    if not sensitive(content):
                        files[path.relative_to(root).as_posix()] = content
    return files


def snapshot(root: Path) -> dict[str, list[str]]:
    return {name: text.splitlines() for name, text in sources(root).items()}


def inspect_tree(
    files: dict[str, list[str]],
    decide: Callable[[str], str],
    steps: int = 10,
    *,
    index: Index | None = None,
    compact: bool = False,
) -> tuple[bool, str]:
    history: list[dict[str, object]] = []
    seen: set[tuple[str, int]] = set()
    used: set[str] = set()
    explored = stalls = 0
    for _ in range(min(steps, 10)):
        if stalls >= (3 if compact else 4):
            return False, "Stalled after recovery attempts."
        raw = decide(json.dumps(history))
        try:
            if len(raw) > 4096:
                raise ValueError
            decision = DECISION.validate_json(raw)
        except (ValidationError, ValueError):
            history.append({"error": "Invalid decision. Follow the schema."})
            stalls += 1
            continue
        if not isinstance(decision, (Complete, Blocked)):
            key = decision.model_dump_json()
            if isinstance(decision, Search) or (
                isinstance(decision, Lookup) and decision.action == "find_symbol"
            ):
                key = decision.action + ":" + decision.query.casefold()
            if key in used or explored >= 8:
                history.append(
                    {
                        "error": (
                            "Duplicate or exploration limit. Use existing evidence "
                            "or change strategy."
                        )
                    }
                )
                stalls += 1
                continue
            used.add(key)
            explored += 1
        previous = len(seen)
        result: object
        if isinstance(decision, Lookup):
            if compact and index is None:
                return False, "Indexed tools unavailable"
            if index is None:
                index = Index({p: "\n".join(lines) for p, lines in files.items()})
            result = index.lookup(decision)[:8] if compact else index.lookup(decision)
        elif isinstance(decision, ListFiles):
            result = sorted(files)[:100]
        elif isinstance(decision, Search):
            query = decision.query.casefold()
            result = list(
                islice(
                    (
                        [path, i]
                        for path, lines in sorted(files.items())
                        for i, line in enumerate(lines, 1)
                        if query in line.casefold()
                    ),
                    8 if compact else 20,
                )
            )
        elif isinstance(decision, Read):
            lines = files.get(decision.path)
            if lines is None:
                result = "Unavailable path"
            else:
                chunk = lines[decision.start - 1 : decision.start + (7 if compact else 99)]
                result = {i: line[:200] for i, line in enumerate(chunk, decision.start)}
                seen.update((decision.path, i) for i in result if lines[i - 1].strip())
        elif isinstance(decision, Blocked):
            return False, decision.reason
        elif (decision.path, decision.line) in seen:
            return True, f"{decision.answer} [{decision.path}:{decision.line}]"
        else:
            result = "Cite a nonempty line returned by read_file."
        if (
            not result
            or isinstance(result, str)
            or (isinstance(decision, Read) and len(seen) == previous)
        ):
            stalls += 1
        else:
            stalls = 0
        history.append({"decision": decision.model_dump(), "result": result})
    return False, "Decision budget exhausted."
