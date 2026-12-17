export type Model = "ollama_chat/qwen3:4b" | "ollama_chat/qwen2.5:3b";
export const models: Model[] = [
  "ollama_chat/qwen3:4b",
  "ollama_chat/qwen2.5:3b",
];
export const names: Record<Model, string> = {
  "ollama_chat/qwen3:4b": "Qwen3 4B",
  "ollama_chat/qwen2.5:3b": "Qwen2.5 3B",
};
export type Kind = "demo" | "find" | "inspect" | "fix-shipping";
export type Strategy = "single" | "team";
export type Task = {
  strategy?: Strategy;
  kind: Kind;
  repository: string;
  prompt?: string;
  model?: Model;
};
export type Run = { id: string; seq: number; updated: number; status: string };
export type Audit = {
  seq: number;
  event: string;
  at: number;
  metadata: {
    agent?: "planner" | "researcher" | "coder" | "reviewer" | "tester";
    handoffs?: number;
    kind?: Kind | "repair";
    repository?: string;
    model?: Model;
    action?: string;
    exit_code?: number;
    patch_hash?: string;
    path?: string;
    line?: number;
    usage?: {
      reserved_tokens?: number;
      incomplete?: boolean;
      requests?: number;
      input_tokens: number;
      output_tokens: number;
    };
  };
};
export type Proposal = {
  expires: number;
  fingerprint: string;
  edit: {
    action: "apply_patch" | "create_file";
    path: string;
    old?: string;
    new?: string;
    content?: string;
  };
};
export type Session = { preview: boolean; reviewer: boolean };
export type Details = { events: Audit[]; proposal?: Proposal; title?: string };
export type Workspace = {
  session: Session;
  runs: Run[];
  repos: string[];
  model: Model;
  details: Record<string, Details>;
};
const errors: Record<number, string> = {
  401: "Check the server credentials.",
  403: "This action requires reviewer access.",
  404: "The repository or run was not found.",
  409: "State changed, approval expired or local inference is disabled. Refresh and try again.",
  413: "Task exceeds the request size limit.",
  422: "Check the request fields and remove sensitive text.",
  429: "Queue full. Wait for a slot to open.",
};
export async function request<T>(
  path: string,
  method = "GET",
  data?: unknown,
): Promise<T> {
  const result = await fetch("/api/forge/" + path, {
    method,
    cache: "no-store",
    headers: { "X-ForgeAI": "dashboard", "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!result.ok)
    throw new Error(
      errors[result.status] ??
        "Cannot reach the ForgeAI backend. Check the local API service.",
    );
  return result.json() as Promise<T>;
}
export const api = {
  session: () => request<Session>("session"),
  runs: () => request<Run[]>("runs"),
  repos: () => request<string[]>("repositories"),
  settings: () => request<{ model: Model }>("models"),
  configure: (model: Model) =>
    request<{ model: Model }>("models", "PUT", { model }),
  submit: (task: Task) => request<Run>("tasks", "POST", task),
  status: (id: string) => request<Run>("runs/" + id),
  history: (id: string) => request<Audit[]>("runs/" + id + "/history"),
  proposal: (id: string) => request<Proposal>("runs/" + id + "/approval"),
  decide: (id: string, fingerprint: string, decision: "approve" | "reject") =>
    request<Run>("runs/" + id + "/approval", "POST", { decision, fingerprint }),
  control: (id: string, action: "recover" | "cancel") =>
    request<Run>("runs/" + id + "/" + action, "POST"),
};
export const active = (s: string) => s === "queued" || s === "running";
export const success = (s: string) => s === "verified" || s === "completed";
export const pending = (s: string) => s === "awaiting-approval";
export const kindTitles: Record<Kind, string> = {
  demo: "Shipping repair demo",
  find: "Find source text",
  inspect: "Inspect repository",
  "fix-shipping": "Fix shipping fee calculation",
};
export function title(r: Run, d?: Details) {
  const k = d?.events[0]?.metadata.kind;
  return (
    d?.title ??
    (k === "repair"
      ? "Repair GitHub issue"
      : k
        ? kindTitles[k]
        : "Run " + r.id.slice(0, 8))
  );
}
export function stats(runs: Run[]) {
  const ended = runs.filter(
    (r) =>
      !active(r.status) &&
      !pending(r.status) &&
      !["cancelled", "interrupted"].includes(r.status),
  );
  return [
    runs.length,
    ended.length
      ? Math.round(
          (100 * runs.filter((r) => success(r.status)).length) / ended.length,
        )
      : null,
    runs.filter((r) => active(r.status)).length,
    runs.filter((r) => pending(r.status)).length,
  ];
}
export function changes(p: Proposal) {
  const e = p.edit;
  const rows = (s: string | undefined, sign: string) =>
    s ? s.split("\n").map((text) => ({ sign, text })) : [];
  return [...rows(e.old, "-"), ...rows(e.new ?? e.content, "+")];
}
export function visible(r: Run, d: Details | undefined, q: string) {
  return [r.id, r.status, title(r, d), d?.events[0]?.metadata.repository]
    .join(" ")
    .toLowerCase()
    .includes(q.trim().toLowerCase());
}
