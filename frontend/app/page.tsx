"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  LayoutDashboard,
  PanelLeft,
  History,
  GitPullRequest,
  Settings2,
  Plus,
  Search,
  ChevronRight,
  Bell,
  ArrowRight,
  RefreshCw,
  CalendarDays,
  ChevronDown,
  AlertCircle,
  Box,
  ArrowUpRight,
  Monitor,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogDescription,
} from "@/components/ui/dialog";
import {
  Mark,
  Metrics,
  Badge,
  Diff,
  Focus,
  type Action,
} from "@/components/visuals";
import {
  api,
  active,
  pending,
  names,
  models,
  title,
  visible,
  type Run,
  type Model,
  type Task,
  type Workspace,
} from "@/lib/api";
import { PatchHistory } from "@/components/patch-history";
import { GitHub } from "@/components/github";
import { GitFork } from "lucide-react";
import { RunList } from "@/components/run-list";
import { TaskForm } from "@/components/task-form";
import { follow } from "@/lib/stream";
import { load } from "@/lib/load";

const nav = [
  ["Dashboard", LayoutDashboard],
  ["Run history", History],
  ["Approvals", GitPullRequest],
  ["GitHub", GitFork],
  ["Model settings", Settings2],
] as const;
type Page = (typeof nav)[number][0];
type Modal = Action | "new" | "search" | "setup";
const labels: Record<Modal, string> = {
  new: "New task",
  approve: "Approve edit",
  reject: "Reject edit",
  cancel: "Cancel run",
  recover: "Recover run",
  diff: "Code diff",
  history: "Run details",
  search: "Search runs",
  setup: "Connect FastAPI",
};

const timeOptions = [1, 7, 30, 0];

