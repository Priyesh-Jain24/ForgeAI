"""Disposable Python source overlay. No agent-selected path touches the host."""

import difflib
import re
from pathlib import Path, PureWindowsPath
from typing import Literal

from pydantic import Field

from .inspection import PRIVATE, SECRET, Action, sources


class Create(Action):
    action: Literal["create_file"]
    path: str
    content: str = Field(min_length=1, max_length=16384)


class Patch(Action):
    action: Literal["apply_patch"]
    path: str
    old: str = Field(min_length=1, max_length=16384)
    new: str = Field(max_length=16384)


def allowed(path: str) -> bool:
    return bool(
        len(path) <= 240
        and re.fullmatch(r"(?:[A-Za-z_]\w*/)*[A-Za-z_]\w*\.py", path, re.ASCII)
        and all(
            not PRIVATE.search(part)
            and not PureWindowsPath(part).is_reserved()
            and part.lower() not in {"evals", "evaluation", "graders", "venv", "__pycache__"}
            for part in path.split("/")
        )
    )


def protected(path: str) -> bool:
    name = path.lower().split("/")[-1]
    return (
        "tests" in path.lower().split("/")
        or name.startswith("test")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


class Workspace:
    def __init__(self, root: Path):
        self.root = root
        self.base = sources(root)
        if not self.base or not all(map(allowed, self.base)):
            raise ValueError("Unsupported tree")
        self.files = self.base.copy()
        self.reserved = {p.name.casefold() for p in root.iterdir()}

    def intact(self) -> bool:
        return self.base == sources(self.root) and self.reserved == {
            p.name.casefold() for p in self.root.iterdir()
        }

    def edit(self, change: Create | Patch) -> None:
        path = change.path
        if not allowed(path) or protected(path):
            raise ValueError("Protected path")
        if isinstance(change, Create):
            if (
                "/" in path
                or path.casefold() in self.reserved
                or path.casefold() in {p.casefold() for p in self.files}
                or len(self.files) >= 100
            ):
                raise ValueError("Only new top-level modules allowed")
            text = change.content
        else:
            current = self.files.get(path, "")
            if current.count(change.old) != 1 or change.old == change.new:
                raise ValueError("Expected one distinct matching span")
            text = current.replace(change.old, change.new, 1)
        if (
            not text.strip()
            or "\0" in text
            or len(text.encode()) > 16384
            or SECRET.search(text)
        ):
            raise ValueError("Invalid content")
        self.files[path] = text

    def status(self) -> dict[str, str]:
        return {
            p: "M" if p in self.base else "A"
            for p in sorted(self.files)
            if self.files[p] != self.base.get(p)
        }

    def diff(self) -> str:
        output = []
        for p, kind in self.status().items():
            output.append(f"diff --git a/{p} b/{p}\n")
            if kind == "A":
                output.append("new file mode 100644\n")
            for line in difflib.unified_diff(
                self.base.get(p, "").splitlines(True),
                self.files[p].splitlines(True),
                f"a/{p}" if kind == "M" else "/dev/null",
                f"b/{p}",
            ):
                output.append(
                    line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                )
        return "".join(output)
