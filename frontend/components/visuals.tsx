import {
  Activity,
  Check,
  CheckCircle2,
  ChevronRight,
  FileCode2,
  GitPullRequest,
  Layers3,
  LoaderCircle,
  Terminal,
  ShieldCheck,
  Clock3,
  AlertCircle,
  Search,
  FilePenLine,
  Box,
  Pause,
  Maximize2,
  PanelRightOpen,
  GitBranch,
  ClipboardList,
} from "lucide-react";
import { Button } from "./ui/button";
import {
  active,
  success,
  pending,
  stats,
  changes,
  type Audit,
  type Run,
  type Proposal,
  type Details,
  title,
  names,
} from "@/lib/api";

export function Mark() {
  return (
    <svg viewBox="0 0 36 36" aria-hidden width="33" height="33">
      <path
        fill="#ff7b3e"
        d="M1 10 6 3h29l-5 7zM1 20l5-7h21l-5 7zM1 30l5-7h12L8 36z"
      />
    </svg>
  );
}
export function Badge({ status: s }: { status: string }) {
  const tone = pending(s)
    ? "yellow"
    : success(s)
      ? "green"
      : active(s)
        ? "purple"
        : s === "cancelled"
          ? "muted"
          : "red";
  return (
    <span className={"badge " + tone}>
      <i className={active(s) ? "pulse" : ""} />
      {pending(s) ? "Awaiting approval" : s.replaceAll("-", " ")}
    </span>
  );
}
export function relative(seconds: number) {
  const mins = Math.floor(Math.max(0, seconds) / 60);
  return mins === 0
    ? "Just now"
    : mins < 60
      ? mins + "m ago"
      : mins < 1440
        ? Math.floor(mins / 60) + "h ago"
        : Math.floor(mins / 1440) + "d ago";
}
export function Metrics({
  runs,
  now,
  period,
  sample,
}: {
  sample: boolean;
  runs: Run[];
  now: number;
  period: number;
}) {
  const data = stats(runs);
  const icons = [Layers3, CheckCircle2, Activity, GitPullRequest];
  const labels = [
    "Total runs",
    "Success rate",
    "Active runs",
    "Pending approvals",
  ];
  const palettes = ["orange", "green", "purple", "yellow"];
  const bins = Array.from({ length: 16 }, (_, i) =>
    runs.filter(
      (r) =>
        Math.min(
          15,
          Math.max(0, 15 - Math.floor((now - r.updated) / (period * 5400))),
        ) === i,
    ),
  );
  return (
    <div className="metrics">
      {icons.map((Icon, i) => {
        const points = sample
          ? [
              [3, 5, 4, 6, 5, 8, 7, 6, 9, 8, 11, 10, 13, 12, 14, 17],
              [7, 9, 8, 8, 11, 10, 9, 11, 13, 12, 14, 13, 15, 14, 15, 17],
              [2, 2, 3, 2, 5, 4, 4, 2, 3, 7, 4, 4, 3, 5, 5, 4],
              [1, 1, 3, 2, 2, 4, 3, 3, 1, 1, 2, 2, 4, 3, 3, 2],
            ][i]
          : bins.map((b) => stats(b)[i] ?? 0);
        const max = Math.max(1, ...points);
        const ys = points.map((v) => 30 - (25 * v) / max);
        const path = ys.reduce(
          (p, y, j) =>
            j
              ? p +
                " C " +
                (j * 7 - 3.5) +
                " " +
                ys[j - 1] +
                ", " +
                (j * 7 - 3.5) +
                " " +
                y +
                ", " +
                j * 7 +
                " " +
                y
              : "M0 " + y,
          "",
        );
        return (
          <div
            className={"metric panel " + palettes[i]}
            key={i}
            title={
              [
                "Runs updated in this period",
                "Successful finished runs, excluding cancellations",
                "Queued and running tasks",
                "Edits waiting for review",
              ][i]
            }
          >
            <div className="flex items-center gap-2">
              <Icon size={16} />
              <span>{labels[i]}</span>
            </div>
            <div className="flex items-end justify-between gap-2">
              <strong>
                {data[i] === null
                  ? "—"
                  : String(data[i]) + (i === 1 ? "%" : "")}
              </strong>
              <svg
                viewBox="0 0 105 36"
                className="spark"
                preserveAspectRatio="none"
                aria-hidden
              >
                <defs>
                  <linearGradient id={"s" + i} x1="0" y1="0" x2="0" y2="1">
                    <stop stopColor="currentColor" stopOpacity=".26" />
                    <stop
                      offset="100%"
                      stopColor="currentColor"
                      stopOpacity="0"
                    />
                  </linearGradient>
                </defs>
                <path d={path + " L105 36 H0 Z"} fill={"url(#s" + i + ")"} />
                <path
                  d={path}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                />
              </svg>
            </div>
          </div>
        );
      })}
    </div>
  );
}
const events: Record<string, string> = {
  queued: "Task queued",
  started: "Agent started",
  resumed: "Checkpoint resumed",
  inspection_started: "Inspection started",
  approval_requested: "Waiting for approval",
  approved: "Edit approved",
  rejected: "Edit rejected",
  finished: "Run finished",
  cancelled: "Run cancelled",
  verification_started: "Independent verification",
  test_started: "Testing in Docker",
  decision_requested: "Choosing next action",
  recovery: "Recovering",
  read_file: "Read source file",
  run_tests: "Run tests",
  apply_patch: "Apply patch",
  search_text: "Search source",
  find_symbol: "Find symbol",
  complete: "Complete inspection",
  create_file: "Create file",
  execution_failed: "Execution failed",
};
function step(e: Audit) {
  return e.metadata.action ?? e.event;
}
export function Timeline({
  events: list,
  run,
  sample,
}: {
  events: Audit[];
  run: Run;
  sample: boolean;
}) {
  const agents = ["planner", "researcher", "tester", "coder", "reviewer"];
  const current = list.findLast((e) => e.metadata.agent)?.metadata;
  const filtered = list.filter(
    (e, i) =>
      !["decision_requested", "test_started"].includes(e.event) ||
      i === list.length - 1,
  );
  return (
    <div className="timeline">
      <h3>Execution timeline</h3>
      {current && (
        <div
          className="flex flex-wrap gap-1 px-4 pb-2 text-[11px]"
          aria-label="Agent activity"
        >
          {agents.map((role) => (
            <span
              key={role}
              className={
                "capitalize rounded px-1.5 py-1 " +
                (current.agent === role && active(run.status)
                  ? "bg-orange-400/15 text-orange-300"
                  : list.some((e) => e.metadata.agent === role)
                    ? "text-zinc-200 bg-zinc-800"
                    : "text-zinc-500")
              }
            >
              {role}
            </span>
          ))}
          <span className="py-1 text-zinc-400">
            {current.handoffs} decisions
          </span>
        </div>
      )}
      <ol
        key={run.id}
        ref={(node) => {
          if (node) node.scrollTop = node.scrollHeight;
        }}
      >
        {filtered.map((e, i) => {
          const t = step(e),
            last = i === filtered.length - 1,
            waiting = last && pending(run.status),
            running = last && active(run.status),
            error =
              e.metadata.exit_code === 1 ||
              (last && !success(run.status) && !running && !waiting);
          const Icon = waiting
            ? Pause
            : running
              ? LoaderCircle
              : t === "queued"
                ? ClipboardList
                : t === "run_tests"
                  ? Terminal
                  : t === "read_file"
                    ? FileCode2
                    : t === "apply_patch"
                      ? FilePenLine
                      : t === "search_text"
                        ? Search
                        : t === "verification_started"
                          ? ShieldCheck
                          : error
                            ? AlertCircle
                            : Check;
          let label = events[t] ?? t.replaceAll("_", " ");
          if (
            sample &&
            run.status === "awaiting-approval" &&
            t === "apply_patch"
          )
            label = "Prepare patch";
          if (t === "run_tests") label += error ? " · failed" : " · passed";
          if (e.metadata.agent) label = e.metadata.agent + " · " + label;
          const time = new Date(e.at * 1000).toLocaleTimeString("en-GB", {
            hour12: false,
          });
          return (
            <li
              key={e.seq}
              className={
                waiting
                  ? "yellow"
                  : running
                    ? "purple"
                    : error
                      ? "red"
                      : "green"
              }
            >
              <span className="node">
                <Icon size={14} className={running ? "animate-spin" : ""} />
              </span>
              <span className="event-name">{label}</span>
              <time>{time}</time>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
const pattern =
  /(\"[^\"]*\"|'[^']*'|\b(?:if|def|return|else|from|import|int|float|str|None|True|False)\b|\b[A-Z][A-Z_]+\b|\b\d+\b|\w+(?=\())/g;
function Code({ text }: { text: string }) {
  return (
    <>
      {text.split(pattern).map((s, i) => (
        <span
          key={i}
          className={
            i % 2 === 0
              ? ""
              : /^["']/.test(s)
                ? "str"
                : /^[A-Z0-9]/.test(s)
                  ? "constant"
                  : /^(def|if|return|else|from|import)$/.test(s)
                    ? "keyword"
                    : "fn"
          }
        >
          {s}
        </span>
      ))}
    </>
  );
}
export function Diff({
  proposal: p,
  sample,
  expand,
}: {
  proposal: Proposal;
  sample: boolean;
  expand?: () => void;
}) {
  const edit = changes(p);
  const rows = sample
    ? [
        ...[
          "def calculate_shipping(total: float) -> float:",
          '    """Calculate the shipping cost."""',
          "",
        ].map((text) => ({ sign: " ", text })),
        ...edit,
        ...["        return 0.0", "", "    return STANDARD_SHIPPING_FEE"].map(
          (text) => ({ sign: " ", text }),
        ),
      ]
    : edit;
  let n = sample ? 12 : 1,
    old = n;
  return (
    <div className="diff">
      <div className="filebar">
        <FileCode2 size={15} />
        <span className="truncate">{p.edit.path}</span>
        <span className="ml-auto green">
          +{edit.filter((r) => r.sign === "+").length}
        </span>
        <span className="red">
          −{edit.filter((r) => r.sign === "-").length}
        </span>
        {expand && (
          <Button
            variant="ghost"
            size="icon"
            onClick={expand}
            aria-label="Expand diff"
          >
            <Maximize2 size={14} />
          </Button>
        )}
      </div>
      <div
        className="code"
        tabIndex={0}
        role="region"
        aria-label="Code changes"
      >
        <div>
          {rows.map(({ sign, text }, i) => (
            <div
              className={sign === "+" ? "added" : sign === "-" ? "removed" : ""}
              key={i}
            >
              <span className="ln">
                {sign === "-" ? old++ : sign === "+" ? n++ : (old++, n++)}
              </span>
              <span className="sign">{sign}</span>
              <Code text={text} />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
export type Action =
  "approve" | "reject" | "cancel" | "recover" | "diff" | "history";
export function Focus({
  run,
  details: d,
  sample,
  reviewer,
  act,
  now,
}: {
  run: Run;
  details: Details;
  sample: boolean;
  reviewer: boolean;
  act: (a: Action) => void;
  now: number;
}) {
  const first = d.events[0]?.metadata;
  const end = d.events.at(-1)?.metadata;
  const elapsed = Math.max(
    0,
    Math.floor(
      (active(run.status) ? now : run.updated) -
        (d.events[0]?.at ?? run.updated),
    ),
  );
  const usage = d.events.findLast((e) => e.metadata.usage?.input_tokens != null)
    ?.metadata.usage;
  const p = d.proposal;
  return (
    <section className="panel focus">
      <div className="focus-title">
        <span className="terminal">
          <Terminal size={19} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2>{title(run, d)}</h2>
            <Badge status={run.status} />
          </div>
          <div className="facts">
            <span>
              <GitBranch size={13} />
              {first?.repository ?? "Repository"}
            </span>
            <b>·</b>
            <span>
              <Box size={13} />
              {first?.model ? names[first.model] : "Scripted"}
            </span>
            <b>·</b>
            <span>
              <Clock3 size={13} />
              {Math.floor(elapsed / 60)}m {elapsed % 60}s
            </span>
            {usage && (
              <span>
                {usage.input_tokens + usage.output_tokens} tokens
                {usage.incomplete ||
                usage.reserved_tokens ||
                run.status === "cancelled" ||
                run.status === "interrupted"
                  ? " (partial)"
                  : ""}{" "}
                / {usage.requests ?? 0} calls
              </span>
            )}
          </div>
        </div>
        <Button
          onClick={() => act("history")}
          variant="ghost"
          size="sm"
          aria-label="View run details"
        >
          <span className="hidden md:inline font-mono text-xs">
            #{run.id.slice(0, 7)}
          </span>
          <PanelRightOpen size={16} />
        </Button>
      </div>
      <div className="workgrid">
        <Timeline events={d.events} run={run} sample={sample} />
        <div className="review">
          <div className="flex justify-between">
            <h3>Code diff</h3>
            {p && (
              <small>
                {sample ? "1 file changed" : "Proposed edit · relative lines"}
              </small>
            )}
          </div>
          {p ? (
            <>
              <Diff proposal={p} sample={sample} expand={() => act("diff")} />
              <div className="actions">
                <span className="flex items-center gap-1.5">
                  <ShieldCheck size={15} />
                  {sample
                    ? "Preview only"
                    : p.expires <= now
                      ? "Approval expired"
                      : "Sandbox only"}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => act("reject")}
                  disabled={!sample && p.expires <= now}
                >
                  Reject
                </Button>
                <Button
                  size="sm"
                  onClick={() => act("approve")}
                  disabled={!sample && p.expires <= now}
                >
                  <Check size={15} />
                  Approve
                </Button>
              </div>
            </>
          ) : (
            <div className="noedit">
              <FileCode2 size={24} />
              <strong>
                {pending(run.status)
                  ? reviewer
                    ? "Proposal unavailable or expired"
                    : "Reviewer access required"
                  : end?.path
                    ? end.path + ":" + end.line
                    : end?.patch_hash
                      ? "Patch hash recorded"
                      : "No pending code changes"}
              </strong>
              {end?.patch_hash && (
                <code className="break-all">{end.patch_hash}</code>
              )}
              {pending(run.status) && (
                <span>
                  Only an authorized reviewer can inspect a pending edit.
                </span>
              )}
              <Button
                size="sm"
                variant="outline"
                onClick={() => act("history")}
              >
                Run details <ChevronRight size={14} />
              </Button>
            </div>
          )}
          {!sample &&
            !success(run.status) &&
            (active(run.status) ||
              pending(run.status) ||
              run.status === "interrupted") && (
              <div className="mt-3 flex justify-end gap-2">
                {run.status === "interrupted" && (
                  <Button size="sm" onClick={() => act("recover")}>
                    Recover
                  </Button>
                )}
                <Button size="sm" variant="ghost" onClick={() => act("cancel")}>
                  Cancel run
                </Button>
              </div>
            )}
        </div>
      </div>
    </section>
  );
}
