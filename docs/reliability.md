# Phase 2A reliability follow-up

Starting point: `8cd05bc`. Qwen3 4B remains the configurable default. All inference ran on local Ollama. No Phase 2B work was started.

## What passed

| Cohort | Checkpoint | First run | Final inspection rerun |
|---|---:|---:|---:|
| Original Qwen3 indexed inspections | 3/6 | 5/6 | 6/6 |
| New Qwen3 indexed inspections | — | 4/6 | 6/6 |
| Text-only control | 0/6 | 1/6 | 0/6 |
| Qwen3 coding trials | 9/9 | 9/9 | — |
| New Qwen3 coding trials | — | 3/3 | — |
| Qwen2.5 coding control | 6/9 | 6/9 | — |

The final indexed inspection and Qwen3 coding cohorts each passed 12/12.
Across both indexed inspection rounds and Qwen3 coding the result was 33/36 (91.7%).
Counting every attempt, including weaker controls, both inspection rounds and the
single-response baseline, yields 42/60 (70%). The 80% target was met on the default
indexed and coding paths, not across all controls.

The three-arm Qwen2.5 shipping comparison reproduced the original outcomes.
The single response failed. Tool-enabled and self-correcting agents passed.
The self-correcting run used 9 calls and 7,833 tokens versus 12 calls and
12,026 tokens previously. Qwen2.5 still stalled on all three shipping trials
in the separate coding suite. Schema validity does not imply a correct edit.

## Evidence and costs

Both inspection rounds retained the original AST reference locations and all
200 ranks. Indexed top-1 stayed at 200/200 and literal top-1 at 170/200.
The six original indexed tasks went from 48,406 reported tokens at checkpoint
to 9,088 and then 8,867. The final round used 18 calls on those six tasks.
Across every cohort the providers reported 294 calls, 169,537 tokens and no
API fees. The model was unloaded after evaluation. No benchmark containers
remained. All 72 automated tests passed, including Docker and recovery tests.
Ruff, formatting, strict mypy, lock and dependency checks passed.

## Changes and limits

The first inspection pass suppressed duplicates but still stalled on Metafunc,
BaseHandler and ModelForm. For the full second pass the runtime restricted the
next read to unread definition candidates returned by tools when the task asks
for an exact declaration. The model still had to produce the declaration,
path and line. Neither the runtime nor the model received the reference answer.
The AST grader checked the exact answer and location. ModelForm also occurs in
nested tests, so the new prompt specifies the top-level class. The first pass
resumed at that case after a name collision in the grader. No results were dropped.

The new inspections were six other classes from the same two repositories.
The second round repeats those cases after tuning, so it is not a fresh holdout.
Text-only search remained unreliable. The coding fixtures are small, standalone
Python tasks. The three new cases covered percentage discounts, deduplication
and interval overlap. Each failed public tests before editing and passed both
public and independent checks after editing. The discount patch uses floating-point
division, which can lose precision on very large integers outside the tested range.
No benchmark patch was applied to the original sources.

[First inspection round](reliability-inspection.jsonl) ·
[Final inspection round](reliability-inspection-final.jsonl) ·
[Coding trials](reliability-coding.jsonl) ·
[Three-arm comparison](reliability-arms.json)
