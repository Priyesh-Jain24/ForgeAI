# Implementation roadmap

## Phase 7A · General-purpose multi-file coding

The local tag `forgeai-v1` preserves Phase 6 at `f869139`. See the
[paired evaluation](multifile.md) for coordinated Python edits, limitations
and results. Phase 7B has not started.

## Phase 6 · Hardening and validation

See the [security review and final validation](validation.md) for local
and hosted results, deployment boundaries and remaining release risks.

## Phase 5 · Multi-agent orchestration

The [sequential team](orchestration.md) shares one local model, the coding
engine, approval gates and verification budgets. Single-agent execution
remains the default pending broader evaluation.

## Phase 4 · GitHub integration

The [GitHub workflow](github.md) connects allowlisted repositories and
issues to local runs and reviewer-approved draft PRs. Validation uses
mock responses and a dedicated temporary Git remote. Hosted CI evidence
and credential renewal remain unverified.

## Phase 3C · Real-time integration

The [dashboard](dashboard.md) follows the active worker over SSE, resumes
by sequence and reconciles with persisted FastAPI state. Browser validation
covers a local Qwen3 repair, cancellation and recovery after worker exit.

## Phase 3B · Local dashboard

The [dashboard](dashboard.md) supports submission, timeline and history,
pending edit review, cancellation, recovery and local model settings.

## Phase 3A · Local FastAPI backend

[Live validation](api-live-validation.md) passed with one retry after a
Docker deadline. Qwen3 4B completed a reviewer-approved repair and passed
independent verification. Separate live inspections confirmed crash recovery
and cancellation. The Docker-enabled suite passed 98 tests afterward.

The [backend](api.md) exposes the existing inspection and coding engines
through an authenticated, bounded queue, SQLite checkpoints, human review
and resumable event streams. Qwen3 4B remains the local default. Coding
requires the shipping grader. The server is for one trusted local operator.

Initial backend validation passed 98 tests including 13 API tests, restricted Docker
verification, process-exit recovery and OpenAPI contract comparison.
Ruff lint and formatting, strict mypy and uv checks passed. A separate
loopback Uvicorn check observed a live SSE event before the worker finished,
concurrent status access and stream closure after cancellation. API tests
used scripted or mocked decisions. Live results are recorded separately above.

## Phase 2B · 14 December 2026

Phase 2B is complete at Git checkpoint `ccf012b`. See the [paired benchmark](hybrid.md),
[cloud comparison](groq-comparison.md), [refinement](retrieval-refinement.md)
and [final validation](final-validation.md). Recall@5 reached 24/24 on the
held-out queries. Local selection under shuffle remained weaker than taking
the first ranked hit. Keep hybrid opt-in and Qwen3 4B as default.
All 85 tests and quality checks passed at handoff.

## Phase 2A checkpoint · 13 December 2026

Phases 0 through 2A were implemented at this checkpoint.
The last validation run passed 62 tests, Ruff lint and formatting, strict
mypy, lock consistency and dependency compatibility. A Docker recovery test
initially timed out under memory pressure. It passed after Qwen3 was unloaded
with the original timeout unchanged. These results predate the documentation checkpoint.

The [Django and pytest evaluation](repository-intelligence.md) covered 2,973
eligible Python files and 42,256 definitions. The unchanged refresh reparsed zero files.
The index ranked the correct location first for 200/200 unique-name queries,
compared with 170/200 for literal search. Across six paired local tasks, Qwen3
completed 3/6 with indexed tools and 0/6 with text search. Indexed runs used
48,406 tokens versus 81,243, a 40.4% reduction including failures.

### Remaining limitations

- CallInfo, URLResolver and QueryDict exhausted the ten-decision budget after
  repeated reads. Correct retrieval alone does not guarantee a complete answer.
- The sample measures read-only navigation. Large-repository edits, ambiguous
  names and broader coding success targets remain unverified.
- Indexing covers filtered Python files. References are identifier matches,
  imports are static, and refresh still scans and hashes eligible files.
- Docker grading supports small, dependency-free unittest fixtures. The local
  checkpoint database can contain source excerpts and test output in plaintext.

### Original Phase 2A recommendations (historical)

1. Review the [failed traces](retrieval-trials.jsonl) and design a regression
   test for repeated reads after the required citation is already available.
2. Improve completion decisions while preserving citation checks and budgets.
   Review Docker timeout behavior with the model resident.
3. After approval for live evaluation, repeat the paired tasks and compare
   exact completions, total tokens and unsupported citations. Decide whether
   the remaining failures justify starting Phase 2B.

## Phases

| Phase | Deliverable and exit evidence |
| --- | --- |
| 0 | Installable CLI, locked checks and a verified restricted Linux probe. |
| 1A | One read-only CLI loop with typed decisions, directory listing, bounded reads and search. Show different tool paths on two fixture variants and cite actual files. Reject invalid decisions and enforce step limits. |
| 1B | Apply patches to disposable snapshots. Run unittest in Docker and demonstrate a failed check causing a revised patch and passing rerun. No original checkout changes. |
| 1C | Persist checkpoints, reconcile interrupted writes, bind approvals to actions, harden policies and run independent evaluations. |
| 2A | Tree-sitter parsing, symbol and import indexing, incremental refresh and structured search. |
| 2B | Implemented local semantic and hybrid retrieval for Python inspection. |
| 3A | Local FastAPI service using the existing SQLite journal and engine. |
| 3B | Local Next.js dashboard with server-side credentials and polling. |
| 3C | Resumable SSE and browser-to-agent validation. |
| 4 | GitHub issue intake, isolated commits and approved draft pull requests. |
| 5 | Sequential specialists, persisted handoffs and a paired local benchmark. |
| 6 | Harden isolation, authentication, observability, recovery and deployment. |

## Evaluation protocol

Use deterministic scripted providers for validation, policy denial, interruption, retry and budget tests. These results never count toward live autonomy scores. Phase 0 smoke tests exercise only the installed CLI.

For live comparisons hold the task, base commit, initial context, model version, sampling settings and aggregate cost/time ceilings constant. Compare one response with no tools, tools without post-test revision, a self-correcting loop and eventually coordinated agents. Give each arm the same initial source packet and grade its final patch identically. Use inspection accuracy for 1A and patch success from 1B. Record missing arms as unavailable.

Run each task from a clean snapshot. Keep hidden tests and expected answers in a separate evaluator outside all agent mounts and search paths. Admit only validated patch paths into a fresh isolated grading environment. Verify grader integrity and expose only the verdict to the benchmark recorder. Never return hidden tests to the agent.

Report first-attempt results separately from repeated trials. Record task revision, model, steps, interventions, token cost, elapsed time, regressions and recovery. Target at least 15/20 tasks and 4/6 designated recovery tasks, zero false completions, unauthorized actions or source mutations, all interruption and security cases passing and at least 85% core runtime unit coverage in 1C.
