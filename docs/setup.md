# Installation and deployment

Run commands from the trusted project root. The CLI demos need only Python and uv for inspection, plus Linux Docker for scripted repair. Node and Ollama are optional for those demos.

## Full local workspace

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

2. Follow [Start a development session](api.md#start-a-development-session)
   in PowerShell. For live runs, change the guide's assignment of `FORGEAI_LIVE_ENABLED` to `1` before launching the API
   for local inference. Leave it off for offline work. Never pass a provider
   credential to the frontend. Use separate server environments for GitHub.
3. Start the [dashboard](dashboard.md) with `npm.cmd --prefix frontend start`.
   Open [ForgeAI](http://127.0.0.1:3000). Search for `def fee` in shipping.
   For coding, select a strategy and enable the reviewer session only on
   a trusted machine. Review each edit. A separate approval publishes a
   GitHub draft. No automatic merge is available.
4. Use [the authenticated health check](validation.md) and
   [architecture diagrams](architecture.md) when diagnosing failures.
   See [the comparison](validation.md#multi-file-evaluation) before choosing
   [sequential orchestration](orchestration.md).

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

Use the [GitHub workflow](github.md) for graded issue repairs and
reviewer-approved draft PRs. Coding tasks can opt into five sequential roles.

After Python setup, follow the [backend guide](api.md) to configure
two bearer credentials and launch a single loopback worker. The
[OpenAPI 3.1 contract](openapi.json) covers tasks, runs, recovery,
human review, model selection and resumable server-sent events.
Offline literal search and scripted Docker recovery need no model.
See [Phase 3A live validation](api-live-validation.md) for the Qwen3
repair, Docker timeout, review checks, cancellation and interrupted-run recovery.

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

Read the [architecture](architecture.md), [decisions](decisions.md), [roadmap and evaluation plan](roadmap.md) and [threat model](threat-model.md).
