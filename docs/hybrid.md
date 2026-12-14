# Phase 2B local evaluation · 14 December 2026

## Method

Twelve behavior descriptions were set aside before scoring, six each from
Flask 3.1.1 (`7fff56f5172c48b6f3aedf17ee14ef5c2533dfd1`) and Requests 2.32.4
(`021dc729f0b71a3030cefdbec7fb57a0e80a6cfd`). Neither checkout was used
in Phase 2A. Only filtered Python under each src directory was read.
No target code ran. These public projects could occur in model training data.

The [evaluator](../src/forgeai/hybrid_eval.py) keeps target files and lines
outside the two snapshots. Python AST identifies the function name at each
expected location. A live success requires the name, exact path and def line,
and the normal runtime check for a nonempty line actually read. Each task
has one target, so top-one accuracy equals Recall@1. A miss is null in the
[first run](hybrid-first.jsonl). One paired trial per task gives limited
evidence. This measures localization, not bug fixes or passing tests.

## Retrieval

| Ranking | Recall@1 | Recall@3 | Recall@5 | Mean query ms |
|---|---:|---:|---:|---:|
| Phase 2A find_symbol votes | 3/12 | 4/12 | 5/12 | 0.86 |
| BM25 and symbol fusion | 5/12 | 7/12 | 8/12 | 2.85 |
| Hybrid with MiniLM | 6/12 | 9/12 | 9/12 | 75.52 |

The original symbol tool expects identifiers. To adapt behavior descriptions,
each distinct word longer than two characters votes via the tool's existing
top ten results. This baseline has no natural-language ranking of its own.
The stronger sparse comparison isolates the incremental value of embeddings.
MiniLM added one top-five hit for about 73 ms extra per query. Hybrid
missed cookie expiration, autoescaping and cookie jar creation.
Timings exclude snapshot parsing and index construction. Hybrid includes
context formatting and, conservatively, timing for sparse fusion.

## Open-ended Qwen3 4B comparison

| Arm | Verified | Calls | Input / output tokens | Mean agent seconds |
|---|---:|---:|---:|---:|
| Existing indexed tools | 0/12 | 53 | 14,307 / 1,050 | 6.30 |
| Same tools plus hybrid packet | 0/12 | 61 | 38,111 / 1,235 | 6.79 |

Both arms used the same task instructions, temperature zero, reasoning
disabled, 4096 context, 10 decisions and 16,000 token cap. Order alternated.
All trials ended without accepted completion. The first run did not log
individual actions or distinguish refusal from stalls. Providing candidates
alone did not establish an autonomous gain. Agent timings exclude retrieval
and managed preload but include first-use adapter startup. A concurrent
Docker check during late trials introduced memory pressure and possible
latency bias. The Docker recovery test hit its budget and passed unchanged
in the subsequent standalone suite.

## Resources and limits

- 23 Flask and 15 Requests files produced 852 and 357 chunks respectively.
  Cold vector builds took 29.14 and 10.41 seconds. Reopening and rebuilding
  sparse state took 103 and 99 ms, with zero new embeddings.
  Including queries, MiniLM processed 1,159 inputs and 137,180 reported
  tokens. Ollama reported 47 MiB allocated and zero VRAM for MiniLM,
  3,371 MiB including 2,236 MiB VRAM for Qwen. API fees were zero.
- Windows process peak counters in the first JSONL were unavailable.
  Separate Get-Process samples recorded peaks so far of 108 MiB during
  model transition and 341 MiB during generation. Free physical memory
  fell to 218 MiB during concurrent checks. Run inference and Docker
  sequentially on this laptop. Model allocations are not total process RSS.
- Tree-sitter scope boundaries separate module, class and nested function
  regions. Long regions split near 640 characters. MiniLM may truncate.
  Up to 5,000 chunks, batch size 16, CPU embeddings and 30-second model
  residency. Embedded Qdrant scans local vectors and holds them in RAM.
  Choose a smaller subtree for larger projects.
- Repository-specific stores persist vector values and opaque IDs derived
  from model digest, path and document. Identical input in a file shares
  a point. Current snapshot metadata supplies locations. Stale IDs are
  removed and missing batches repaired on refresh. Search never opens a
  path from Qdrant. The cache is trusted local state, not encrypted.
- Reciprocal rank fusion uses 1/(60 + rank) per distinct definition in each
  channel, up to 40 per list. Five candidates compete for the JSON allowance.
  The embedding query uses the task text. The evaluator separates the
  behavior description from shared answer-format instructions.

## Candidate-guided follow-up

[Redacted traces](hybrid-guided.jsonl) record action types and one-based
packet positions for reads and citations. No raw answers or source are logged.
Same snapshots, tasks, order, user instructions, local model, settings,
grading and 10-decision / 16,000-token trial ceilings as above. The intervention
changed the system prompt and action schema and supplied candidates to both
arms. The indexed arm used symbol votes. Both received up to five candidates
within 1,200 bytes. Caches were warm and Docker checks ran separately.
These are repeated tasks, not a fresh holdout. Neither aggregate cap bound a trial.

| Guided arm | Verified | Target present | Wrong selection with target present | Input / output | Mean agent seconds |
|---|---:|---:|---:|---:|---:|
| Indexed | 3/12 | 5/12 | 2 | 12,178 / 822 | 4.68 |
| Hybrid | 5/12 | 9/12 | 4 | 12,882 / 830 | 4.17 |

Retrieval ranks matched the first run. No top-five target was lost in
packing. Mean packet sizes were 1,011 and 1,134 bytes respectively.
Hybrid missed the same three targets. For logging, session transactions,
streamed lines and HTTP errors, Qwen selected ranks 3, 1, 1 and 3 when
the correct ranks were 1, 3, 2 and 2. Indexed missed seven and chose
incorrectly on inline template streaming and blueprint enumeration.

All 24 trials read once and completed citing that selection. None declined,
stalled or exhausted a budget. The schema only offered completion or refusal
after a successful read. All eight verified answers selected rank one.
Always taking rank one would have located 3 indexed and 6 hybrid targets.
This is a retrieval comparison, not a verified answer score. Read evidence
alone did not establish relevance. The small sample cannot isolate model
ability from prompt, ordering and schema effects.

Qwen consumed 26,712 tokens across 48 calls, down from 54,703. Twelve CPU
MiniLM queries added 151 tokens. No documents were re-embedded. Mean indexed
and hybrid retrieval took 0.91 and 116.54 ms, including the first 714 ms
MiniLM query. First indexed generation included adapter startup. Python
peaked at 339 MiB, minimum sampled free RAM was 758 MiB. Qwen reported
3,371 MiB including 2,236 MiB VRAM. API cost was zero. All 82 tests,
including Docker, passed along with Ruff, mypy, lock and dependency checks.

Keep hybrid opt-in. Before further architecture changes, seek explicit
disclosure and cost approval for one stronger cloud model on these same
24 public candidate packets. Freeze ordering, prompts, schema, read limits,
budgets and grader. Compare correct selections conditional on target presence,
wrong completions, refusals, cost and latency. Keep the grader local.
Even perfect selection caps hybrid at 75% on this set. No cloud run occurred.

## Reproduction

Place the pinned checkouts under ignored `.tools/flask-repo` and
`.tools/requests-repo`. From the trusted ForgeAI root, after approval and
with the live environment enabled as in the README, run
`.\.venv\Scripts\python.exe -m forgeai.hybrid_eval`. Use a fresh trusted
working directory for cold timings. The optional `--locate` comparison
requires unchanged warm caches. Do not run concurrent tests or other inference.
