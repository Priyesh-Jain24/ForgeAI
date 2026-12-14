# Phase 3A live API validation · 14 December 2026

**Passed with one coding retry.** The backend under test was `a9ca528`.
The [45 recorded events](api-live-events.jsonl) are from the authenticated
history endpoint, with relative times and outcome labels replacing run IDs.
Each label identifies one run. The validation used real HTTP over loopback,
Uvicorn, the FastAPI factory, local Ollama Qwen3 4B and the pinned Linux
Docker image. No mock decisions, prewritten patch or cloud calls were used.

| Task | Outcome | Wall seconds | Recorded input / output tokens |
|---|---|---:|---:|
| Shipping repair, first submission | Docker deadline, budget-exceeded | 33.81 | 738 / 30 |
| Shipping repair, same prompt and limits | Verified | 49.60 | 3,549 / 117 |
| Inspection interrupted and recovered | Completed | 25.65 | 681 / 108 |
| Inspection cancelled while active | Cancelled | 9.06 | 155 / 18 |

Recorded usage was 5,396 tokens, with zero API fees. Two outstanding
requests at interruption and cancellation have unknown actual usage.
The recovery budget reserved 4,352 tokens for the interrupted request.
The cancelled checkpoint recorded only its first response. Recorded totals
exclude unobserved usage. The successful repair time includes review and
server restart. This small exercise cannot establish a general success rate.

## Procedure and observations

Use the [API guide](api.md) with a private fresh API database, live extra,
local inference enabled and distinct ephemeral operator and reviewer tokens.
Use a separate server process for crash testing, never the operator's ongoing
session. Preload Qwen3 4B with 4,096 context slots. Run serially.
Coding limits were 90 active seconds, 15 seconds per container, 24 steps,
three failure retries, 20 provider requests and 50,000 tokens per run.
Inspection used 120 seconds, ten decisions and 25,000 tokens per run.
No timeout, network, filesystem or verification policy was relaxed.

1. POST `fix-shipping` on `shipping`. The instruction was
   > Fix fee in shipping.py so orders at or above the free shipping threshold cost zero and smaller orders pay the existing flat fee. Read the code and reproduce the failure before editing. Make a minimal exact replacement of the faulty return statement using one Python conditional expression. Run tests to verify.

2. Follow the queued response via SSE. The first run spent 15.31 seconds
   between test start and termination. It did not claim success or edit the
   checkout. On fresh submission Qwen read the source, reproduced a test
   failure (exit 1), read again and proposed changing the return statement
   to `return 0 if total >= 50 else 5`.
3. Operator attempts to read or approve the proposal returned 403. A stale
   fingerprint and a recovery attempt during review returned 409. The
   validation agent inspected the proposal and used the reviewer credential
   to approve that fingerprint after a process restart. The request was
   confined to the disposable overlay. Replay returned 409. SSE resumed
   after event 11. The run applied the patch, passed public tests (exit 0),
   entered independent verification and finished verified. Both original
   fixture files matched their SHA-256 hashes throughout the checks.
4. POST `inspect` on the same alias with the following prompt
   > Find the exact declaration of fee in shipping.py. Read the definition and return its exact declaration and citation.

   After the first symbol lookup, terminate only the validation server
   during the next decision (event 5). A fresh server on the same database
   reported interrupted. POST recovery on the same ID, then reconnect
   with Last-Event-ID 5. Events 6–12 followed without gaps. The persisted
   lookup was followed by a read and completion at `shipping.py:1`.
5. Submit a separate live inspection. During the second decision, confirm
   running state and cancel. Event 6 ended the stream. Status remained
   cancelled after three seconds. Repeated cancellation and recovery both
   returned 409. This checks cooperative cancellation, not a guarantee that
   Ollama stops computing immediately.
6. Release Qwen3 and run the full [quality suite](../README.md) with Docker
   enabled. All 98 tests passed in 36.11 seconds. Ruff lint and formatting,
   strict mypy, lock consistency, dependency compatibility and Git whitespace
   checks passed. No ForgeAI containers or loaded Ollama models remained.

The live crash and cancellation exercises covered inspection. Coding was
restarted at review. Automated tests separately exercise interrupted coding.
Keep the shipping-only grading restriction and investigate cold Docker
startup latency before assuming reliable first-attempt performance.
