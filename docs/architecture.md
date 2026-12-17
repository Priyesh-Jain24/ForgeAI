# ForgeAI architecture

## Native runtime

```mermaid
flowchart LR
    B[Browser] -->|Same origin| N[Next.js gateway]
    N -->|Role bearer| A[FastAPI]
    A --> Q[Single worker]
    A -->|Reviewer approval| G[GitHub adapter]
    G -->|Create only| P[Branch and draft PR]
    Q --> R[Single or sequential agents]
    R <--> O[Local Ollama]
    R --> T[Validated tools]
    T --> I[Tree-sitter and optional local retrieval]
    T --> W[Disposable overlay]
    W --> D[Restricted Linux container]
    D --> V[Independent verifier]
    Q --> S[(SQLite checkpoints and patches)]
    S -->|Metadata replay| A
    A -->|SSE| N
```

## Approval and verification boundaries

```mermaid
sequenceDiagram
    participant Worker
    participant Reviewer
    participant Docker
    participant GitHub
    Worker->>Reviewer: Exact edit and fingerprint
    Reviewer-->>Worker: Approve this revision
    Worker->>Docker: Public tests on overlay
    Docker-->>Worker: Bounded results
    Worker->>Docker: Fresh source plus independent case inputs
    Docker-->>Worker: Actual outputs
    Worker->>Worker: Compare expected values and check source integrity
    Worker->>Reviewer: Verified diff, local commit, base and branch
    Reviewer-->>Worker: Explicit publication approval
    Worker->>GitHub: Check policy and create absent branch
    Worker->>GitHub: Open draft after head and base checks
```

The restricted Compose stack exposes only the dashboard on loopback.
Full coding runs use the native trusted worker. See [operational limits](validation.md).

## First vertical slice

A CLI task enters a single Python loop. The loop supplies the objective, remaining budget, tool schemas and bounded observations to a model. It validates a structured decision, checks permissions, dispatches one read-only tool and feeds its result into the next decision. Stop on a supported answer with file evidence, a blocker or a budget limit. The model selects the next file or search based on observations. No task-specific sequence is scripted.

## Extending the loop

The coding loop edits a disposable overlay and feeds Docker test results back
to the agent. Verification checks the current patch independently. SQLite
stores checkpoints and audit metadata. Approvals bind to a specific change.

Tree-sitter indexes eligible Python definitions, identifier occurrences and
imports. The read-only index caches per-file results by content hash. Coding
tools rebuild their in-memory index after an edit on the next lookup.

## Later boundaries

Keep domain decisions independent of provider, transport and storage. FastAPI and the CLI submit tasks to the same runtime. Stream sanitized events to a Next.js dashboard. PostgreSQL owns durable runs, Redis coordinates workers and Qdrant indexes repository-scoped chunks alongside lexical and Tree-sitter symbol search. A separate GitHub adapter publishes approved patches. Specialists reuse the same runtime and exchange evidence through a coordinator. Introduce these boundaries as actual use cases arrive.

See [decisions](decisions.md), [roadmap](roadmap.md) and [threat model](threat-model.md).
