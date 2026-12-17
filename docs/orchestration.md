# Phase 5 · Sequential agent orchestration

Select **Five agents · sequential** in the dashboard for Fix shipping fee
calculation or a graded GitHub repair. The default remains **Single agent**
with local Qwen3 4B. For the API, add `"strategy":"team"` to a
`fix-shipping` task or a GitHub issue request with `"mode":"repair"`.
Inspection, scripted demos and literal search retain their existing execution paths.
Team mode accepts only the two local model IDs supported by the API.

## Execution and recovery

The orchestrator schedules one specialist decision per coding step. Four
roles use distinct instructions, evidence and JSON schemas on one local
model. The tester is deterministic. A role cannot directly run commands,
change files, approve an edit, publish to GitHub or grade itself.

| Role | Required evidence | Handoff |
| --- | --- | --- |
| Planner | Tree-sitter implementation symbols | Target identifier and acceptance criterion, then symbol lookup |
| Researcher | Plan and lookup results | Eligible implementation path for a source read |
| Tester | Initial source read or a new revision | Public Docker suite result bound to the revision |
| Coder | Current source and a failing test or review finding | Exact replacement subject to normal patch validation and approval |
| Reviewer | Passing changed revision and Git diff | Request another edit or permit independent verification |

The scheduler uses the engine's persisted tool results to decide which
dependencies are satisfied. A changed revision invalidates prior tests.
Failed tests lead back to research and editing. A review finding returns
to the coder with refreshed source. Only the runtime can assign verified
status after separate Docker execution against the independent grader.

Each checkpoint includes shared plan, current finding, role/action/revision
records, existing tool history, overlay and cumulative usage. Recovery
uses the same SQLite journal, source and provider identity checks, and
reservations for interrupted decisions. SSE and history expose agent names
and decision counts without publishing handoff text or private reasoning.

All roles share one 24-step API limit, 20 inference calls, 50,000 tokens,
90 active seconds, a 15-second container deadline and the existing
three-retry setting. The baseline failure counts toward the failure
limit. The runtime stops repeated invalid decisions and duplicate tools.
Human approval waits pause active time. Approval expires after one hour.
A reviewer agent cannot grant human approval.

## Scope

This is a targeted Python repair workflow. The planner considers up to
48 implementation symbols and the researcher selects from up to 40 paths
with lookup hits prioritized. The coder sees a bounded source excerpt
and can replace one exact span per edit. It cannot create files. The
workflow requires a failing baseline. Large files, multi-module changes
and features without reproductions are outside this benchmark.

## Reproducing the comparison

Use the trusted project environment with the live extra, local Qwen3 4B
and the existing pinned Docker image. Each invocation runs six serial
trials and releases the model afterward.

```powershell
$env:FORGEAI_LIVE_ENABLED = '1'
.\.venv\Scripts\python.exe -I -m forgeai.team_benchmark
.\.venv\Scripts\python.exe -I -m forgeai.team_benchmark --holdout
```

The harness generates temporary source and public tests, keeps three
additional cases per function outside the agent workspace and uses
disposable overlays. Both arms use the same task, original source, public
tests, independent verifier and model. Order alternates. Each run has
20 steps, 20 model calls, 50,000 tokens, 150 seconds and a 25-second
container timeout. Local evaluation omits interactive approval waits.
API approval and recovery are tested separately with deterministic
decisions and real Docker execution.

## Live results · 17 December 2026

All 18 timed trials used local Qwen3 4B. Each row below covers three
distinct tasks, one attempt per task. The [trial records](team-results.jsonl)
include fixture hashes, action sequences, timing, token counts, memory
samples and outcomes. They exclude an additional diagnostic planner
request used to isolate the symbol validation error.

| Batch | Strategy | Verified | Calls | Total tokens | Mean seconds | Minimum available RAM, MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Initial | Single | 3/3 | 18 | 9,655 | 14.79 | 482 |
| Initial | Team | 0/3 | 3 | 434 | 2.83 | 856 |
| Rerun | Single | 3/3 | 18 | 9,655 | 13.52 | 779 |
| Rerun | Team | 3/3 | 12 | 2,857 | 10.93 | 809 |
| Holdout | Single | 3/3 | 18 | 10,652 | 13.56 | 761 |
| Holdout | Team | 3/3 | 14 | 3,814 | 12.68 | 790 |

The initial planner failed validation before dispatch on clamp, distance
and multiple. A local diagnostic confirmed an invalid symbol field. The
planner now selects from actual indexed identifiers. The rerun used the
same fixtures. The final comparison used unseen overage, same_sign and
wrap tasks. The team needed a second patch on overage. Both strategies
passed all independent checks on the holdout and preserved every original.

Holdout team execution used 64.2% fewer tokens and 6.5% less mean time.
It was slower on two of the three tasks. The mean improvement came from
same_sign. Token differences include role-specific prompts, smaller
schemas and deterministic tester dispatch. The study does not isolate the
effect of the number of agents. Keep single-agent execution as the default.

Ollama reported 3.29 GiB of resident model allocation including 2.18 GiB
of VRAM after each trial. Available RAM is a machine-wide minimum sampled
every 250 ms, sensitive to other processes. Neither metric measures peak
process memory. Timing excludes model preload. These small one-function
tasks use the existing shipping.py fixture layout. They do not establish
performance on unfamiliar large repositories or general coding workloads.
