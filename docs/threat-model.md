# Initial threat model

Protect source integrity, private code, credentials, host resources, evaluation integrity and spending. Trust the operator and ForgeAI control process. Treat repository data, test scripts, model decisions, generated patches and tool output as untrusted.

| Boundary and threat | Required mitigation and test |
| --- | --- |
| Repository to runtime, prompt injection or path escape | Restrict reads before 1A. Reject absolute paths, traversal, symlinks and Windows junction escapes. Test malicious instructions and secret paths. |
| Runtime to inference provider, source disclosure | Allow only approved source excerpts, exclude secrets and redact logs. Test with synthetic canaries. |
| Model to tools, arbitrary execution or loops | Validate schemas and policy independently. Enforce time, output, step and cost limits. Test malformed and repeated calls. |
| Workspace to host, malicious tests | In 1B use a disposable non-root container with bounded resources, read-only root, isolated scratch space, no network, capabilities, host credentials or Docker socket. Fail closed if unavailable. |
| Agent to evaluator, test tampering | Keep grading assets outside the workspace. Reject protected paths and run fresh isolated grading with integrity checks. |
| Run to external state, stale approval or duplicate write | Bind authorization to exact operation, revision and patch digest. Invalidate changed requests and reconcile interrupted actions. |

Phase 1B uses a pinned Linux image with no host mounts, disabled networking, non-root execution, dropped capabilities and bounded output. Static reviewed Python trees only. Filtering is heuristic and cannot prevent concurrent hostile filesystem changes. The public suite shares a process with candidate code. Independent expected values stay in the trusted controller, but a deliberately malicious candidate can spoof output. Do not use the demo for hostile submissions or public multi-tenant jobs.
