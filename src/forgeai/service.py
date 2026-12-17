"""Single-process API scheduler. The agent engines own all tool and verification policy."""

import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import coding
from .demo import shipping_grade, shipping_script
from .index import Index
from .inspection import DECISION, inspect_tree, sensitive, sources
from .journal import Journal, digest
from .live import DEFAULT_MODEL, Live, Usage
from .providers import scripted
from .team import Team

Model = Literal["ollama_chat/qwen3:4b", "ollama_chat/qwen2.5:3b"]
ALIAS = r"^[a-z][a-z0-9_-]{0,47}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Grader(Strict):
    module: str = Field(pattern=r"^[a-zA-Z_]\w*$")
    function: str = Field(pattern=r"^[a-zA-Z_]\w*$")
    cases: list[list[int | list[int]]] = Field(min_length=1, max_length=100)
    expected: list[int]


def grading(origin: dict[str, Any]) -> coding.Evaluation:
    key = f"{origin['repo']}#{origin['number']}"
    config = json.loads(os.getenv("FORGEAI_GITHUB_GRADERS", "{}"))
    if key not in config:
        raise Conflict
    g = Grader.model_validate(config[key])
    if len(g.cases) != len(g.expected):
        raise Conflict
    return coding.Evaluation((g.module, g.function, g.cases), g.expected)


class Settings(Strict):
    model: Model


class Task(Strict):
    strategy: Literal["single", "team"] = "single"
    repository: str = Field(pattern=ALIAS)
    kind: Literal["find", "inspect", "demo", "fix-shipping", "repair"]
    prompt: str = Field(default="", max_length=1200)
    model: Model | None = None

    @model_validator(mode="after")
    def check(self) -> "Task":
        if self.strategy == "team" and self.kind not in ("fix-shipping", "repair"):
            raise ValueError("Coding only")
        if self.kind in ("demo", "fix-shipping") and self.repository != "shipping":
            raise ValueError("No registered evaluator")
        if (self.kind == "demo") != (not self.prompt):
            raise ValueError("Invalid prompt")
        if self.kind == "find" and len(self.prompt) > 120:
            raise ValueError("Search too long")
        if self.kind in ("demo", "find") and self.model:
            raise ValueError("Offline tasks do not take a model")
        if sensitive(self.prompt) or not self.prompt.isprintable():
            raise ValueError("Unsafe text")
        return self


class Review(Strict):
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["approve", "reject"]


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


class Busy(Exception):
    pass


class Job(Journal):
    """Serialize cancellation with checkpoint commits. Late results cannot win."""

    def __init__(self, path: Path, lock: threading.RLock, resume: str | None = None):
        super().__init__(path, resume)
        self.lock = lock
        self.stop = threading.Event()
        self.started = False

    def guard(self) -> None:
        if self.stop.is_set():
            raise CancelledError

    def save(self, event: str, status: str = "running", **metadata: object) -> None:
        with self.lock:
            self.guard()
            super().save(event, status, **metadata)


