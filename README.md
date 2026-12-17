# ForgeAI

A local-first coding agent that inspects Python repositories, plans
coordinated edits, runs tests in restricted Docker containers and checks
results against independent examples. A reviewer can approve individual
edits and separately authorize a GitHub draft pull request.

[Architecture](docs/architecture.md) · [Dashboard](docs/dashboard.md) ·
[Benchmarks](docs/multifile.md) · [Security boundaries](docs/threat-model.md)

![ForgeAI preview showing a failed test, shipping fix and approval controls](docs/dashboard-desktop.png)

*Preview data, including the 91% card, is illustrative.*
[Mobile screenshot](docs/dashboard-mobile.png)

## Try it without credentials

Use PowerShell in the trusted checkout with uv and Python 3.12.
For project-local uv, follow [Windows setup](#windows-powershell-setup)
instead and start with the inspection command.

```powershell
uv sync --locked --python 3.12
.\.venv\Scripts\forgeai.exe inspect examples/shipping --find "def fee"
```

Expect a citation to shipping.py line 1. For the repair demo start
Docker in Linux mode, then run

```powershell
docker pull python@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
.\.venv\Scripts\forgeai.exe demo examples/shipping
```

The scripted provider first tries the wrong boundary. Look for test
exit codes 1 then 0, independent verification, a verified outcome and
an intact original. Docker executes real tests. Neither demo uses a model.
For the UI alone, follow the [preview instructions](docs/dashboard.md).

## How well does it work?

On 20 previously unseen synthetic Python tasks, each strategy ran once
per task with local Qwen3 4B. Blocked runs count against success.

| Strategy | Verified | Total tokens | Mean time | Regressions |
| --- | ---: | ---: | ---: | ---: |
| Single agent | 10/20 | 21,258 | 15.87 s | 1 |
| Sequential team | 9/20 | 37,309 | 23.45 s | 3 |

The single agent remains the default. Repeated invalid plans were the
largest failure category. These small tasks cannot establish reliability
on large projects. Coordinated edits cover undecorated top-level functions.
Dynamic calls and relative imports can escape static checks. Review every
patch. See the [protocol and raw evidence](docs/multifile.md) and
[V1 validation](docs/validation.md).

## Start here

ForgeAI is for one trusted operator. Keep both services on loopback. Use
the native setup for coding, Docker verification, local models and GitHub.
The restricted Compose deployment below supports offline literal search.

1. Install Git, Python 3.12 via uv, Node 22, Ollama for local models and Docker with Linux containers.
   Use the [Windows setup](#windows-powershell-setup) if uv is not on PATH.
   For local uv, replace the first command with `& $uv sync --locked --extra live`.
   Run the following from the trusted project root before loading credentials.

```powershell
uv sync --locked --extra live
docker pull python@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
ollama pull qwen3:4b
Push-Location frontend
npm.cmd ci --ignore-scripts
npm.cmd run build
Pop-Location
```

2. Follow [Start a development session](docs/api.md#start-a-development-session)
   in PowerShell. Set `FORGEAI_LIVE_ENABLED` to `1` before launching the API
   for local inference. Leave it off for offline work. Never pass a provider
   credential to the frontend. Use separate server environments for GitHub.
3. Start the [dashboard](docs/dashboard.md) with `npm.cmd --prefix frontend start`.
   Open [ForgeAI](http://127.0.0.1:3000). Search for `def fee` in shipping.
   For coding, select a strategy and enable the reviewer session only on
   a trusted machine. Review each edit. A separate approval publishes a
   GitHub draft. No automatic merge is available.
4. Use [the authenticated health check](docs/validation.md) and
   [architecture diagrams](docs/architecture.md) when diagnosing failures.
   See [the comparison](docs/validation.md#multi-file-evaluation) before choosing
   [sequential orchestration](docs/orchestration.md).

## Restricted Docker Compose deployment

Use Docker Compose v2.30+ with file-backed secrets. Run in a fresh
PowerShell session after installing Python dependencies. Use a secret
manager for durable credentials. The commands generate temporary tokens.

```powershell
.\.venv\Scripts\python.exe -I tools/create_compose_secrets.py
docker compose config --quiet
docker compose up --build --wait
docker compose ps
# When finished
docker compose down
```

Open port 3000 on 127.0.0.1. Only the operator credential reaches Next.
The internal API has no Docker socket, external network or live inference.
Its journal persists in a private volume. Keep this stack off public
networks. Use the native deployment for the full workflow.

## Local API

Use the [GitHub workflow](docs/github.md) for graded issue repairs and
reviewer-approved draft PRs. Coding tasks can opt into five sequential roles.

After Python setup, follow the [backend guide](docs/api.md) to configure
two bearer credentials and launch a single loopback worker. The
[OpenAPI 3.1 contract](docs/openapi.json) covers tasks, runs, recovery,
human review, model selection and resumable server-sent events.
Offline literal search and scripted Docker recovery need no model.
See [Phase 3A live validation](docs/api-live-validation.md) for the Qwen3
repair, Docker timeout, review checks, cancellation and interrupted-run recovery.

## Local hybrid inspection

The [final Phase 2B validation](docs/final-validation.md) measured verified
selection on 24 shuffled tasks. Deterministic ranking scored 14/24, local
Qwen3 scored 11/24 and Groq GPT-OSS scored 23/24. Cloud comparison required
separate approval. These scores cover definition selection only.

See the [refinement results](docs/retrieval-refinement.md) for the 24-task
holdout, guided selection schema and limitations. Hybrid remains opt-in.

Use a trusted ForgeAI working directory outside the target, the locked live
extra and an already running loopback Ollama with `all-minilm:latest` and
`qwen3:4b` installed. After authorizing local inference, run

```powershell
$env:FORGEAI_LIVE_ENABLED='1'
.\.venv\Scripts\forgeai.exe inspect path/to/src --hybrid --task "Build the standard user agent header" --locate --context-tokens 1200 --allow-disclosure
```

`--locate` asks the model to select and read one retrieved definition before
citing it. Omit it for open-ended indexed inspection with retrieved context.
Keep `--indexed` alone for the original workflow without embeddings.
The context limit (1–2048) bounds the added JSON in UTF-8 bytes as a conservative
Qwen token allowance. It excludes task text, history and generation.
The embedded Qdrant cache lives under `.forgeai/vectors` in the trusted
working directory. Keep this private and out of source control. Use one
process per repository. See [measurements and constraints](docs/hybrid.md).

## Reliability controls

See the [reliability report](docs/reliability.md) for both inspection rounds,
coding trials, control failures and remaining limitations.

Inspection allows eight exploratory actions within ten decisions. Repeated
requests receive feedback without dispatch. Exact-declaration requests can
select unread locations reported by search and then submit an answer based
on the source they read. A search hit alone is never a valid citation.

Coding runs count exploratory calls separately from test and edit actions.
The limits are six per revision and twelve per run. The duplicate check
includes the current diff, so edits permit fresh inspection and testing.
After a stall, the loop can redirect to the most recent test evidence, ask for
a different action or submit a passing revision to independent verification.
No duplicate or timeout can mark a task verified by itself.

For an approved local inspection or coding run, append `--manage-resources`
to the command when ForgeAI may preload and unload the selected Qwen model.
This assumes exclusive use of that model. Managed coding checks for Linux
Docker first. On Windows it requests model release when free physical RAM
falls below 512 MiB before a container run. The model may have to reload
on the next decision. The context manager requests release on normal and
exceptional exits. Hard process termination may bypass cleanup.
Docker limits are unchanged. No host execution fallback is available.

## Phase 2A Python repository intelligence

Qwen3 4B is the default local model. Override with `--model` or `FORGEAI_MODEL`
in that order. The following commands are offline and require no model.

```powershell
.\.venv\Scripts\forgeai.exe index src
.\.venv\Scripts\forgeai.exe index src find_symbol Workspace.edit
.\.venv\Scripts\forgeai.exe index src find_references Workspace
.\.venv\Scripts\forgeai.exe index src imports forgeai/coding.py
.\.venv\Scripts\forgeai.exe index src dependencies forgeai/coding.py
.\.venv\Scripts\forgeai.exe index src dependents forgeai/workspace.py
```

After explicit local evaluation approval and live setup, use
`forgeai inspect PATH --indexed --task "Locate class X and cite its declaration" --allow-disclosure`.
The agent must read a nonempty line before citing it. A citation alone cannot
verify the answer. Coding tools index the in-memory overlay and invalidate it
after edits. The existing Docker workspace and approval rules still apply.

The read-only `index` command and `--indexed` mode allow up to 30,000 entries,
5,000 Python files, 256 KiB per file and 32 MiB total. They share the link,
hidden-path and sensitive-file filters. Use a static tree without credentials.
The original small workspace limits remain in effect for edits.
The SQLite cache at `.forgeai/index.sqlite3` contains file paths, hashes, symbol
and identifier names, import metadata and line numbers. Protect it as private.
Each refresh rescans and hashes eligible source, reparses changed files,
removes stale records and rebuilds direct import edges.

Tree-sitter extracts classes, functions and qualified nested definitions.
References are identifier occurrences including declarations. Imports are
resolved statically for ordinary Python packages and src layouts. Dynamic
imports, runtime dispatch and type-aware reference resolution are outside this phase.

## Phase 1C runtime

Run from the trusted project root with the fixture in a separate subdirectory.
Coding commands record checkpoints and ordered audit metadata in
`.forgeai/history.sqlite3`. This ignored file contains plaintext source excerpts,
patches and test output. Protect it like the source tree. The audit view exposes
hashes, counters and outcomes. Keep grading assets outside the target.

```powershell
.\.venv\Scripts\forgeai.exe demo examples/shipping --review-edits
.\.venv\Scripts\forgeai.exe history
.\.venv\Scripts\forgeai.exe history RUN_ID
.\.venv\Scripts\forgeai.exe demo examples/shipping --review-edits --resume RUN_ID --approve FINGERPRINT
```

Review the JSON proposal before using its fingerprint. Use `--reject` to refuse.
New files always need approval. With `--review-edits`, each patch also pauses.
Approval expires in one hour, binds the run, source snapshot, revision and exact
change, and permits only a disposable edit. No approval grants host writes,
network access or changes to tests. Approval waiting pauses the time budget.

After interruption, repeat the same coding command and options with `--resume RUN_ID`.
Resume only after the previous process has exited. Source and configuration must
match. Completed changes are reconstructed and checked against the stored overlay.
Interrupted tests count against retries. Unreported local inference reserves
4,352 tokens and one request. Uncertain cloud calls block recovery. Ordinary
downtime counts toward the deadline. Terminal runs cannot be resumed.
Late model answers are discarded. A provider may still finish an in-flight call.

### Local comparison

With explicit permission for three local trials, use the live setup below and
append `--compare` to the shipping command. Local Qwen3 4B and Qwen2.5 3B are eligible.
All arms get identical initial source and task text. A single response proposes
one exact replacement. The tool-enabled arm can inspect and run baseline tests
before its first edit. Both are graded immediately after editing. The correcting
arm can revise after failures. The evaluator checks each candidate in fresh
containers and compares independent outputs on the host after public success.

The [recorded comparison](docs/local-comparison.json) covers one task and one
trial per arm. Timing includes model startup and sequential cache effects.

## Live shipping evaluation

Install the live extra with `& $uv sync --locked --extra live`, prepare Docker as below
and start a local Ollama server with the chosen model already installed. Only run
after approval to share the fixture, edits and bounded tool results with the provider.
Variables are read from the process environment. No .env file is required.

```powershell
$env:FORGEAI_LIVE_ENABLED="1"
$env:FORGEAI_MODEL="ollama_chat/qwen3:4b"
.\.venv\Scripts\forgeai.exe fix-shipping examples/shipping --allow-disclosure
```

The live callback selects each action independently of the scripted demo. The grader
is specific to the shipping fixture. The JSON report includes actions, a patch,
verification and provider usage. Incomplete usage excludes unreported requests.
Defaults per run are 20 decisions, 50,000 combined tokens, 256 output tokens per
decision, three test retries, zero provider retries and 240 seconds. Live Docker
calls have a 45-second ceiling. See the [verified local trial](docs/live-shipping.json).
The local JSON schema limits repeated reads, requires baseline evidence before
patching and offers review or submission after public tests pass. The runtime
checks elapsed time between calls and passes the remaining deadline to each tool.

For separately approved cloud use, pass `--model openai/MODEL` or
`--model anthropic/MODEL` and supply OPENAI_API_KEY or ANTHROPIC_API_KEY externally.
Set both `--max-usd` and `--usd-per-million` (a conservative upper rate covering
both input and output). The guard reserves estimated prompt and maximum output
before dispatch. It fails closed on missing usage. Reported cloud cost is an
estimate at the supplied ceiling. Use a provider-side billing limit as well.

## Phase 1B scripted recovery

Use a trusted project checkout and a running Linux Docker engine. Fetch the pinned image once.

```powershell
docker pull python@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
.\.venv\Scripts\forgeai.exe demo examples/shipping
$env:FORGEAI_DOCKER_TESTS="1"
.\.venv\Scripts\pytest.exe -q
```

The scripted provider tries a strict threshold, reads the boundary failure and revises the comparison. The JSON report includes bounded test results, a unified patch and an integrity check. Only verified returns exit code zero. No API requests or writes to the source tree occur.

The coding loop accepts a trusted decision callback and independent integer function cases. It limits runs to 24 decisions, three retries and 90 seconds with 15 seconds per container. The runtime checks the deadline around callbacks. Only use responsive trusted providers. Each fresh container receives selected source via stdin with no host mounts. Public unittest discovery runs inside Docker. A second container receives source and case inputs, with expected values compared on the host. Keep private grading assets outside the selected tree. This demo measures scripted recovery, not live-model performance or resistance to adversarial test spoofing.

Use static, reviewed, secret-free Python fixtures. The overlay checks included source bytes and top-level names on exit. It excludes hidden and sensitive-looking paths, locks tests, allows new top-level modules and accepts unique exact replacements. Status and diff compare against the snapshot without executing repository Git configuration. No third-party fixture dependencies are supported.

## Phase 1A inspection

Phase 1A provides read-only Python inspection. Run the deterministic offline demo after setup.

```powershell
.\.venv\Scripts\forgeai.exe inspect src --find "def snapshot"
```

The scripted provider finds a literal, reads the matching file and cites its line. It does not measure model autonomy. For optional live inspection install with `& $uv sync --locked --extra live`. Only use a static, reviewed, disclosure-approved tree without secrets or grading assets. Secret filtering is heuristic. Configure provider credentials externally and a provider spending limit. Set `FORGEAI_LIVE_ENABLED=1` and run `forgeai inspect PATH --task "QUESTION" --model openai/MODEL --allow-disclosure` from the activated environment. OpenAI and Anthropic model IDs are accepted. Up to ten billed decisions can transmit the task, paths and source excerpts. The loop checks citation visibility, not factual correctness.

Select a small local subtree (under 100 visible Python files, 3000 entries maximum). Files over 16 KiB, hidden paths, links and sensitive-looking files are omitted. Never run the CLI from an untrusted checkout.

## Windows PowerShell setup

From the trusted project root, use the following commands for a fresh checkout. Skip the pip command if the local uv executable already exists. The environment variables apply only to this shell.

```powershell
python -I -B -m pip --isolated install --no-cache-dir --disable-pip-version-check --only-binary=:all: --target .tools\uv uv==0.13.15
$env:UV_CACHE_DIR="$PWD\.tools\cache"
$env:UV_PYTHON_INSTALL_DIR="$PWD\.tools\python"
$env:UV_PYTHON_BIN_DIR="$PWD\.tools\bin"
$env:UV_NO_CONFIG='1'
$uv = '.\.tools\uv\bin\uv.exe'
& $uv python install 3.12 --no-bin --no-registry
& $uv sync --locked --managed-python
```

Keep .tools and .venv together in this checkout. Recreate both after moving the repository.

## Verify

Use the Windows setup above or set `$uv = 'uv'` if installed on PATH.
Set `$env:FORGEAI_DOCKER_TESTS='1'` after pulling the pinned image for Docker tests.

```powershell
& $uv lock --check --offline
.\.venv\Scripts\forgeai.exe --help
.\.venv\Scripts\forgeai.exe --version
.\.venv\Scripts\pytest.exe -q
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\mypy.exe
```

## Docker readiness

With authorization to start Docker Desktop, verify Linux mode and run a disposable probe. The first run may download the Alpine image. No repository files are mounted.

```powershell
docker info --format '{{.ServerVersion}} {{.OSType}} {{.NCPU}} {{.MemTotal}}'
if ($LASTEXITCODE -eq 0) {
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 --memory 128m --cpus 1 --pids-limit 32 alpine:3.22 sh -ec 'uname -s; id; grep -E "^(CapEff|NoNewPrivs)" /proc/self/status; ls /sys/class/net; cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/cpu.max /sys/fs/cgroup/pids.max; if touch /tmp/probe; then exit 1; fi; echo probe-passed'
}
```

Expect Linux, UID 65534, zero effective capabilities, NoNewPrivs 1, only lo, 128 MiB, one CPU, 32 PIDs and a read-only filesystem error followed by probe-passed.

## Design

Read the [architecture](docs/architecture.md), [decisions](docs/decisions.md), [roadmap and evaluation plan](docs/roadmap.md) and [threat model](docs/threat-model.md).
