"""Structured coding loop with fresh verification on completion."""

import json
import subprocess
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, wait
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Thread
from typing import Any, Literal

from pydantic import TypeAdapter

from .index import Index, Lookup
from .inspection import Action, Blocked, ListFiles, Read, Search
from .journal import Journal, digest
from .sandbox import Oracle, execute
from .workspace import Create, Patch, Workspace, protected


class Request(Action):
    action: Literal["git_status", "git_diff", "run_tests", "complete"]


class BudgetExceeded(RuntimeError):
    """A provider refused a request outside the run budget."""


TOOL = TypeAdapter(Request | Create | Patch | ListFiles | Read | Search | Blocked | Lookup)


def bounded_decision(decide: Callable[[str], str], history: str, deadline: float) -> str:
    """Isolate slow inference from dispatch. A late answer cannot trigger a tool."""
    future: Future[str] = Future()

    def invoke() -> None:
        try:
            future.set_result(decide(history))
        except BaseException as exc:
            future.set_exception(exc)

    if time.monotonic() >= deadline:
        raise TimeoutError
    Thread(target=invoke, daemon=True).start()
    if not wait([future], timeout=max(0, deadline - time.monotonic())).done:
        raise TimeoutError
    return future.result()


@dataclass
class Report:
    outcome: str
    reason: str
    events: list[dict[str, object]]
    patch: str
    original_intact: bool
    run_id: str = ""
    approval: str = ""
    proposal: str = ""


@dataclass(frozen=True)
class Evaluation:
    inputs: Oracle
    expected: list[int]


