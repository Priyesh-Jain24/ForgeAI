import { StrategyPicker } from "./task-form";
import type { Strategy } from "@/lib/api";
import { useState, useEffect } from "react";
import { GitBranch, GitPullRequest, FolderGit2 } from "lucide-react";
import { request, type Run, type Workspace } from "@/lib/api";
import { Button } from "./ui/button";

type Publication = {
  run: string;
  branch: string;
  repo: string;
  commit: string;
  stage: string;
  url: string | null;
};
type Issue = {
  number: number;
  title: string;
  body: string;
  fingerprint: string;
};
type Clone = { alias: string; sha: string; issues: Issue[] };
type Plan = {
  repo: string;
  branch: string;
  commit: string;
  base: string;
  sha: string;
  title: string;
  body: string;
  diff: string;
  run: string;
  fingerprint: string;
  expires: number;
};
export function GitHub({
  data,
  submitted,
}: {
  data: Workspace;
  submitted: (id: string) => void;
}) {
  const [strategy, setStrategy] = useState<Strategy>("single");
  const [repos, list] = useState<string[]>([]),
    [repo, choose] = useState(""),
    [clone, show] = useState<Clone>(),
    [plan, review] = useState<Plan>(),
    [busy, setBusy] = useState(false),
    [message, notify] = useState(""),
    [link, result] = useState("");
  const [history, record] = useState<Publication[]>([]);
  const [revision, reload] = useState(0);
  useEffect(() => {
    if (data.session.preview || !data.session.reviewer) return;
    let active = true;
    request<Publication[]>("github/publications")
      .then((rows) => {
        if (active) record(rows);
      })
      .catch(() => {
        if (active) notify("Publication history unavailable.");
      });
    return () => {
      active = false;
    };
  }, [data.session.preview, data.session.reviewer, revision]);
  if (data.session.preview)
    return (
      <section className="panel p-6">
        Preview mode · Connect the local API to access GitHub. No remote
        operations are available.
      </section>
    );
  async function perform(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    notify("");
    result("");
    try {
      await fn();
    } catch {
      notify(
        "Operation incomplete. Check repository access, grader configuration and remote state before retrying.",
      );
    } finally {
      setBusy(false);
    }
  }
  function submit(issue: Issue, mode: "inspect" | "repair") {
    void perform(async () => {
      const run = await request<Run>("github/tasks", "POST", {
        repo,
        mode,
        strategy: mode === "repair" ? strategy : undefined,
        number: issue.number,
        fingerprint: issue.fingerprint,
      });
      submitted(run.id);
    });
  }
  function decide(p: Plan, decision: "publish" | "reject") {
    void perform(async () => {
      review(undefined);
      try {
        const response = await request<{ url?: string }>(
          "github/review",
          "POST",
          { run: p.run, fingerprint: p.fingerprint, decision },
        );
        if (response.url) result(response.url);
        else notify("Publication rejected.");
      } finally {
        reload((n) => n + 1);
      }
    });
  }
  const verified = data.runs.filter(
    (r) =>
      !history.some((row) => row.run === r.id) &&
      r.status === "verified" &&
      data.details[r.id]?.events[0]?.metadata.kind === "repair",
  );
  return (
    <div className="grid gap-5 text-sm">
      <section className="panel p-5 grid gap-4">
        <h2 className="flex items-center gap-2">
          <FolderGit2 size={18} />
          Repositories
        </h2>
        <p className="text-zinc-400">
          Only repositories allowed by the local server are available. Cloning
          creates an isolated snapshot.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            disabled={busy}
            onClick={() =>
              void perform(async () => {
                const names = await request<string[]>("github/repositories");
                list(names);
                choose("");
                show(undefined);
                if (!names.length)
                  notify("No repositories configured on the API server.");
              })
            }
          >
            Discover repositories
          </Button>
          {repos.length > 0 && (
            <>
              <select
                aria-label="GitHub repository"
                className="rounded-md bg-zinc-900 p-2"
                disabled={busy}
                value={repo}
                onChange={(e) => {
                  choose(e.target.value);
                  show(undefined);
                }}
              >
                <option value="">Select repository</option>
                {repos.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
              <Button
                variant="outline"
                disabled={!repo || busy}
                onClick={() =>
                  void perform(async () => {
                    show(undefined);
                    show(
                      await request<Clone>("github/clone", "POST", { repo }),
                    );
                  })
                }
              >
                Clone and list issues
              </Button>
            </>
          )}
        </div>
        {clone && (
          <>
            <code className="break-all">
              {clone.alias} · {clone.sha.slice(0, 10)}
            </code>
            {!clone.issues.length && <p>No eligible open issues.</p>}
            {!!clone.issues.length && (
              <StrategyPicker value={strategy} onChange={setStrategy} />
            )}
            {clone.issues.map((issue) => (
              <div
                key={issue.number}
                className="border-t border-zinc-800 pt-4 grid gap-3 break-words"
              >
                <strong>
                  #{issue.number} {issue.title}
                </strong>
                <p className="text-zinc-400">{issue.body}</p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    disabled={busy}
                    onClick={() => submit(issue, "inspect")}
                  >
                    Inspect locally
                  </Button>
                  <Button
                    disabled={busy}
                    variant="outline"
                    onClick={() => submit(issue, "repair")}
                  >
                    Repair with registered grader
                  </Button>
                </div>
              </div>
            ))}
          </>
        )}
      </section>
      <section className="panel p-5 grid gap-4 min-w-0">
        <h2 className="flex items-center gap-2">
          <GitPullRequest size={18} />
          Draft pull requests
        </h2>
        {!data.session.reviewer ? (
          <p>Reviewer access required to prepare and publish commits.</p>
        ) : (
          <>
            {history.map((row) => (
              <div
                className="grid gap-1 break-all border-t border-zinc-800 pt-3"
                key={row.run}
              >
                <code>
                  {row.repo} · {row.branch} · {row.commit.slice(0, 10)}
                </code>
                {row.url ? (
                  <a
                    className="text-orange-300 underline"
                    href={row.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open {row.stage}
                  </a>
                ) : (
                  <span>
                    Last recorded step · {row.stage}. Check GitHub before taking
                    further action.
                  </span>
                )}
              </div>
            ))}
            {!history.length && !verified.length && (
              <p className="text-zinc-400">
                Verified issue repairs will appear here.
              </p>
            )}
            {verified.map((r) => (
              <div key={r.id} className="flex gap-3 flex-wrap items-center">
                <GitBranch size={16} />
                {data.details[r.id].events[0].metadata.repository} ·{" "}
                {r.id.slice(0, 8)}
                <Button
                  disabled={busy || !!plan}
                  variant="outline"
                  onClick={() =>
                    void perform(async () =>
                      review(
                        await request<Plan>("github/prepare", "POST", {
                          run: r.id,
                        }),
                      ),
                    )
                  }
                >
                  Prepare local commit
                </Button>
              </div>
            ))}
            {plan && (
              <div className="grid gap-3 min-w-0 break-all">
                <strong>
                  {plan.repo} · {plan.title}
                </strong>
                <p>
                  {plan.branch} → {plan.base} at {plan.sha}
                </p>
                <code>Commit {plan.commit}</code>
                <p className="whitespace-pre-wrap">{plan.body}</p>
                <pre className="max-h-96 overflow-auto rounded-lg bg-black/40 p-4 font-mono text-xs">
                  {plan.diff.split("\n").map((line, i) => (
                    <div
                      key={i}
                      className={
                        line.startsWith("+")
                          ? "text-emerald-400"
                          : line.startsWith("-")
                            ? "text-red-400"
                            : ""
                      }
                    >
                      {line}
                    </div>
                  ))}
                </pre>
                <p>
                  Approval creates a new remote branch and draft PR. This may
                  trigger GitHub Actions. Expires{" "}
                  {new Date(plan.expires * 1000).toLocaleTimeString()}.
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() => decide(plan, "reject")}
                  >
                    Reject
                  </Button>
                  <Button
                    disabled={busy}
                    onClick={() => decide(plan, "publish")}
                  >
                    Approve push and draft PR
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </section>
      <div role="status">
        {busy ? "Working…" : message}
        {link && (
          <a className="underline" href={link} target="_blank" rel="noreferrer">
            View draft pull request
          </a>
        )}
      </div>
    </div>
  );
}
