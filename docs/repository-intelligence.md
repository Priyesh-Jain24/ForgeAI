# Phase 2A validation

Qwen3 4B is the local default. Override it with FORGEAI_MODEL or --model.
All model requests in this evaluation used the loopback Ollama endpoint.
The source checkouts were inspected as data. No project setup scripts or tests
from either checkout were executed.

| Pinned source | Eligible files | Class and function definitions | Direct edges | Syntax errors |
|---|---:|---:|---:|---:|
| [pytest 8.4.1](https://github.com/pytest-dev/pytest/tree/8d99211f0ce3927eb7ee579f7b4f969da06dc787) | 253 | 6,273 | 642 | 0 |
| [Django 5.2](https://github.com/django/django/tree/9e7cc2b628fe8fd3895986af9b7fc9525034c1b0) | 2,720 | 35,983 | 7,723 | 1 |

Cold indexing parsed all 2,973 eligible files. A second unchanged pass parsed zero.
Refresh still scans and hashes source and rebuilds the graph. The syntax error
was in Django's tests/test_runner_apps/tagged/tests_syntax_error.py. Tree-sitter
retained the partial index. Counts reflect the filtered source view.

## Definition retrieval

A separate Python AST walk supplied reference paths and lines. Per project,
100 unique definition names were selected by SHA-256 order. The text baseline
returns case-insensitive substring hits in path and line order. The index
prioritizes exact names. A result must match both file and line.

| Repository | Text top 1 | Index top 1 | Text top 5 | Index top 5 |
|---|---:|---:|---:|---:|
| pytest | 86/100 | 100/100 | 95/100 | 100/100 |
| Django | 84/100 | 100/100 | 94/100 | 100/100 |

This measures exact, unambiguous definition lookup. It does not measure
natural-language search, overload resolution or full dependency accuracy.

## Autonomous inspection

Each of six prompts was run once per mode. The model had to locate a named
class, read its source and return its exact declaration with the correct path
and line. Both modes had 10 decisions and 25,000 tokens per task. Both could
list files, search text and read excerpts. Indexed mode also exposed structured
lookups. Input and output counts are the provider-reported totals across all
attempts, including failed ones.

| Mode | Exact successes | Calls | Input | Output | Total | Agent time |
|---|---:|---:|---:|---:|---:|---:|
| Text | 0/6 | 60 | 80,042 | 1,201 | 81,243 | 110.75 s |
| Indexed | 3/6 | 49 | 46,961 | 1,445 | 48,406 | 92.59 s |

Indexed mode used 40.4% fewer tokens. FixtureDef, Metafunc and QuerySet passed.
CallInfo, URLResolver and QueryDict exhausted the decision budget after repeated
reads. All six text trials exhausted the same budget. Timings exclude indexing.
A class and method shared the name Metafunc. The class grader was corrected
to filter by node type before that task ran. The first four completed trials
were retained and the remaining eight ran once. No trial was discarded.

These are read-only navigation tasks. No autonomous editing performance on
either project was measured. The next reliability test should target repeated
reads after the correct declaration is already visible.

[Per-query ranks and local action traces](retrieval-trials.jsonl) ·
[Evaluation code](../src/forgeai/retrieval_eval.py)

To reproduce with separate approval, check out the commits above under
.tools/pytest-repo and .tools/django-repo. From a fresh trusted ForgeAI checkout
with the live extra and local model installed, enable FORGEAI_LIVE_ENABLED=1
and run python -m forgeai.retrieval_eval. Existing JSONL rows are resumed,
so use a fresh output file for an independent repeat.
