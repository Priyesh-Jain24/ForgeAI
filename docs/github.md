# Phase 4 · GitHub

## Configure the API worker

Keep the [API](api.md) and [dashboard](dashboard.md) on loopback. Inject
`FORGEAI_GITHUB_TOKEN` into the API process only from a secret manager.
Use a short-lived GitHub App installation token or a fine-grained personal
access token scoped to the selected repositories. Grant read access to
metadata, contents and issues. Publication needs contents and pull request
write permissions. Never give this identity branch protection bypass
rights. The server does not mint or renew credentials. Restart it after
rotation. Do not put credentials in remotes, URLs, prompts, shell history,
Next.js environment files or the browser.

For a dedicated fixture, configure these non-secret values before starting
the worker. Substitute your exact repository name and issue number.

```powershell
$env:FORGEAI_GITHUB_REPOS = 'forge-test/fees'
$env:FORGEAI_GITHUB_GRADERS = '{"forge-test/fees#7":{"module":"shipping","function":"fee","cases":[[49],[50],[51]],"expected":[5,0,0]}}'
$env:FORGEAI_LIVE_ENABLED = '1'
```

The allowlist takes comma-separated owner/repository names without spaces.
Leave it empty to disable discovery. Only the operator configures independent
graders. Expected results stay outside the agent workspace. The current
grader supports Python functions with integer results and integer or
list-of-integer arguments. Include public unittest tests in the repository.
Use the local Ollama service with Qwen3 4B and the existing pinned Docker image.

## From issue to draft

1. Open GitHub in the dashboard. Discover allowed repositories, select one
   and clone its default branch. ForgeAI reads up to 30 open items and
   filters PRs and sensitive issue text. Review the displayed excerpt before
   submitting. Issue and snapshot fingerprints are checked again on submission.
2. Inspect locally or request a repair. Repairs require a registered grader.
   Follow progress on the dashboard. Review each proposed sandbox edit through
   Approvals. A sandbox approval cannot publish a change.
3. In a reviewer session, return to GitHub after verification. Prepare a
   local commit. Compare the full diff, target repository, base SHA, branch,
   commit ID and draft description. Approval is single-use and expires after
   ten minutes. It authorizes both creation of the displayed branch and
   opening the displayed draft PR. Rejecting leaves local Git objects only.
4. Review the resulting draft on GitHub. No merge operation exists.
   Publication may trigger repository workflows. Inspect those workflows
   and their secret access before approving.

## Controls and limits

The backend uses github.com HTTPS and the GitHub REST API without redirects.
A shallow bare clone remains under the database's github directory. Git
receives an ephemeral authorization header via process configuration.
Global configuration, hooks, interactive prompts and credential helpers
are disabled. Only eligible regular Python blobs are materialized. No
checkout, submodule update, package installation or target execution occurs
on the host. Keep the database directory private and outside target roots.
Local clones, failed clone directories and local commits persist on disk.

The initial limits are 32,768 KiB reported repository size, 5,000 tree
entries, 250 eligible files, 16 KiB each and 2 MB total eligible content.
The size preflight is not a hard download quota. Use small trusted test
repositories. Only simple default branch names without slashes are supported.
The existing coding engine has additional snapshot and test limits.

Only verified issue repairs can be prepared. The server checks the original
snapshot, patch hash and Git tree contents. Publication rechecks repository
identity and base, checks branch rules and conflicting refs, then uses
a Git lease requiring the target ref to be absent. No existing ref can be
updated. A missing rules response blocks publication. For a private test
repository only, an operator may explicitly set
`FORGEAI_GITHUB_FREE_PRIVATE_REPO` to one exact allowlisted owner/repo
after approval. This handles only GitHub's specific plan-upgrade response.
It requires a private repository, unprotected default branch and absent
destination. Permission errors and ambiguous responses still block.
Leave this unset by default. The hosting service
must enforce its branch protections. A changed base, rejected push or
lost response can leave an incomplete operation. Branch and PR creation
are separate network operations. The publication log records approval,
confirmed push and draft number. If incomplete, inspect GitHub manually.
There is no automatic retry, deletion or merge.

## Local validation

Run the Docker-enabled Python suite from the README. The GitHub test
creates a temporary seed and dedicated bare Git remote, substitutes file
transport for HTTPS, mocks GitHub metadata and PR creation, and drives
the scripted shipping repair through the API and Docker. The Chrome suite
uses simulated GitHub responses for review. These checks do not validate
a real installation token, hosted branch policy or CI. No account or
external repository is required.
