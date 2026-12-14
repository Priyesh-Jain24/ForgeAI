# Phase 2B retrieval refinement · 14 December 2026

## Diagnosis

For the three historical misses, MiniLM already ranked the correct declaration
first. None matched a query word in the short symbol name. Original reciprocal
rank fusion with offset 60 gave many weak matches nearly the same weight as
strong ones. The keyword ranks below count chunks before definition deduplication.

| Behavior | Keyword | Old fused | New fused |
|---|---:|---:|---:|
| Permanent cookie expiration | 5 | 23 | 4 |
| Template autoescaping | 2 | 9 | 1 |
| Dictionary to cookie jar | 3 | 6 | 1 |

## Paired retrieval experiment

[24 new tasks](retrieval-holdout.json) were frozen by SHA-256 before tuning.
Two proposed targets in a filtered Requests file were replaced before scoring.
Eight tasks per snapshot cover Flask and Requests src plus Django django/utils
at 9e7cc2b628fe8fd3895986af9b7fc9525034c1b0. See [prior pins](hybrid.md).
These are new queries on public code, not a blind external evaluation.
Python AST in the grader resolved the annotated function in each file.
Only behavior text reached the ranker. Each query used identical MiniLM results
across four methods. [Raw results](retrieval-refinement.jsonl) include scores
before and after context packing. One relevant file and definition line per task.

| New tasks | Recall@1 | Recall@3 | Recall@5 | Mean bytes | Ranking ms |
|---|---:|---:|---:|---:|---:|
| Original | 14/24 | 19/24 | 20/24 | 1109 | 3.46 |
| Weighted fusion | 14/24 | 23/24 | 24/24 | 1101 | 3.40 |
| Plus expansion | 13/24 | 23/24 | 24/24 | 1099 | 3.54 |
| Plus dependency support | 14/24 | 23/24 | 24/24 | 1099 | 3.67 |

All 24 final targets survived packing. The original set improved from 9/12 to
12/12 at five. The 90% target was met on this sample only. Rank-one accuracy
on new tasks stayed at 58.3%. Shared dense search averaged 45.51 ms per
new task. The paired run used 432 query tokens across 36 queries and
101,439 total MiniLM tokens including 1,068 newly embedded Django documents.
No additional model reranker or expanded packet was required.

The largest effect came from rank decay. Each channel votes once per
definition using weight / (5 + rank), with weights 1.5 for semantic,
1 for BM25 and 0.7 for short symbols. English inflections present in the
snapshot get 0.45 term weight for at most 32 original terms. Explicit local
imports referenced by top chunks supply a small 0.25 vote. No recursive
traversal. The latter two signals changed specific rankings but showed no
aggregate coverage advantage over weighting alone. Expansion also cost
one original top-three hit. Reassess on fresh tasks before further tuning.

## Guided selection and verification

Guided inspection now sends a closed object with required choice and text
fields. A short enum replaces the provider-sensitive root oneOf. Runtime
code binds each choice to one candidate and permits completion only after
a read. Unknown choices, extra fields and overlong inputs fail validation.
The original inspection loop still verifies a nonempty cited line. Only
local Ollama was exercised. Groq compatibility remains unverified pending
separate approval. No changes to default model or cloud access.

[Local Qwen3 4B results](refined-qwen.jsonl) on the original twelve repeated
tasks used 24 decisions, 12,920 input and 757 output tokens. Average agent
time was 4.53 s excluding retrieval and preload. All twelve read and cited
candidate one. Nine verified versus five previously. Cookie expiration,
session transactions and HTTP status errors required ranks four, three and
two. The schema and ranking both changed, so this cannot isolate a model
improvement. The new 24 tasks measured retrieval only.

## Reproduction

From the trusted root with the pinned checkouts under ignored .tools,
use the local live environment in the README with OPENBLAS_NUM_THREADS=1.
Run `.\.venv\Scripts\python.exe -m forgeai.refinement_eval` for paired
retrieval. The evaluator checks the frozen task digest. For the original
guided comparison, `forgeai.hybrid_eval --locate` now uses the refined
ranker and flat schema for its hybrid arm. Historical traces remain unchanged.
Run Docker tests after releasing Qwen. All 85 tests, Ruff lint and format,
strict mypy, lock and dependency checks passed. All three checkouts stayed clean.
