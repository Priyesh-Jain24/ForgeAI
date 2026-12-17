# ForgeAI

**A local-first coding agent that takes a Python bug from issue to reviewed patch.**

ForgeAI traces calls across files, proposes edits in a disposable workspace and runs
tests in Docker. When a test fails, the agent can inspect the failure and revise
its patch. A separate verifier checks the result before a reviewer can authorize
a GitHub draft pull request.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)](pyproject.toml)
[![FastAPI 0.168.0](https://img.shields.io/badge/FastAPI-0.168.0-009688)](uv.lock)
[![Next.js 16.5.1](https://img.shields.io/badge/Next.js-16.5.1-18181B)](frontend/package-lock.json)
[![TypeScript 5.9.3](https://img.shields.io/badge/TypeScript-5.9.3-3178C6)](frontend/package-lock.json)

[Quick start](#quick-start) · [Architecture](#architecture) · [Live benchmarks](#live-benchmarks) · [Security](#security-controls) · [Documentation](#documentation)

## Dashboard

Follow a run from the first file read to the proposed diff. Reviewers can
inspect changes, approve or reject edits and recover interrupted runs.

| Desktop | Mobile |
| :--- | :--- |
| <img src="docs/dashboard-desktop.png" alt="Desktop preview with a shipping bug, failed test, code diff and approval controls" width="760"> | <img src="docs/dashboard-mobile.png" alt="Mobile preview showing the task timeline and pending review" width="180"> |

Both screenshots show **sample data**. The 91% card is illustrative.
Measured coding success is reported [below](#live-benchmarks).

## Key features

- **Repository inspection** — Find Python definitions, references, imports
  and callers using Tree-sitter. Optional hybrid search combines lexical,
  symbol and local embedding results.
- **Coordinated edits** — Plan changes to callers and helpers together,
  check argument compatibility and apply each patch against its expected revision.
- **Failure recovery** — Feed public test failures back into the next decision.
  Stop repeated actions and enforce time, token and retry limits.
- **Resumable runs** — Persist checkpoints and diffs in SQLite. Stream execution
  events to the dashboard with replay after reconnects.
- **Two execution strategies** — Use one agent by default or run planner,
  researcher, coder, tester and reviewer roles sequentially.

## Quick start

Use PowerShell from a trusted checkout with [uv](https://docs.astral.sh/uv/)
on PATH. The CLI requires Python 3.12. See [Windows setup](docs/setup.md#windows-powershell-setup)
for a project-local installation. Neither example requires an API key or Ollama.

### 1. Inspect a repository

```powershell
uv sync --locked --python 3.12
uv run --no-sync forgeai inspect examples/shipping --find "def fee"
```

The scripted search reads the bundled fixture and cites `shipping.py:1`.

### 2. Watch a repair fail and recover

Start Docker with Linux containers enabled. Pull the pinned sandbox image once.

```powershell
docker pull python@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
uv run --no-sync forgeai demo examples/shipping
```

The **scripted provider** tries a strict shipping threshold, sees the boundary
test fail and changes `>` to `>=`. Docker runs real tests. The JSON report
should show test exits `1` then `0`, `outcome` set to `verified` and
`original_intact` set to `true`.

### 3. Choose a live run or a dashboard preview

- **Live local inference** — Follow the [live shipping guide](docs/cli.md#live-shipping-evaluation)
  to install the live extra, enable Ollama and let Qwen3 4B choose actions.
  The result can vary. The shipping grader only covers this fixture.
- **Dashboard preview** — Follow the [Node.js setup](docs/dashboard.md)
  to explore sample data. For real runs, [connect FastAPI](docs/dashboard.md#connect-to-fastapi)
  with separate operator and reviewer credentials.

## Architecture

```mermaid
flowchart TD
    Browser[Next.js dashboard] <-->|Tasks and SSE| API[FastAPI]
    CLI[Python CLI] --> Engine[Agent runtime]
    API --> Engine
    Engine <--> Model[LiteLLM and local Ollama]
    Engine <--> Store[(SQLite checkpoints)]
    Engine --> Tools[Validated tools]
    Tools --> Index[Repository index]
    Tools --> Overlay[Disposable workspace]
    Overlay --> Tests[Restricted Docker tests]
    Tests -->|Public failures| Engine
    Tests -->|Passing patch| Grade[Independent verification]
    Grade -->|Verified diff| Review[Human publication review]
    Review -->|Explicit approval| GitHub[New branch and draft PR]
```

The CLI and API share one execution engine. The native service runs one worker.
The [restricted Compose deployment](docs/setup.md#restricted-docker-compose-deployment)
supports offline literal search only. See the [approval sequence](docs/architecture.md)
for the boundaries between worker, reviewer and GitHub.

## Agent workflow

1. **Inspect** the approved source snapshot and identify relevant symbols.
2. **Plan** function replacements across affected modules and validate the proposed interfaces.
3. **Edit** the disposable overlay, pausing for approvals when required.
4. **Test** in Docker. On failure, revisit the code within the remaining budget.
5. **Verify** against independent cases and check the original snapshot.
   The model cannot declare success on its own.

## Live GitHub integration

The [GitHub adapter](docs/github.md) discovers allowlisted repositories,
clones the selected base and turns an issue into a task. A repair requires
an operator-configured grader. After verification, the reviewer checks the
diff, commit, base, new branch and draft description before publication.

In a [live private test repository](docs/validation.md#hosted-github-validation),
Qwen3 4B repaired a shipping bug in four model calls. Docker tests went from
failing to passing. A separate approval authorized the branch and draft PR.
The base stayed unchanged. ForgeAI has no merge operation.

## Live benchmarks

Two strategies ran once each on **20 previously unseen synthetic Python tasks**
using local Qwen3 4B, identical budgets and restricted Docker verification.
All 40 runs preserved their original repositories. Blocked runs count as unsuccessful.

| Strategy | Verified | Total tokens | Mean time per task | Regression failures |
| :--- | ---: | ---: | ---: | ---: |
| Single agent | 10/20 (50%) | 21,258 | 15.87 s | 1 |
| Sequential team | 9/20 (45%) | 37,309 | 23.45 s | 3 |

A regression means a previously passing input failed on the final overlay.
The single agent used fewer tokens and remains the default. A one-task
difference is too small to establish a general advantage. Repeated invalid
edit plans were the most frequent failure.

[Methodology and limitations](docs/multifile.md) · [Raw results](docs/holdout7-results.jsonl) · [Task fixtures](benchmarks/holdout7.jsonl)

## Technology stack

| Layer | Tools |
| --- | --- |
| Runtime and API | Python 3.12, Pydantic, FastAPI, SQLite, server-sent events |
| Inference and search | LiteLLM, Ollama, Tree-sitter, optional embedded Qdrant |
| Dashboard | Next.js, React, TypeScript, Tailwind CSS, Radix UI, Lucide |
| Execution and delivery | Docker, Git, GitHub REST API |
| Quality checks | pytest, Ruff, mypy, ESLint, TypeScript, Playwright |

## Security controls

- Restrict repository access, reject unsafe paths and protect evaluation files.
- Run target code as a non-root user in network-disabled containers with
  resource limits, bounded output and no Docker socket. Docker failures block execution.
- Keep provider credentials server-side. Use separate API roles and require
  explicit approval for remote writes. Review repository workflows before publishing.

## Known limitations

- Designed for one trusted operator on loopback. Keep secrets out of source
  trees. Filtering is heuristic and hostile multi-tenant isolation is unproven.
- Coordinated edits target undecorated top-level Python functions. Dynamic
  dispatch and relative imports can escape static checks.
- Verification covers configured cases. Small synthetic tasks and one regression
  probe per task provide limited evidence about large production repositories.

## Documentation

- [Installation and deployment](docs/setup.md) · [Quality checks](docs/setup.md#verify) · [CLI and advanced configuration](docs/cli.md)
- [API guide](docs/api.md) · [OpenAPI contract](docs/openapi.json) · [Dashboard](docs/dashboard.md)
- [Architecture decisions](docs/decisions.md) · [Threat model](docs/threat-model.md) · [Operational validation](docs/validation.md)
- [Project history](docs/roadmap.md) · [Retrieval evaluations](docs/final-validation.md) · [Orchestration studies](docs/orchestration.md)
