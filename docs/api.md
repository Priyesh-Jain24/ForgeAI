# Phase 3A · ForgeAI local API

## Start a development session

Use the [README setup](../README.md) in a trusted ForgeAI checkout.
This PowerShell example generates two ephemeral credentials without
printing them and starts one loopback worker in a hidden child process.
Set durable credentials through your secret manager for normal operation.
The factory requires distinct 32–128 character URL-safe bearer tokens.
Do not send credentials in URLs or task text.

```powershell
$env:FORGEAI_API_TOKEN = & .\.venv\Scripts\python.exe -I -c "import secrets; print(secrets.token_urlsafe(32))"
$env:FORGEAI_REVIEW_TOKEN = & .\.venv\Scripts\python.exe -I -c "import secrets; print(secrets.token_urlsafe(32))"
$env:FORGEAI_LIVE_ENABLED = '0'
$env:FORGEAI_REPOSITORIES = '{}'
$api = 'http://127.0.0.1:8000'
$operator = @{ Authorization = "Bearer $env:FORGEAI_API_TOKEN" }
$reviewer = @{ Authorization = "Bearer $env:FORGEAI_REVIEW_TOKEN" }
$server = Start-Process -WindowStyle Hidden -PassThru -FilePath .\.venv\Scripts\python.exe -ArgumentList '-I -m uvicorn forgeai.api:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-access-log'
```

For interactive development, run the same Python command directly and
stop with Ctrl+C. With the hidden example, finish or cancel runs before
`Stop-Process -Id $server.Id`. Abrupt exit may leave interrupted runs.
Never bind publicly. Keep the API database on a local filesystem.

## Try a read-only task

```powershell
$run = Invoke-RestMethod "$api/tasks" -Headers $operator -Method Post -ContentType application/json -Body '{"kind":"find","repository":"shipping","prompt":"def fee"}'
$url = "$api/runs/$($run.id)"
Invoke-RestMethod $url -Headers $operator
Invoke-RestMethod "$url/history" -Headers $operator
```

The OpenAPI document at [docs/openapi.json](openapi.json) is also available
from `GET /openapi.json` without credentials. All operations require bearer
authentication. Interactive CDN-backed documentation is disabled.

| Method and path | Behavior |
|---|---|
| GET /repositories | Configured aliases, never host paths |
| POST /tasks | 202 and run ID, status, last event sequence and update time |
| GET /runs | Latest 100 API runs |
| GET /runs/{rid} | Current status, including interrupted work |
| GET /runs/{rid}/history | Ordered audit metadata and final inspection citation |
| GET /runs/{rid}/events | SSE with numeric id, event name and JSON data |
| POST /runs/{rid}/cancel | Cancel queued, active, interrupted or paused work |
| POST /runs/{rid}/recover | Explicitly resume interrupted work |
| GET /runs/{rid}/approval | Reviewer reads the exact proposed edit, fingerprint and expiry |
| POST /runs/{rid}/approval | Reviewer submits a bound decision and queues continuation |
| GET /models | Persisted default model |
| PUT /models | Reviewer sets the default for future live tasks |

Request bodies must have a declared content length of at most 8 KiB.
Unknown fields, invalid IDs and sensitive prompt patterns are rejected.
Invalid input returns 422 without echoing the submitted value. A conflict,
stale approval or disabled inference returns 409. Queue saturation returns
429. POST without a body should use Content-Length 0.

### Tasks and scope

- `find` uses scripted literal search over filtered Python sources. Prompt
  length is 1–120. `inspect` uses indexed inspection with a local model.
  Its prompt accepts 1–1,200 printable characters. A completed inspection
  records a checked path and line, without returning raw generated prose.
- `demo` uses the scripted shipping repair and takes no prompt.
  `fix-shipping` takes a live repair prompt. Other graded repairs enter
  through GitHub issue intake. Both require the existing pinned
  Docker image and review on every edit. No changes reach the checkout.
  A verified run records the patch hash. Reviewers can GET
  `/runs/{rid}/diffs` to retrieve the archived cumulative revisions.
  GET `/health` with either token checks API and SQLite readiness.
- Set `FORGEAI_REPOSITORIES` before launch to a JSON object mapping aliases
  to absolute directories, e.g. `{"library":"C:/reviewed/library/src"}`.
  These additions are read-only. Only static, reviewed, secret-free trees
  outside the trusted service state and grader directories are appropriate.
  Symlinks, junctions, hardlinks and private files remain filtered. Do not
  modify a repository during a run.
- Live tasks require the locked live extra, preinstalled local Ollama model
  and explicit server-side `FORGEAI_LIVE_ENABLED=1`. No model is downloaded.
  The default starts at `ollama_chat/qwen3:4b` or the allowed
  `FORGEAI_MODEL` value on first initialization. A live task may specify
  `model`. The reviewer can PUT `{"model":"ollama_chat/qwen2.5:3b"}`
  or select Qwen3 again. There is no cloud route or configurable model URL.

### Review, recovery and events

To exercise review, submit `{"kind":"demo","repository":"shipping"}`.
Use the returned ID in $url as above. At `awaiting-approval`, retrieve the
proposal with the reviewer token. Read the untrusted edit before deciding.

```powershell
$proposal = Invoke-RestMethod "$url/approval" -Headers $reviewer
$proposal.edit
```

Send the exact fingerprint and either approve or reject. Example rejection

```powershell
$body = @{decision='reject'; fingerprint=$proposal.fingerprint} | ConvertTo-Json
Invoke-RestMethod "$url/approval" -Headers $reviewer -Method Post -Body $body -ContentType application/json
```

Approval is scoped to the action and revision, expires in one hour and
allows a disposable edit only. An expired proposal can be cancelled.
Reviewer credentials also permit operator actions. Separate them from
the operator credential when using a human reviewer.

Use an authenticated HTTP client with streaming enabled. Each SSE message
has an id equal to the journal sequence. Supply `Last-Event-ID: 3` to
receive events after sequence 3. Comments keep idle connections alive.
The stream closes at approval, interruption or a terminal status. Reconnect
after review or recovery. Disconnecting a client does not cancel the job.

A single worker accepts eight outstanding jobs including active work.
On restart, unfinished work is marked interrupted and requires explicit
recovery. Coding uses the engine's identity checks and overlay reconstruction.
Inspection replays saved read-only decisions on a matching filtered snapshot.
Existing time and token limits apply. Cancellation is cooperative. Already
running model calls or containers may finish under existing timeouts, but
late results cannot replace a cancelled run.

### Privacy and limits

This is a single-operator service without tenant isolation, TLS or remote
deployment support. Keep `.forgeai/api.sqlite3` and its lock private.
Checkpoints may contain prompts, source, decisions and tool output in
plaintext. History and SSE use an allowlist of metadata. Only the reviewer
can fetch an edit. Secret detection is heuristic. The service never needs
a cloud API key. Use a clean server environment. Do not launch from an
untrusted target checkout. The CLI journal is separate from the API journal.
