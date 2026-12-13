"""Deterministic shipping scenario. No model calls."""

import json
from pathlib import Path

from .coding import Evaluation, Report, run


def shipping_script(history: str) -> str:
    events = json.loads(history)
    if not events:
        return '{"action":"list_directory"}'
    last = events[-1]
    action = last["action"]
    result = last["result"]
    if action == "list_directory":
        return '{"action":"search_text","query":"def fee"}'
    if action == "search_text" and result:
        return json.dumps({"action": "read_file", "path": result[0][0]})
    if action == "read_file":
        if "    return 5" in result:
            return json.dumps(
                {
                    "action": "apply_patch",
                    "path": "shipping.py",
                    "old": "return 5",
                    "new": "return 0 if total > 50 else 5",
                }
            )
        if any("total > 50" in line for line in result):
            return json.dumps(
                {
                    "action": "apply_patch",
                    "path": "shipping.py",
                    "old": "total > 50",
                    "new": "total >= 50",
                }
            )
    if action == "apply_patch":
        return '{"action":"run_tests"}'
    if action == "run_tests":
        if result["code"] == 0:
            return '{"action":"git_status"}'
        if (
            "FAIL: test_boundary" in result["stderr"]
            and "FAIL: test_large" not in result["stderr"]
        ):
            return '{"action":"read_file","path":"shipping.py"}'
    if action == "git_status":
        return '{"action":"git_diff"}'
    if action == "git_diff":
        return '{"action":"complete"}'
    return '{"action":"blocked","reason":"Unexpected fixture or test outcome"}'


def shipping_grade() -> Evaluation:
    return Evaluation(
        ("shipping", "fee", [[0], [35], [49], [50], [51], [1000]]), [5, 5, 5, 0, 0, 0]
    )


def demo(root: Path) -> Report:
    return run(root, shipping_script, shipping_grade())
