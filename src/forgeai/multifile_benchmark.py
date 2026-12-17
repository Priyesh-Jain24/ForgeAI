"""Local paired evaluation with public callers and independent cross-module cases."""

import json
import os
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from .coding import Evaluation
from .journal import digest
from .live import DEFAULT_MODEL
from .resources import managed
from .team_benchmark import trial

HELPERS = {
    "tickets": Evaluation(("rates", "half_price", [[3], [14], [21]]), [1, 7, 10]),
    "inventory": Evaluation(("stock", "dispatch", [[0, 4], [7, 3], [2, 8]]), [0, 3, 2]),
    "rental": Evaluation(("pricing", "daily", [[0], [1], [17]]), [0, 4, 68]),
}
CASES = [
    (
        "tickets",
        "Fix half_price so junior tickets cost half the base fare rounded down.",
        {
            "rates.py": "def half_price(base):\n    return base // 3\n",
            "checkout.py": "from rates import half_price\n\ndef total(base, count):\n"
            "    return half_price(base) * count\n",
        },
        [(10, 2, 10), (7, 1, 3), (1, 3, 0), (9, 4, 16), (0, 1, 0), (100, 2, 100)],
    ),
    (
        "inventory",
        "Fix dispatch so the warehouse never sends more than requested or available.",
        {
            "stock.py": "def dispatch(available, requested):\n"
            "    return max(available, requested)\n",
            "checkout.py": "from stock import dispatch\n\ndef total(stock, order):\n"
            "    return stock - dispatch(stock, order)\n",
        },
        [(5, 3, 2), (2, 7, 0), (4, 4, 0), (0, 9, 0), (27, 0, 27), (81, 50, 31)],
    ),
    (
        "rental",
        "Fix daily and total. Daily rental costs 4 per day. "
        "Add the supplied deposit exactly once.",
        {
            "pricing.py": "def daily(days):\n    return days * 2\n",
            "checkout.py": "from pricing import daily\n\ndef total(days, deposit):\n"
            "    return daily(days) - deposit\n",
        },
        [(2, 0, 8), (0, 8, 8), (1, 3, 7), (3, 2, 14), (0, 0, 0), (9, 12, 48)],
    ),
]


def main() -> None:
    os.environ.update(
        HF_HUB_OFFLINE="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        LITELLM_TELEMETRY="False",
        NO_PROXY="localhost,127.0.0.1",
    )
    import_module("litellm")
    with managed(DEFAULT_MODEL, docker=True), TemporaryDirectory() as work:
        for i, (name, prompt, files, cases) in enumerate(CASES):
            root = Path(work) / name
            root.mkdir()
            sources = dict(files)
            tests = (
                "import unittest\nfrom checkout import total\nclass Tests(unittest.TestCase):\n"
            )
            for j, (a, b, y) in enumerate(cases[:3]):
                tests += (
                    f"    def test_{j}(self):\n        self.assertEqual(total({a},{b}),{y})\n"
                )
            sources["test_checkout.py"] = tests
            for path, content in sources.items():
                (root / path).write_bytes(content.encode())
            grade = Evaluation(
                ("checkout", "total", [[a, b] for a, b, _ in cases[3:]]),
                [y for _, _, y in cases[3:]],
            )
            for team in (bool(i % 2), not bool(i % 2)):
                row = trial(
                    root,
                    prompt + " Read source, reproduce, patch and test.",
                    grade,
                    team,
                    HELPERS[name],
                )
                print(json.dumps(dict(task=name, fixture=digest(sources), **row)), flush=True)


if __name__ == "__main__":
    main()
