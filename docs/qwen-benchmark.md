# ForgeAI Phase 1C local model benchmark

**Recommend Qwen3 4B for autonomous fixes on this machine.** It verified all nine runs and used 49.3% fewer tokens. Use Qwen2.5 3B when memory or turnaround dominates. No existing default was changed.

| Metric | Qwen2.5 3B | Qwen3 4B |
|---|---:|---:|
| Verified | 6/9 (66.7%) | 9/9 (100%) |
| Shipping fee threshold | 0/3 | 3/3 |
| Minimum carton count | 3/3 | 3/3 |
| Longest consecutive delay | 3/3 | 3/3 |
| Input / output tokens | 64,405 / 2,934 | 32,380 / 1,739 |
| Total tokens | 67,339 | 34,119 |
| Inference calls | 77 | 46 |
| Median trial seconds | 10.27 | 13.05 |
| Mean trial seconds | 11.70 | 15.81 |
| Ollama model allocation (MiB) | 2,063 | 3,371 |
| VRAM portion (MiB) | 2,063 | 2,236 |
| Largest sampled runner working set (MiB) | 795 | 1,809 |
| Schema-valid tool requests | 71/71 | 37/37 |
| Successful patch applications | 9/23 | 9/9 |

All three blocked trials came from Qwen2.5 on shipping. It modified the docstring, left the flat fee unconditional, failed the rerun and repeatedly attempted edits without a unique match. The loop guard stopped each trial. Another three patch misses occurred during successful tracking trials. Schema validity measures conformance to the active tool and field constraints, excluding terminal decisions. It does not establish that the requested source substring exists or that the implementation is correct.

## Controls and interpretation

- Local Ollama with Q4_K_M weights on an i5-12450HX and RTX 2050 with 4 GiB VRAM. No cloud inference or API fees. Both models used LiteLLM with thinking disabled, temperature 0 and a 4,096-token context.
- Each trial started with the same per-task source packet, objective, system prompt, history-dependent tool schema rules and clean overlay. Tool availability changes with the observed history. All original integrity checks passed.
- Per trial limits were 20 decisions, 50,000 combined tokens, 256 output tokens per request, three retries, 240 seconds overall and 45 seconds per Docker execution.
- Each fixture failed its baseline public suite in Docker. Verification required three passing public tests and six matching independent outputs from a fresh restricted container. Private expected outputs stayed in the host grader.
- Task order rotated each round. Model order was AB, BA, AB. Trial wall time includes model decisions, SQLite journaling and Docker grading, excluding explicit model preload. System load and cache effects remain possible. Ollama allocation was sampled after each trial. The Windows llama-server working set was sampled about every 500 ms during runs. These metrics overlap and should not be added.
- This is a small repeated-measures test on three Python defects. The models shared success on two tasks. The entire observed success gap came from one task. Temperature-zero repeats mainly test consistency, and they provide limited evidence about other repositories or languages.

[Trial summary CSV](qwen-results.csv) · [Detailed JSON Lines](qwen-trials.jsonl) · [Benchmark runner](../src/forgeai/benchmark.py)

To repeat after authorizing local inference, install both exact tags and the project's live extra, prepare the pinned Docker image, set FORGEAI_LIVE_ENABLED to 1 and run the following in the trusted project root with a new output path. The runner captures Ollama allocation directly. The extra Windows working-set samples in this report were collected by an external PowerShell monitor.

```powershell
.\.venv\Scripts\python.exe -m forgeai.benchmark --approved-local-output docs/repeat.jsonl
```
