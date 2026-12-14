# Groq Free comparison · 14 December 2026

[Task results](groq-paired.jsonl) in the order of the [original guided benchmark](hybrid.md).
GPT-OSS 120B verified 8/12 versus Qwen3 4B's 5/12. It retained all five
Qwen successes and added logger creation, test session transactions and
streamed response lines. Among the nine packets containing the target,
the models verified 8/9 and 5/9 respectively. This is a small repeated
localization set. It cannot establish general coding performance.

| Outcome | GPT-OSS 120B | Qwen3 4B |
|---|---:|---:|
| Verified | 8 | 5 |
| Incorrect completion | 1 | 7 |
| Declined | 1 | 0 |
| Provider JSON validation failure | 2 | 0 |

The session expiration answer was wrong. The model declined autoescaping.
Groq rejected generated JSON for cookie jar creation and HTTP status errors.
Only the HTTP status target was present among those four failures.

## Controls and caveats

The prior Qwen run provided the baseline. The same pinned, filtered sources,
MiniLM digest, cached vectors and ranking code regenerated the candidate packets.
All twelve matched prior byte counts, candidate counts and target ranks.
Historical hashes were unavailable for bytewise confirmation. New SHA-256
hashes are in the results. ForgeAI supplied the same prompts and normal
read-history updates. The grader stayed local and required the short name
and exact read citation. No production changes.

The console showed Free and no recorded monthly usage before starting.
One metadata GET verified access. Of 23 inference attempts, 20 returned
usage. One initial schema rejection required adapting the wire format.
The remaining two HTTP 400 errors counted as task failures without retry.
No rate-limit responses or paid upgrades occurred. The run used 13,401
reported input and 2,035 output tokens. The budget reserved another 15,000
for rejected requests with unknown usage, totaling 30,436 against 50,000.
No error response bodies, credentials or private reasoning are included.

Groq rejected the original oneOf schema. The adapter used strict enumerated
fields, projected the chosen action locally and checked the original allowed
combinations. Groq used low reasoning effort, Qwen disabled thinking.
Both used temperature zero, 256 output tokens per decision and a 16,000-token
task ceiling. The cloud runner restricted each task to one read and one
terminal decision within the global cap. Qwen had ten decisions available
and actually used two on each task. These differences limit causal claims.

For the ten tasks with complete telemetry, Groq reported 15,436 tokens
and averaged 1.51 seconds of HTTP time per task. Qwen used 11,472 tokens
and averaged 4.22 seconds of agent time on that subset. Timings exclude
retrieval and cloud pacing. The full Qwen baseline used 13,712 tokens
and averaged 4.17 seconds. Null values denote missing telemetry.
Keep Qwen3 4B as default and hybrid retrieval opt-in.