class Service:
    def __init__(self, roots: dict[str, Path], db: Path):
        self.roots = {k: p.absolute() for k, p in roots.items()}
        if not self.roots or any(not re.fullmatch(ALIAS, k) for k in self.roots):
            raise ValueError("Invalid repository aliases")
        for root in self.roots.values():
            self.validate(root)
        self.db = db
        self.journal = Journal(db)
        self.lock = threading.RLock()
        self.active: dict[str, Job] = {}
        self.waiting: dict[str, tuple[Job, Task, Review | None]] = {}
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="forgeai")
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS api_default(id INTEGER PRIMARY KEY,model TEXT)"
            )
            if not conn.execute("SELECT 1 FROM api_default WHERE id=1").fetchone():
                initial = Settings.model_validate(
                    {"model": os.getenv("FORGEAI_MODEL") or DEFAULT_MODEL}
                )
                conn.execute("INSERT INTO api_default VALUES(1,?)", (initial.model,))
        self.settings()

    @staticmethod
    def validate(path: Path) -> None:
        if (
            not path.is_dir()
            or path == path.parent
            or ".." in path.parts
            or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents))
        ):
            raise ValueError("Unsafe repository")

    def settings(self, update: Settings | None = None) -> Settings:
        with closing(sqlite3.connect(self.db)) as conn, conn:
            if update:
                conn.execute("UPDATE api_default SET model=? WHERE id=1", (update.model,))
            return Settings(
                model=conn.execute("SELECT model FROM api_default WHERE id=1").fetchone()[0]
            )

    def close(self) -> None:
        with self.lock:
            self.waiting.clear()
            for job in self.active.values():
                job.stop.set()
        self.pool.shutdown(wait=True, cancel_futures=True)

    def _view(self, row: dict[str, Any]) -> dict[str, Any]:
        job = self.active.get(row["id"])
        if row["status"] == "awaiting-approval" and job:
            row["status"] = "running" if job.started else "queued"
        elif row["status"] == "running":
            if not job:
                row["status"] = "interrupted"
            elif not job.started:
                row["status"] = "queued"
        return row

    def status(self, rid: str) -> dict[str, Any]:
        with self.lock:
            row = self.journal.record(rid)
            if not row:
                raise Missing
            return self._view(row)

    def recent(self) -> list[dict[str, Any]]:
        with self.lock:
            return [self._view(row) for row in self.journal.history()]

    def history(self, rid: str, after: int = 0) -> list[dict[str, Any]]:
        self.status(rid)
        safe = {
            "action",
            "agent",
            "handoffs",
            "attempts",
            "revision",
            "exit_code",
            "outcome",
            "patch_hash",
            "usage",
            "model",
            "repository",
            "kind",
            "path",
            "line",
        }
        return [
            dict(
                seq=r["seq"],
                at=r["at"],
                event=r["event"],
                metadata={k: v for k, v in r["metadata"].items() if k in safe},
            )
            for r in self.journal.history(rid, after=after)
        ]

    def diffs(self, rid: str) -> list[dict[str, Any]]:
        hashes = {
            e["metadata"]["revision"]: e["metadata"]["patch_hash"]
            for e in self.history(rid)
            if e["event"] == "tool_finished" and "patch_hash" in e["metadata"]
        }
        rows = self.journal.diffs(rid)
        for row in rows:
            if (
                sensitive(row["patch"])
                or digest(row["patch"]) != row["hash"]
                or hashes.get(row["revision"]) != row["hash"]
            ):
                raise Conflict
        return rows

    def _enqueue(self, job: Job, decision: Review | None = None) -> dict[str, Any]:
        if len(self.active) >= 8:
            raise Busy
        task = Task.model_validate(job.state["api_task"])
        if (
            task.model
            and os.getenv("FORGEAI_LIVE_ENABLED") != "1"
            and not (decision and decision.decision == "reject")
        ):
            raise Conflict
        if (
            task.repository not in self.roots
            or digest(str(self.roots[task.repository])) != job.state["api_root"]
        ):
            raise Conflict
        if not decision:
            job.save("queued", kind=task.kind, repository=task.repository, model=task.model)
        self.active[job.id] = job
        if len(self.active) == 1:
            self.pool.submit(self._execute, job, task, decision)
        else:
            self.waiting[job.id] = (job, task, decision)
        return self.status(job.id)

    def submit(self, task: Task, origin: dict[str, Any] | None = None) -> dict[str, Any]:
        with self.lock:
            if task.repository not in self.roots:
                raise Missing
            if task.kind == "repair":
                if not origin:
                    raise Conflict
                grading(origin)
            if task.kind in ("inspect", "fix-shipping", "repair") and not task.model:
                task = task.model_copy(update={"model": self.settings().model})
            job = Job(self.db, self.lock)
            job.state.update(
                github=origin,
                api_task=task.model_dump(),
                api_root=digest(str(self.roots[task.repository])),
            )
            return self._enqueue(job)

    def cancel(self, rid: str) -> dict[str, Any]:
        with self.lock:
            if self.status(rid)["status"] not in {
                "queued",
                "running",
                "interrupted",
                "awaiting-approval",
            }:
                raise Conflict
            stored = Journal(self.db, rid)
            stored.save("cancelled", "cancelled")
            if job := self.active.get(rid):
                job.stop.set()
                if self.waiting.pop(rid, None):
                    self.active.pop(rid, None)
            return self.status(rid)

    def _pending(self, rid: str) -> Job:
        if self.status(rid)["status"] != "awaiting-approval" or rid in self.active:
            raise Conflict
        job = Job(self.db, self.lock, rid)
        if time.time() > job.state["expires"]:
            raise Conflict
        return job

    def proposal(self, rid: str) -> dict[str, Any]:
        with self.lock:
            state = self._pending(rid).state
            if sensitive(state["pending"]):
                raise Conflict
            return dict(
                fingerprint=state["approval"],
                expires=state["expires"],
                edit=json.loads(state["pending"]),
            )

    def resume(self, rid: str, review: Review | None = None) -> dict[str, Any]:
        with self.lock:
            if review:
                job = self._pending(rid)
                if self.proposal(rid)["fingerprint"] != review.fingerprint:
                    raise Conflict
            else:
                if self.status(rid)["status"] != "interrupted":
                    raise Conflict
                job = Job(self.db, self.lock, rid)
            return self._enqueue(job, review)

    def _execute(self, job: Job, task: Task, review: Review | None) -> None:
        try:
            with self.lock:
                job.guard()
                job.started = True
            root = self.roots[task.repository]
            self.validate(root)
            if task.kind in ("inspect", "find"):
                self._inspect(job, task, root)
            else:
                provider = (
                    Team(task.model, task.prompt)
                    if task.model and task.strategy == "team"
                    else Live(task.model, task.prompt, disable_thinking=True, coding_index=True)
                    if task.model
                    else shipping_script
                )
                result = coding.run(
                    root,
                    provider,
                    grading(job.state["github"]) if task.kind == "repair" else shipping_grade(),
                    journal=job,
                    review=True,
                    approve=review.fingerprint
                    if review and review.decision == "approve"
                    else "",
                    reject=review.fingerprint if review and review.decision == "reject" else "",
                )
                if not result.run_id:
                    job.save("snapshot_failed", "blocked")
        except CancelledError:
            pass
        except Exception:
            with self.lock:
                if not job.stop.is_set():
                    stored = Journal(self.db, job.id)
                    stored.save("execution_failed", "blocked")
        finally:
            with self.lock:
                self.active.pop(job.id, None)
                if self.waiting:
                    next_job = self.waiting.pop(next(iter(self.waiting)))
                    self.pool.submit(self._execute, *next_job)

    def _inspect(self, job: Job, task: Task, root: Path) -> None:
        files = sources(root, indexing=True)
        state = job.state
        identity = digest(files)
        if state.setdefault("snapshot", identity) != identity:
            raise Conflict
        idx = Index(files)
        deadline = state.setdefault("until", time.time() + 120)
        provider = (
            Live(task.model, task.prompt, mode="indexed", tokens=25000, disable_thinking=True)
            if task.model
            else None
        )
        decide = provider or scripted(task.prompt)
        if provider:
            provider.usage = Usage(**state.get("usage", {}))
            if state.get("inflight"):
                provider.usage.requests += 1
                provider.usage.reserved_tokens += 4352
        decisions = state.setdefault("decisions", [])
        replay = iter(decisions.copy())
        job.save("inspection_started")

        def next_action(history: str) -> str:
            job.guard()
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError
            previous = next(replay, None)
            if previous is not None:
                return str(previous)
            state["inflight"] = True
            if provider:
                state["usage"] = asdict(provider.usage)
            job.save("decision_requested")
            raw = coding.bounded_decision(decide, history, time.monotonic() + left)
            job.guard()
            state["inflight"] = False
            decisions.append(raw if len(raw) <= 4096 else "{}")
            if provider:
                state["usage"] = asdict(provider.usage)
            try:
                action: str = DECISION.validate_json(decisions[-1]).action
            except ValueError:
                action = "invalid"
            job.save("decision_received", action=action, usage=state.get("usage", {}))
            return raw

        try:
            ok, message = inspect_tree(
                {p: s.splitlines() for p, s in files.items()},
                next_action,
                index=idx,
                compact=True,
            )
        except (coding.BudgetExceeded, TimeoutError):
            job.save("finished", "budget-exceeded")
            return
        match = re.search(r"\[([\w./-]+):(\d+)\]$", message) if ok else None
        if match and match[1] in files:
            job.save("finished", "completed", path=match[1], line=int(match[2]))
        else:
            job.save("finished", "blocked")