def run(
    root: Path,
    decide: Callable[[str], str],
    grading: Evaluation,
    *,
    steps: int = 24,
    retries: int = 3,
    seconds: float = 90,
    container_seconds: float = 15,
    journal: Journal | None = None,
    review: bool = False,
    approve: str = "",
    reject: str = "",
    mode: str = "correcting",
    cancelled: Callable[[], bool] | None = None,
) -> Report:
    if (
        mode not in {"single", "tools", "correcting"}
        or not 0 <= steps <= 24
        or not 0 <= retries <= 3
        or not 0 <= seconds <= 240
        or not 0 < container_seconds <= 45
    ):
        raise ValueError("Invalid run limits")
    started = time.time()
    state: dict[str, Any] = journal.state if journal else {}
    run_id = journal.id if journal else ""
    history: list[dict[str, object]] = state.setdefault("history", [])
    try:
        ws = Workspace(root)
    except (OSError, ValueError):
        return Report("blocked", "Cannot snapshot tree", [], "", False)

    from .coordination import Coordinator
    from .live import Live
    from .team import Handoff, Shared, Team

    if isinstance(decide, Live):
        decide.source_paths = tuple(sorted(ws.files))
    multi = (
        isinstance(decide, Live)
        and decide.local
        and mode == "correcting"
        and sum(not protected(p) for p in ws.files) > 1
    )
    team = decide if isinstance(decide, Team) else None
    if team:
        if mode != "correcting":
            raise ValueError("Team requires full review and verification")
        team.shared = Shared.model_validate(state.get("team", {}))
        if team.shared.transfers:
            team.role = team.shared.transfers[-1].agent
    usage = getattr(decide, "usage", None)
    identity = digest(
        [
            str(root.absolute()),
            ws.base,
            sorted(ws.reserved),
            asdict(grading),
            steps,
            retries,
            seconds,
            container_seconds,
            review,
            mode,
            getattr(decide, "__qualname__", type(decide).__name__),
            [getattr(decide, k, None) for k in ("model", "task", "limit", "cap", "rate")],
        ]
    )
    resuming = "identity" in state
    if state.setdefault("identity", identity) != identity:
        raise ValueError("Repository, provider or configuration changed")
    if (
        approve
        and reject
        or (approve or reject)
        and (
            not journal or not state.get("approval") or (approve or reject) != state["approval"]
        )
    ):
        raise ValueError("Approval does not match")
    if state.get("approval") and not (approve or reject):
        raise ValueError("Pending approval requires a decision")
    if state.get("approval") and time.time() > state["expires"]:
        raise ValueError("Approval expired")
    for prior in history:
        if prior.get("action") in ("apply_patch", "create_file") and isinstance(
            prior.get("result"), dict
        ):
            arguments = prior.get("arguments")
            if not isinstance(arguments, dict):
                raise ValueError("Missing checkpoint arguments")
            edit = TOOL.validate_python({"action": prior["action"], **arguments})
            if not isinstance(edit, Create | Patch):
                raise ValueError("Invalid checkpoint")
            ws.edit(edit)
    if state.get("overlay", {}) != {p: ws.files[p] for p in ws.status()}:
        raise ValueError("Checkpoint overlay mismatch")
    if usage is not None and "usage" in state:
        for field, value in state["usage"].items():
            setattr(usage, field, value)
    if state.get("inflight") and usage is not None:
        if not getattr(decide, "local", False):
            raise ValueError("Uncertain cloud usage")
        usage.requests += 1
        usage.reserved_tokens += 4352
    if state.get("approval"):
        state["until"] = time.time() + state.pop("remaining")
    wall = state.setdefault("until", started + seconds)
    deadline = time.monotonic() + min(seconds, float(wall) - time.time())
    if hasattr(decide, "deadline"):
        decide.deadline = min(deadline, decide.deadline)
    revision = state.get("revision", 0)
    idle = state.get("idle", 0)
    failures = state.get("failures", 0) + int(state.pop("testing", False))
    passed = state.get("passed", -1)
    repeats: Counter[str] = Counter(state.get("repeats", {}))
    interrupted = state.pop("test_key", None)
    if interrupted:
        repeats.pop(interrupted, None)
    exploration = state.get("exploration", 0)
    since_edit = state.get("since_edit", 0)
    attempts = state.get("attempts", 0)
    pending = state.get("pending")
    index: Index | None = None

    def save(event: str, status: str = "running", **data: object) -> None:
        if journal:
            state.update(
                exploration=exploration,
                since_edit=since_edit,
                revision=revision,
                idle=idle,
                failures=failures,
                passed=passed,
                attempts=attempts,
                repeats=dict(repeats),
                pending=pending,
                overlay={p: ws.files[p] for p in ws.status()},
            )
            if usage is not None:
                state["usage"] = asdict(usage)
                data["usage"] = state["usage"]
            if team:
                data["agent"] = team.role
                data["handoffs"] = len(state.get("team", {}).get("transfers", []))
            if event == "tool_finished" and data.get("action") in (
                "apply_patch",
                "create_file",
            ):
                from .inspection import sensitive

                diff = ws.diff()
                if len(diff.encode()) <= 262144 and not sensitive(diff):
                    data["_patch"] = diff
            journal.save(event, status, attempts=attempts, revision=revision, **data)

    def finish(status: str, reason: str) -> Report:
        try:
            intact = ws.intact()
        except (ValueError, OSError):
            intact = False
        if not intact:
            save("integrity_failed", "blocked")
            return Report(
                "blocked", "Original changed or inaccessible", history, "", False, run_id
            )
        if time.monotonic() >= deadline:
            status, reason = "budget-exceeded", "Runtime limit"
        save("finished", status, outcome=status, patch_hash=digest(ws.diff()))
        return Report(status, reason, history, ws.diff(), True, run_id)

    def remaining() -> float:
        if cancelled and cancelled():
            raise CancelledError
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        return min(45, container_seconds, left)

    if reject:
        save("rejected", "blocked", fingerprint=reject)
        return Report("blocked", "Human rejected edit", history, ws.diff(), True, run_id)
    if approve:
        state["approved"] = approve
        state.pop("approval")
        save("approved", fingerprint=approve)
    state["inflight"] = False
    save("resumed" if resuming else "started", mode=mode)
    try:
        if failures > retries:
            return finish("budget-exceeded", "Retry limit")
        while attempts < steps or pending:
            remaining()
            if pending:
                raw = pending
            else:
                attempts += 1
                if mode != "correcting" and revision:
                    raw = (
                        '{"action":"complete"}'
                        if passed == revision
                        else '{"action":"run_tests"}'
                    )
                elif mode == "single" and attempts > 1:
                    return finish("failed", "Single response did not edit source")
                else:
                    coordinated = None
                    queued = bool(state.get("coordination", {}).get("queue"))
                    if team:
                        if queued:
                            team.role = "coder"
                        else:
                            team.schedule(history, ws.files, revision)
                    tested = next(
                        (
                            e
                            for e in reversed(history)
                            if e.get("action") == "run_tests" and e.get("revision") == revision
                        ),
                        None,
                    )
                    fixed = ""
                    if multi and not team and not queued:
                        if not tested:
                            fixed = "run_tests"
                        elif passed == revision:
                            fixed = "complete" if revision else "blocked"
                    if multi and not fixed and (not team or team.role == "coder"):
                        assert isinstance(decide, Live)
                        coordinated = Coordinator(
                            decide,
                            ws.files,
                            state.get("coordination", {}),
                            team.source if team else "",
                            team.shared.finding if team else "",
                        )
                    state["inflight"] = not (fixed or queued)
                    save("decision_requested")
                    try:
                        if fixed:
                            raw = json.dumps(
                                {"action": fixed, "reason": "No failing baseline"}
                                if fixed == "blocked"
                                else {"action": fixed}
                            )
                        else:
                            step = coordinated.decide if coordinated else decide
                            raw = bounded_decision(step, json.dumps(history), deadline)
                            if coordinated:
                                state["coordination"] = dict(
                                    queue=coordinated.queue, error=coordinated.error
                                )
                                if team and raw != "{}":
                                    team.shared.transfers.append(
                                        Handoff(
                                            agent="coder",
                                            action="apply_patch",
                                            revision=revision,
                                        )
                                    )
                    except ValueError:
                        if not team:
                            raise
                        raw = "{}"  # Existing bounded invalid-decision recovery.
                    state["inflight"] = False
                    if team:
                        state["team"] = team.shared.model_dump()
            remaining()
            try:
                if len(raw) > 32768:
                    raise ValueError
                tool = TOOL.validate_json(raw)
            except ValueError:
                history.append({"error": "Invalid tool request"})
                save("invalid_decision")
                if len(history) >= 3 and all("error" in e for e in history[-3:]):
                    return finish("blocked", "Repeated invalid requests")
                continue
            pending = None
            normalized = tool.model_dump()
            if isinstance(tool, Search) or (
                isinstance(tool, Lookup) and tool.action == "find_symbol"
            ):
                normalized["query"] = tool.query.casefold()
            key = digest([ws.diff(), normalized])
            repeats[key] += 1
            idle += 1
            action = tool.action
            exploring = isinstance(tool, (Read, Search, ListFiles, Lookup)) or action in (
                "git_diff",
                "git_status",
            )
            exhausted = exploring and (exploration >= 12 or since_edit >= 6)
            if repeats[key] > 1 or exhausted:
                if not team and passed == revision and ws.status() and mode == "correcting":
                    action = "complete"
                    tool = Request(action="complete")
                else:
                    history.append(
                        {
                            "error": "Exploration limit"
                            if exhausted
                            else "Duplicate suppressed",
                            "recovery": "Use existing evidence or change strategy.",
                            "revision": revision,
                        }
                    )
                    save("recovery", action=action, duplicate=repeats[key] > 1)
                    if (
                        repeats[key] >= 3
                        or idle >= 10
                        or all("error" in e for e in history[-2:])
                        and len(history) >= 2
                    ):
                        return finish(
                            "budget-exceeded" if exhausted else "blocked",
                            "No progress after recovery",
                        )
                    continue
            if idle > 10:
                return finish("blocked", "No progress before edit")
            if exploring:
                exploration += 1
                since_edit += 1
            if mode == "single" and not revision and not isinstance(tool, Patch):
                return finish("failed", "Expected a single patch")
            result: object
            if isinstance(tool, Blocked):
                return finish("blocked", tool.reason)
            if isinstance(tool, Lookup):
                if index is None:
                    index = Index(ws.files.copy())
                result = index.lookup(tool)
            elif isinstance(tool, ListFiles):
                result = sorted(ws.files)
            elif isinstance(tool, Read):
                if tool.path not in ws.files:
                    result = "Access denied. Use a listed path only."
                else:
                    result = ws.files[tool.path].splitlines()[tool.start - 1 : tool.start + 99]
            elif isinstance(tool, Search):
                result = [
                    [p, i]
                    for p, s in ws.files.items()
                    for i, line in enumerate(s.splitlines(), 1)
                    if tool.query.casefold() in line.casefold()
                ][:20]
            elif isinstance(tool, Create | Patch):
                before = ws.files.copy()
                try:
                    ws.edit(tool)
                except ValueError as exc:
                    if str(exc) != "Expected one distinct matching span":
                        raise
                    history.append(
                        {
                            "action": action,
                            "result": "No unique match. Use current source.",
                            "current": ws.files.get(tool.path, "")[:1600],
                        }
                    )
                    save("patch_mismatch")
                    if len(history) > 1 and "recovery" in history[-2]:
                        return finish("blocked", "Patch mismatch after recovery")
                    continue
                if review or isinstance(tool, Create):
                    fingerprint = digest(
                        [run_id, identity, revision, tool.model_dump(), ws.diff()]
                    )
                    if state.pop("approved", None) != fingerprint:
                        proposal = ws.diff()
                        ws.files = before
                        if not journal:
                            passed = -1
                            history.append(
                                {"action": action, "result": "Denied: approval required"}
                            )
                            continue
                        pending = tool.model_dump_json()
                        repeats[key] -= 1
                        idle -= 1
                        state.update(
                            approval=fingerprint,
                            expires=time.time() + 3600,
                            remaining=deadline - time.monotonic(),
                        )
                        save("approval_requested", "awaiting-approval", fingerprint=fingerprint)
                        return Report(
                            "awaiting-approval",
                            "Review proposed edit",
                            history,
                            ws.diff(),
                            ws.intact(),
                            run_id,
                            fingerprint,
                            proposal,
                        )
                revision += 1
                since_edit = 0
                index = None
                idle = 0
                result = ws.status()
            elif action == "git_status":
                result = ws.status()
            elif action == "git_diff":
                result = ws.diff()[:8192]
            elif action == "run_tests":
                passed = -1
                state["test_key"] = key
                state["testing"] = True
                save("test_started")
                from .resources import before_docker

                before_docker()
                test = execute(ws.files.copy(), remaining(), deadline=deadline)
                state.pop("test_key")
                state["testing"] = False
                result = asdict(test)
                passed = revision if test.code == 0 else -1
                if test.code:
                    failures += 1
            else:
                if passed != revision or not ws.status():
                    result = "Run passing tests on a changed revision first"
                else:
                    candidate = {p: s for p, s in ws.files.items() if not protected(p)}
                    save("verification_started")
                    from .resources import before_docker

                    before_docker()
                    check = execute(candidate, remaining(), grading.inputs, deadline=deadline)
                    valid = False
                    if check.code == 0 and grading.expected and len(check.stdout) < 8192:
                        try:
                            valid = json.dumps(json.loads(check.stdout)) == json.dumps(
                                grading.expected
                            )
                        except (ValueError, RecursionError):
                            pass
                    history.append(
                        {
                            "action": "independent_verification",
                            "passed": valid,
                            "code": check.code,
                            "seconds": check.seconds,
                        }
                    )
                    if not valid:
                        return finish("failed", "Independent checks failed")
                    return finish("verified", "Public tests and independent checks passed")
            history.append(
                {
                    "action": action,
                    "arguments": tool.model_dump(exclude={"action"}),
                    "revision": revision,
                    "result": result,
                }
            )
            save(
                "tool_finished",
                action=action,
                result_hash=digest(result),
                exit_code=test.code if action == "run_tests" else None,
            )
            if (
                mode != "correcting"
                and revision
                and action == "run_tests"
                and passed != revision
            ):
                return finish("failed", "Final candidate failed tests")
            if failures > retries:
                return finish("budget-exceeded", "Retry limit")
    except BudgetExceeded:
        return finish("budget-exceeded", "Provider budget reached")
    except (TimeoutError, subprocess.TimeoutExpired):
        return finish("budget-exceeded", "Execution deadline")
    except (OSError, RuntimeError, ValueError):
        return finish("blocked", "Denied operation or unavailable sandbox")
    return finish("budget-exceeded", "Decision limit")
