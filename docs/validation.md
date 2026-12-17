# Phase 6 · Operational review and validation

Validation date 17 December 2026. ForgeAI targets one trusted local operator.
The current evidence does not establish hostile multi-tenant isolation.

## Release checks

The final Docker-enabled suite passed 111 Python tests. Ten frontend tests,
TypeScript, ESLint, the production build and the Chrome integration suite
passed. The uv lock check, installed dependency check, Ruff formatting,
Ruff lint and strict mypy passed. The GitHub Actions workflow is committed
for future runs. Hosted CI has not run against this checkpoint.

Both non-root Compose containers passed health checks. The browser-facing
gateway completed a literal search through the private API. Neither service
mounted a Docker socket. The web container lacked the reviewer secret.
The validation stack was stopped afterward, retaining its local volume.
Compose is a restricted offline deployment. Use the native worker for
Ollama, Docker coding and GitHub. The first image build included generated
frontend dependencies in the build context. An explicit allowlist reduced
each context to under 1 MB. A network reset during npm installation was
resolved on a cached retry. Use file-backed secrets with read-only services.

The current frontend lockfile includes deprecated ESLint 9 tooling. Plan
a compatible upgrade. These checks did not include a comprehensive CVE scan,
third-party penetration testing, prolonged soak testing or a hosted CI run.

## Security and operational controls

| Boundary | Enforced controls | Residual risk |
| --- | --- | --- |
| API | Two distinct bearer credentials, role checks, duplicate Authorization rejection, bounded request bodies, queue limit, loopback setup | No user identity, automatic token rotation or Internet-facing rate limiter |
| Dashboard | Explicit server route and role allowlists, origin and Host checks, no browser bearer tokens, no-store responses | Anyone able to use a reviewer-enabled local dashboard has reviewer permissions |
| Prompt injection | Repository, tool, issue and agent text treated as untrusted, typed decisions, host-controlled paths, human and publication gates | A valid suggestion can still be malicious. Inspect source and diffs before approval |
| Credentials | Mask known secret patterns and exact configured keys in inspected sources, proposals and archives. Git HTTPS uses a temporary process configuration, verified TLS and no redirects | Pattern matching cannot identify every secret. Local processes with the same privileges can access environment and disk |
| Execution | Fresh non-root Linux containers, no network or socket, read-only filesystem, no capabilities, bounded temporary storage, CPU, memory, process and file-descriptor limits, clean Docker client environment | Shared kernel, potentially adversarial test output, no protection against all semantic grader spoofing |
| Persistence | SQLite transactions bind revision, patch and event hash. Reviewer-only lookup checks both hashes | Plaintext database and clones. A privileged local attacker can replace both records. Provide disk protection, backups and a retention policy |
| Resources | One worker and one model, eight active/queued jobs, immediate removal of cancelled waiting jobs, bounded tokens and time | Running calls may take time to stop. Host memory pressure and stalled Docker daemons still matter |

The injection regression supplies a source instruction requesting credential
upload, then simulates an unsafe tool request. The runtime rejects it without
calling Docker. This tests enforcement independently of a model's willingness
to obey an injection. No production red-team certification is implied.

### Health and diagnostics

After the [native setup](api.md), check readiness without printing the credential.

```powershell
Invoke-RestMethod "$api/health" -Headers $operator
```

This reads the local settings table. It does not contact GitHub, Ollama or
Docker. Check those separately with repository discovery, `ollama ps`,
`docker info` and the opt-in Docker suite. HTTP response logs use JSON
payloads containing route template, method, status and time to headers in
milliseconds. SSE duration is not included. Startup and framework logs
retain their native format. Keep Uvicorn access logging off. Inspect
authenticated run history for agent, tool, revision and timing metadata.

The container sends a readiness marker before the host supplies source.
The coding engine permits up to 30 seconds for a typical cold start,
then applies its normal 15-second test budget, both constrained by the
remaining global run deadline. A failed startup cannot silently rerun a
test. Cleanup targets the unique container name. Local timeout and
sandbox probes passed. Repeated cold-start reliability remains unquantified.

Applied edits archive a cumulative unified diff in the same SQLite transaction
as the corresponding tool event. Sensitive diffs and patches larger than
256 KiB are omitted. Earlier runs are not backfilled. Reviewers can request
`GET /runs/{rid}/diffs`. No source is added to SSE or operator history.

## Hosted GitHub validation

The approved fixture was seeded with two files on an empty main
branch. Initial issue creation
returned 403 until the operator granted Issues write permission.
The API used a verified CA bundle after Windows issuer verification failed.
The live GitHub adapter discovered and cloned the repo, read
the approved issue and
submitted a team repair through FastAPI. A fixture reviewer accepted only
the expected one-line shipping correction. Local Qwen3 4B made four calls
with 1,152 input and 106 output tokens. Public Docker tests changed from
exit 1 to 0. Independent verification passed. The archived diff survived
reopening the database.

After separate approval, the GitHub adapter published the exact local
commit and opened a draft pull request.
The head, draft status, lack of merge and unchanged base were verified.
The validation reloaded the explicitly approved plan from local storage,
checked its fingerprint and diff, then called the adapter. Normal dashboard
plans remain in memory. The [private Free exception](github.md) was scoped
to this repository because GitHub returned its plan-upgrade response.
No paid service or repository visibility change was used.

## Multi-file evaluation

Run `python -I -m forgeai.multifile_benchmark` in the trusted project
environment with live inference enabled, local Qwen3 4B, and the pinned
Docker image. The harness creates three new repositories with an
implementation, caller and public tests. Each pair uses identical inputs
and limits, alternating order. Per trial the limits are 20 decisions,
20 requests, 50,000 tokens, 150 seconds and 25 seconds per container.
Independent cases run in fresh containers. No interactive approval delays
are included in benchmark timings.

| Final paired trials | Verified | Calls | Tokens | Mean seconds | Minimum available host RAM |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single | 0/3 | 39 | 29,739 | 35.97 | 709 MiB |
| Sequential team | 2/3 | 18 | 5,866 | 16.25 | 687 MiB |

The single agent stalled on exact replacements in tickets and inventory.
On rental it fixed the caller but left the pricing helper incorrect.
The team verified tickets and inventory and stalled on rental. Originals
remained intact. Ollama reported 3.29 GiB model allocation including
2.18 GiB VRAM. Available RAM is sampled system-wide every 250 ms.
Timing excludes model preload. Three small tasks are insufficient to
justify changing the single-agent default.

[Recorded trials](multifile-results.jsonl) include five initial outcomes
and six reruns. The initial team rental run crashed on a recovery notice
without an action field. Its usage was not captured. The scheduler now
requires tool evidence. The first caller-only verifier incorrectly accepted
a partial rental repair, so the final comparison also grades each helper
directly in Docker. This additional gate belongs to the benchmark.
Operational GitHub graders still target one configured function per issue.
Use issue-specific graders covering all required behavior before publication.
