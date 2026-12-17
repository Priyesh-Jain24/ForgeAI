# ForgeAI dashboard

Use Node 22.17 or compatible on a trusted, single-user machine. From the
project root, build before setting any credentials.

```powershell
Set-Location frontend
npm.cmd ci --ignore-scripts
npm.cmd run build
npm.cmd start
```

Open [the local dashboard](http://127.0.0.1:3000). Without
`FORGEAI_API_TOKEN` it shows labeled sample data. Stop with Ctrl+C.

## Preview screenshots

[Desktop](dashboard-desktop.png) and [mobile](dashboard-mobile.png)
show the sample dashboard. The success rate and run history are fictional.
To reproduce both from the built frontend directory with Chrome installed,
set `$env:CAPTURE='1'` and run `npm.cmd run test:browser`. The preview
captures go to `../.tools/`. The local browser suite also requires the
Python setup in the [README](../README.md).

## Connect to FastAPI

From the project root, run the [API development session](api.md#start-a-development-session)
in PowerShell. In that same shell, start the built dashboard with
`Set-Location frontend` and `npm.cmd start`. The server uses the operator
token and connects to 127.0.0.1 on `FORGEAI_API_PORT` (default 8000).
Leave live inference disabled to try a literal search for `def fee` in
`shipping`. The scripted coding demo requires Docker. Live inspection and
repair require the backend's local Ollama configuration.

Review is opt-in. For a trusted reviewer session set
`$env:FORGEAI_DASHBOARD_REVIEW='1'` before starting Next and supply the
distinct server-side `FORGEAI_REVIEW_TOKEN`. For operator-only sessions
omit the reviewer credential from the Next process. Never use
`NEXT_PUBLIC_` for secrets. Keep both services on loopback. Anyone who can
access the dashboard locally can exercise its enabled permissions.
There is no per-user login. Do not forward the port.

## Live execution

Preview never opens a run stream. In connected mode, the dashboard follows
the running job (or first queued job) via the same-origin Next server.
The server forwards a numeric Last-Event-ID and injects the operator
credential. FastAPI sends an initial comment and periodic heartbeats.
The browser ignores duplicate and older sequence numbers. New events
trigger a coalesced refresh from persisted history, status and, when
authorized, the pending proposal. EOF also triggers reconciliation.
The proxy caps streams at 60 seconds. Reconnection backs off from 0.5 to
10 seconds. Snapshots every 15 seconds while active and 12 seconds while
idle catch missed updates and submissions from other clients.

The timer counts wall time including waits. Token and request counts use
the most recent cumulative usage record. Interrupted calls can have
unknown consumption. The diff shows the pending edit with
snippet-relative line numbers. Reviewers can select **View historical diffs**
in run details for eligible revisions recorded since Phase 6. Source text
stays out of SSE. Edit review applies to the disposable workspace only.

## Checks

In frontend run `npm.cmd test`, `npm.cmd run typecheck`, `npm.cmd run lint`,
`npm.cmd run build`, then `npm.cmd run test:browser`. The browser check uses
local Chrome, the project Python environment and temporary local servers
with live inference disabled.

With local inference explicitly authorized, run `npm.cmd run test:live`
after building. This uses Qwen3 4B, Docker and an isolated validation
database. It stops only its own API worker to test recovery. A fixture
reviewer checks the rendered shipping replacement before approving through
the browser. This automated check exercises the reviewer flow. Normal
dashboard approvals require a reviewer decision.

## Validation on 15 December 2026

The final local Chrome run passed with seven successful stream responses
including explicit replay. A worker restart produced a temporary 503,
then a successful reconnect. Replay after ID 3 matched every subsequent
ID in the 20-event repair history.

| Browser task | Result | Wall seconds | Recorded input / output tokens |
| --- | --- | ---: | ---: |
| Cancel active inspection | Cancelled | 1 | Unknown |
| Restart worker and recover inspection | Completed | 17 | 681 / 108 |
| Repair shipping in Docker | Verified | 13 | 3,549 / 117 |

Qwen3 4B reproduced exit 1, proposed the threshold correction, received
fixture reviewer approval and passed with exit 0. Recorded usage excludes
unobserved requests during cancellation and interruption. Earlier attempts
exposed a delayed handshake and two test harness hangs after verification.
The final run used the immediate SSE comment and bounded capture of
completed HTTP responses. These timings describe one run on one fixture.

The offline browser suite, eight frontend tests, production build,
TypeScript, ESLint, 98 Docker-enabled Python tests, Ruff, mypy, lockfile
and dependency checks passed separately.