export default function Dashboard() {
  const [data, setData] = useState<Workspace | null>(null),
    cache = useRef<Workspace | null>(null);
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const [page, setPage] = useState<Page>("Dashboard"),
    [modal, setModal] = useState<Modal | null>(null);
  const [selected, select] = useState(""),
    [collapsed, collapse] = useState(false),
    [mobile, drawer] = useState(false);
  const [query, search] = useState(""),
    [period, setPeriod] = useState(7);
  const [now, setNow] = useState(0),
    [revision, refresh] = useState(0);
  const [draft, setDraft] = useState<Model | null>(null);
  const [fingerprint, bind] = useState("");
  const [target, setTarget] = useState(""),
    [actionError, fail] = useState("");
  const runs = data?.runs ?? [],
    sample = !!data?.session.preview;
  const pendingRuns = runs.filter((r) => pending(r.status));
  const windowRuns = runs.filter(
    (r) => !period || r.updated >= now - period * 86400,
  );
  const focusList =
    page === "Approvals"
      ? pendingRuns
      : page === "Dashboard"
        ? windowRuns
        : runs;
  const current =
    focusList.find((r) => r.id === selected) ??
    focusList.find((r) => pending(r.status)) ??
    focusList.find((r) => active(r.status)) ??
    focusList[0];
  // One worker runs at a time. Keep browser connections free for actions.
  const streamId = sample
    ? undefined
    : (runs.find((r) => r.status === "running")?.id ??
      runs.find((r) => active(r.status))?.id);
  const [connection, setConnection] = useState("Connecting");
  const [pulse, wake] = useState(0);
  useEffect(() => {
    if (!streamId) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const unsubscribe = follow(
      streamId,
      cache.current?.details[streamId]?.events.at(-1)?.seq ?? 0,
      () => {
        if (!timer)
          timer = setTimeout(() => {
            timer = undefined;
            wake((n) => n + 1);
          }, 100);
      },
      setConnection,
    );
    return () => {
      clearTimeout(timer);
      unsubscribe();
    };
  }, [streamId]);
  const chosen = runs.find((r) => r.id === target);
  const detail = data?.details[target];
  const open = useCallback((name: Modal, id = "") => {
    bind(cache.current?.details[id]?.proposal?.fingerprint ?? "");
    setTarget(id);
    fail("");
    setModal(name);
    if (name === "search") search("");
  }, []);
  const jump = (p: Page) => {
    setPage(p);
    drawer(false);
    search("");

    select("");
    setModal(null);
    setDraft(null);
    window.scrollTo(0, 0);
  };
  const pick = (r: Run) => {
    if (page === "Run history") open("history", r.id);
    else {
      select(r.id);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  };
  useEffect(() => {
    let closed = false,
      timer: ReturnType<typeof setTimeout>;
    async function sync() {
      try {
        const next = await load(cache.current, selected);
        if (closed) return;
        cache.current = next;
        setData(next);
        setError("");
        setNow(Math.floor(Date.now() / 1000));
      } catch (err) {
        if (!closed) setError((err as Error).message);
      }
      if (!closed)
        timer = setTimeout(
          sync,
          cache.current?.runs.some((r) => active(r.status)) ? 15000 : 12000,
        );
    }
    void sync();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, [revision, selected, pulse]);
  useEffect(() => {
    if (!streamId) return;
    const timer = setInterval(
      () => setNow(Math.floor(Date.now() / 1000)),
      1000,
    );
    return () => clearInterval(timer);
  }, [streamId]);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (!modal && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        open("search");
      }
      if (e.key === "Escape") drawer(false);
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open, modal]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(""), 3500);
    return () => clearTimeout(t);
  }, [notice]);
  const update = () => refresh((n) => n + 1);

  async function perform(action: Modal | "save", task?: Task) {
    if (!data || busy || error) return;
    if (sample) {
      open("setup");
      return;
    }
    setBusy(true);
    fail("");
    try {
      if (action === "new") {
        if (!task) return;
        const result = await api.submit(task);
        jump("Dashboard");
        select(result.id);

        setNotice("Task queued");
      } else if (action === "save") {
        if (draft) await api.configure(draft);
        setDraft(null);
        setNotice("Model updated");
      } else if (action === "approve" || action === "reject") {
        if (
          !detail?.proposal ||
          detail.proposal.fingerprint !== fingerprint ||
          detail.proposal.expires <= Date.now() / 1000
        )
          throw new Error("Proposal unavailable. Refresh the run.");
        await api.decide(target, fingerprint, action);
        setNotice("Review submitted");
      } else if (action === "cancel" || action === "recover") {
        await api.control(target, action);
        setNotice(action === "cancel" ? "Run cancelled" : "Recovery queued");
      }
      setModal(null);
      update();
    } catch (err) {
      if (action === "save") setNotice((err as Error).message);
      else fail((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const readable = data?.session.reviewer;
  const activeModal =
    modal && ["approve", "reject", "cancel", "recover"].includes(modal);
  return (
    <div
      className={
        "shell " +
        (collapsed ? "collapsed " : "") +
        (mobile ? "mobile-open" : "")
      }
    >
      {mobile && (
        <button
          className="veil"
          aria-label="Hide navigation"
          onClick={() => drawer(false)}
        />
      )}
      <aside>
        <div className="brand">
          <Mark />
          <span>
            Forge<span>AI</span>
          </span>
        </div>
        <nav>
          <small>Workspace</small>
          {nav.map(([name, Icon], i) => (
            <button
              className={page === name ? "selected" : ""}
              key={name}
              title={name}
              onClick={() => jump(name)}
            >
              <Icon size={18} />
              <span>{name}</span>
              {i === 2 && pendingRuns.length > 0 && (
                <em>{pendingRuns.length}</em>
              )}
            </button>
          ))}
        </nav>
        <div className="side-bottom">
          <button
            className="runtime"
            title="Model settings"
            onClick={() => jump("Model settings")}
          >
            <Box size={19} />
            <span>
              {data ? names[data.model] : "Local model"}
              <small>
                <i className={sample || error || !data ? "dim" : ""} />
                Ollama · Local
              </small>
            </span>
            <ChevronRight size={14} />
          </button>
          <button
            className="sidefoot"
            title="Connection details"
            onClick={() => open("setup")}
          >
            <span className="avatar">
              <Monitor size={16} />
            </span>
            <span>
              {sample ? "Preview mode" : "Local workspace"}
              <small>
                {sample
                  ? "Connect API"
                  : readable
                    ? "Reviewer access"
                    : "Operator access"}
              </small>
            </span>
            <ArrowUpRight size={15} />
          </button>
        </div>
      </aside>
      <div className="main">
        <header>
          <Button
            size="icon"
            variant="ghost"
            aria-label="Toggle navigation"
            onClick={() =>
              window.innerWidth <= 850 ? drawer(!mobile) : collapse(!collapsed)
            }
          >
            <PanelLeft size={18} />
          </Button>
          <div className="divider" />
          <span className="crumb">Workspace</span>
          <ChevronRight className="crumb" size={14} />
          <strong>{page}</strong>
          {data && !sample && (
            <span className="preview-label" role="status">
              {error ? "Offline" : streamId ? connection : "Local API"}
            </span>
          )}
          {sample && (
            <button className="preview-label" onClick={() => open("setup")}>
              Preview
            </button>
          )}
          <div className="ml-auto flex items-center gap-3">
            <button
              className="searchBtn"
              aria-label="Search runs"
              onClick={() => open("search")}
            >
              <Search size={15} />
              <span>Search runs...</span>
              <kbd>Ctrl K</kbd>
            </button>
            <Button
              size="icon"
              variant="ghost"
              aria-label="Pending approvals"
              className="relative"
              onClick={() => jump("Approvals")}
            >
              <Bell size={18} />
              {!!pendingRuns.length && <i className="notification" />}
            </Button>
          </div>
        </header>
        <main>
          <div className="heading">
            <h1>{page}</h1>
            <div className="flex gap-2 items-center">
              {page === "Dashboard" && (
                <div className="period">
                  <CalendarDays size={15} />
                  <select
                    value={period}
                    aria-label="Reporting period"
                    onChange={(e) => setPeriod(Number(e.target.value))}
                  >
                    {timeOptions.map((n) => (
                      <option key={n} value={n}>
                        {n === 0
                          ? "Latest 100"
                          : n === 1
                            ? "Last 24 hours"
                            : "Last " + n + " days"}
                      </option>
                    ))}
                  </select>
                  <ChevronDown size={13} />
                </div>
              )}
              {page !== "GitHub" && page !== "Model settings" && (
                <Button
                  className="primary"
                  onClick={() => {
                    open("new");
                  }}
                  disabled={!data}
                >
                  <Plus size={17} />
                  New task
                </Button>
              )}
            </div>
          </div>
          {error && (
            <div className="warn" role="alert">
              <AlertCircle size={17} />
              {error}
              <Button variant="outline" size="sm" onClick={update}>
                <RefreshCw size={14} />
                Retry
              </Button>
            </div>
          )}
          {!data && !error && (
            <div className="skeleton" role="status" aria-label="Loading runs">
              <div />
              <div />
              <div />
            </div>
          )}
          {data && (
            <>
              {page === "Dashboard" && (
                <Metrics
                  sample={sample && period === 7}
                  runs={windowRuns}
                  now={now}
                  period={
                    period ||
                    Math.max(
                      1,
                      Math.ceil((now - (runs.at(-1)?.updated ?? now)) / 86400),
                    )
                  }
                />
              )}
              {page === "GitHub" ? (
                <GitHub
                  data={data}
                  key={String(sample) + String(data.session.reviewer)}
                  submitted={(id) => {
                    jump("Dashboard");
                    select(id);
                    update();
                  }}
                />
              ) : page === "Model settings" ? (
                <section className="panel settings">
                  <h2>Default model</h2>
                  <p>
                    Used for new local inference tasks. Existing runs keep their
                    assigned model.
                  </p>
                  {models.map((m) => (
                    <label className="model-row" key={m}>
                      <Box size={20} />
                      <span>
                        {names[m]}
                        <small>{m}</small>
                      </span>
                      <input
                        type="radio"
                        name="model"
                        checked={(draft ?? data.model) === m}
                        onChange={() => setDraft(m)}
                        disabled={!readable && !sample}
                      />
                    </label>
                  ))}
                  <p>
                    {sample
                      ? "Preview mode. Changes require a connected backend."
                      : !readable
                        ? "Reviewer credentials are required to change the default."
                        : "Models must already be installed in local Ollama."}
                  </p>
                  <Button
                    disabled={busy || !draft || draft === data.model}
                    onClick={() => perform("save")}
                  >
                    Save changes
                  </Button>
                </section>
              ) : (
                <>
                  {page !== "Run history" &&
                    current &&
                    data.details[current.id] && (
                      <Focus
                        run={current}
                        details={data.details[current.id]}
                        sample={sample}
                        reviewer={!!readable}
                        now={now}
                        act={(m) => open(m, current.id)}
                      />
                    )}
                  <RunList
                    key={page}
                    page={page}
                    data={data}
                    focusList={focusList}
                    now={now}
                    pick={pick}
                    details={(id) => open("history", id)}
                    viewAll={() => jump("Run history")}
                    update={update}
                  />
                </>
              )}
            </>
          )}
        </main>
      </div>
      {notice && (
        <div role="status" className="toast">
          {notice}
        </div>
      )}
      <Dialog
        open={!!modal}
        onOpenChange={(v) => {
          if (!v && !busy) {
            setModal(null);
            search("");
          }
        }}
      >
        {modal && (
          <DialogContent
            className={modal === "diff" ? "w-[min(900px,95vw)]" : ""}
          >
            <DialogTitle className="text-lg font-semibold">
              {labels[modal]}
            </DialogTitle>
            <DialogDescription className="description">
              {modal === "setup"
                ? sample
                  ? "This workspace shows example data. No tasks are sent."
                  : "Loopback FastAPI · server-side authorization"
                : modal === "new"
                  ? "Choose a repository and task type."
                  : modal === "search"
                    ? "Search the most recent 100 runs."
                    : chosen
                      ? title(chosen, detail) + " · #" + chosen.id.slice(0, 7)
                      : "Run unavailable"}
            </DialogDescription>
            {modal === "setup" && (
              <div className="space-y-4 text-sm text-zinc-300">
                <p>
                  Run FastAPI on 127.0.0.1:8000. Configure the operator token in
                  the Next.js server environment and restart the dashboard.
                </p>
                <p>
                  See <code>docs/dashboard.md</code> for startup instructions
                  and separate reviewer access. Never enter credentials in the
                  dashboard.
                </p>
                <Button
                  onClick={() => {
                    setModal(null);
                    update();
                  }}
                >
                  Refresh connection
                </Button>
              </div>
            )}
            {modal === "search" && (
              <>
                <input
                  autoFocus
                  type="search"
                  placeholder="Task, repository or run ID"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
                <div className="results">
                  {runs
                    .filter((r) => visible(r, data?.details[r.id], query))
                    .slice(0, 20)
                    .map((r) => (
                      <button
                        key={r.id}
                        onClick={() => {
                          jump("Dashboard");
                          setPeriod(0);
                          select(r.id);
                        }}
                      >
                        {title(r, data?.details[r.id])}
                        <Badge status={r.status} />
                      </button>
                    ))}
                  {!runs.some((r) =>
                    visible(r, data?.details[r.id], query),
                  ) && <p>No matching runs</p>}
                </div>
              </>
            )}
            {modal === "new" && data && (
              <TaskForm
                data={data}
                busy={busy}
                error={error}
                setup={() => open("setup")}
                submit={(task) => void perform("new", task)}
              />
            )}
            {modal === "history" && detail && chosen && (
              <>
                <Badge status={chosen.status} />
                {!sample && data?.session.reviewer && (
                  <PatchHistory key={target} run={target} />
                )}
                <div className="logs">
                  {detail.events.map((e) => (
                    <div key={e.seq}>
                      <span>
                        {e.seq}. {e.event.replaceAll("_", " ")}
                      </span>
                      <code>{JSON.stringify(e.metadata, null, 2)}</code>
                    </div>
                  ))}
                </div>
                <Button
                  className="mt-4"
                  onClick={() => {
                    jump("Dashboard");
                    setPeriod(0);
                    select(target);
                  }}
                >
                  Open run
                  <ArrowRight size={15} />
                </Button>
              </>
            )}
            {modal === "diff" && detail?.proposal && (
              <Diff proposal={detail.proposal} sample={sample} />
            )}
            {activeModal && (
              <div className="space-y-4">
                {modal === "approve" || modal === "reject" ? (
                  detail?.proposal ? (
                    <>
                      <Diff proposal={detail.proposal} sample={sample} />
                      <p>
                        Review the exact change. Approval affects only the
                        disposable workspace.
                      </p>
                    </>
                  ) : (
                    <p>Proposal unavailable</p>
                  )
                ) : (
                  <p>
                    {modal === "cancel"
                      ? "Cancellation is final. In-flight operations may finish."
                      : "Resume the saved checkpoint with its original limits?"}
                  </p>
                )}
                <Button
                  disabled={
                    busy ||
                    !!error ||
                    ((modal === "approve" || modal === "reject") &&
                      !detail?.proposal)
                  }
                  variant={
                    modal === "reject" || modal === "cancel"
                      ? "danger"
                      : "default"
                  }
                  onClick={() => perform(modal)}
                >
                  {sample
                    ? "Connect API to review"
                    : busy
                      ? "Submitting…"
                      : labels[modal]}
                </Button>
              </div>
            )}
            {actionError && (
              <p role="alert" className="mt-4 text-sm text-red-300">
                {actionError}
              </p>
            )}
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}
