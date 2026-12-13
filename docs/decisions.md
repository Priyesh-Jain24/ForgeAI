# Approved architectural decisions

| ID | Choice and reason | Consequence |
| --- | --- | --- |
| 01 | Python 3.12, uv and a src layout for isolated installs | Test the installed command and lock development dependencies. |
| 02 | Start with one custom loop in a modular monolith | Delay frameworks, worker queues and unused interfaces until the loop is measurable. |
| 03 | Pydantic decisions and LiteLLM behind a small provider boundary in 1A | Validate every response. Scripted providers test control flow offline. |
| 04 | Read-only inspection first, then disposable Docker execution | No host fallback when isolation fails. Export a patch for review. |
| 05 | SQLite checkpoints in 1C | Defer PostgreSQL until shared runs require it. Keep events replayable. |
| 06 | CLI and lexical search first | Add semantic retrieval and a web UI only after baseline measurements. |
| 07 | Independent grading and human control of consequential writes | Keep private tests outside the agent's reach and approvals bound to a specific diff. |
| 08 | Cloud inference optional for live evaluation | Require explicit disclosure authorization and a cost ceiling. Keep local checks credential-free. |
| 09 | Qwen3 4B as the default after the [local comparison](qwen-benchmark.md) | Preserve explicit model selection through `--model` and `FORGEAI_MODEL`. |
