# Phase 7A · Coordinated Python repairs

## What changed from V1

The [Phase 6 baseline](validation.md) is tagged locally as `forgeai-v1`
at `f869139`. On the three development tasks, the single agent scored
0/3 and the sequential team 2/3. Exact source matching stalled edits on
tickets and inventory. Fixing rental at the caller left the helper broken.
Selecting one file at a time also hid the relationship between two defects.

Local correcting runs with multiple editable Python files now share a
coordinator. The single agent starts with public tests. The team retains
planning, research, testing and review. The coordinator ranks source by
task symbols, module names, error paths and the researcher's focus, then
adds direct imports and importers. Up to eight modules contribute imports
and short undecorated top-level function bodies. Public failure feedback
uses the last 1,000 stderr characters. Independent probes stay private.

The model proposes up to eight named function replacements together.
The runtime derives exact source spans from the snapshot, groups edits
per file and checks signatures across the projected tree before dispatch.
It rejects new argument-binding conflicts on recognized calls and feeds
plan errors back for bounded correction. The journal records the remaining
edits with a digest per intermediate snapshot. Each edit still goes through
the existing workspace policy and configured review gate. Tests run after
the queue drains. A partial batch can remain in the disposable overlay
if interrupted or denied. A partial batch cannot bypass final verification.

## Development and evaluation

The first line-based development format blocked all six runs. Qwen
returned whole function bodies. Switching to function targets yielded
4/6 verified on those same development cases. The single agent fixed
inventory and rental. The team fixed tickets and inventory. Both remaining
attempts exhausted invalid-request recovery. Development excludes all
[20 evaluation cases](../benchmarks/holdout7.jsonl). The holdout was
authored for this evaluation and kept out of model development runs.
These synthetic cases are now public and should be treated as regression
fixtures in future work.

From the trusted project root with the README environment, Linux Docker,
the sandbox image and Ollama Qwen3 4B ready, use a new output filename.

```powershell
$env:FORGEAI_LIVE_ENABLED = "1"
.\.venv\Scripts\python.exe -I -m forgeai.holdout local-results.jsonl
```

One fresh run per strategy per task, alternating first strategy. Each
uses a 20-step, 20-request, 50,000-token, 150-second ceiling with
25 seconds per container. Measured wall time includes in-run grading
and follow-up probes, excludes preload and the pristine regression check.
Token totals include input and output across roles. No cloud inference.
The agent sees the task and public workspace, including test feedback. All fixture execution uses restricted Docker.

Each task requires reasoning across modules. Some require changing only
one side of a contract. Cases cover numeric boundaries, collections,
defaults, keyword arguments, aliased imports, helper and caller defects,
distractors and transitive dependencies. Public tests alone cannot pass
a task. The evaluator checks hidden caller examples, a previously passing
input and direct helper behavior. Regression probes run on the final
overlay even for unsuccessful attempts. Missing probes are unknown.
Helper probes run only on candidates still eligible for success. Strict
JSON comparison can reject a float for an expected integer even when
Python numeric equality passes.

## Live Qwen3 4B results

[Raw records](holdout7-results.jsonl) cover 40 unique task/strategy pairs.
All fixture hashes matched. All originals were intact, and token accounting
was complete for every trial. The 20 baseline regression checks passed.

| Strategy | Verified | Verified with 2+ edited files | Regressions | Requests | Input + output tokens | Mean / median seconds |
|---|---:|---:|---:|---:|---:|---:|
| Single | 10/20 | 8 | 1 | 42 | 17,407 + 3,851 | 15.87 / 12.77 |
| Sequential team | 9/20 | 6 | 3 | 113 | 31,120 + 6,189 | 23.45 / 19.94 |

Both solved six tasks, only single solved four, only team solved three
and neither solved seven. Single used 21,258 tokens over 317.46 seconds.
Team used 37,309 over 468.93 seconds. Minimum sampled system-wide free RAM
was 639 and 615 MiB respectively. Other processes affect these values.

Repeated invalid requests ended six single and eight team runs. These
events combine schema, target and patch validation failures, so exact
causes cannot be reconstructed from the recorded actions. Single stalled
once and team exhausted retries once. The caller grader rejected one
candidate per arm. Helper checks rejected two single and one team result.
Regression failures overlap these outcomes. Both regressed on thermometer.
Team also regressed on suffix and minutes. All 40 regression probes ran.

The single agent recovered on offset after a second edit. The team
revisited both files on rolling and verified after a failed test cycle.
Keep single as default for lower latency and token use. One paired run
per case and a one-task margin cannot establish superiority. These are
small Python exercises, with one regression probe each. The benchmark
does not establish reliability on large, unfamiliar repositories.

## Limits and reproducibility

The live process used one frozen runtime. Separate defensive checks added
after launch contain malformed Python, reject ambiguous duplicate targets
and skip import lines over 240 characters. These guards were tested
separately and the live suite was not rerun against them.

The edit mode does not handle classes, decorated functions, new imports or
module constants. Static binding can miss relative imports, rebinding,
dynamic dispatch or argument unpacking. It cannot prove semantics.
Diagnostics should next distinguish invalid schemas, unchanged plans and
interface conflicts without recording source or model reasoning. Use
fresh tasks to assess future changes. No Phase 7B work is included.
