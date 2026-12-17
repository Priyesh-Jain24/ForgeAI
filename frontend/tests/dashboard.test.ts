import test from "node:test";
import assert from "node:assert/strict";
import { stats, visible, changes, api, type Run } from "../lib/api";
import { scope, localRequest } from "../lib/gateway";
import { preview } from "../lib/preview";

const id = "a".repeat(32);
test("only approved calls can use server credentials", () => {
  for (const p of [
    "runs",
    "runs/" + id,
    "runs/" + id + "/history",
    "runs/" + id + "/events",
    "models",
    "repositories",
  ])
    assert.equal(scope("GET", p), "operator");
  for (const p of [
    "tasks",
    "runs/" + id + "/cancel",
    "runs/" + id + "/recover",
  ])
    assert.equal(scope("POST", p), "operator");
  for (const verb of ["POST", "GET"])
    assert.equal(scope(verb, "runs/" + id + "/approval"), "reviewer");
  assert.equal(scope("PUT", "models"), "reviewer");
  for (const p of [
    "runs/../models",
    "/models",
    "runs/" + id + "/events/extra",
    "http://evil/",
    "runs/" + id + "%2fapproval",
    "runs/" + id + "/approval?",
    "openapi.json",
    "runs/not-an-id",
  ])
    assert.equal(scope("GET", p), null);
  assert.equal(scope("DELETE", "runs/" + id), null);
});
test("reject foreign origins, rebinding, missing intent and originless writes", () => {
  const h = new Headers({ host: "localhost:3000", "X-ForgeAI": "dashboard" });
  assert(localRequest(h, "GET"));
  assert(!localRequest(h, "POST"));
  h.set("origin", "http://localhost:3000");
  assert(localRequest(h, "PUT"));
  h.set("origin", "http://localhost:3001");
  assert(!localRequest(h, "GET"));
  h.set("host", "evil.test");
  h.set("origin", "http://evil.test");
  assert(!localRequest(h, "POST"));
  h.set("host", "127.0.0.1");
  h.delete("origin");
  h.delete("X-ForgeAI");
  assert(!localRequest(h, "GET"));
});
test("success rate excludes active, cancelled, paused and interrupted tasks", () => {
  const runs = [
    "completed",
    "verified",
    "failed",
    "queued",
    "running",
    "awaiting-approval",
    "interrupted",
    "cancelled",
  ].map((status) => ({ status }) as Run);
  assert.deepEqual(stats(runs), [8, 67, 2, 1]);
  assert.deepEqual(stats([]), [0, null, 0, 0]);
});
test("diff preserves whitespace, empty replacements and new files", () => {
  const p = {
    expires: 20,
    fingerprint: "f",
    edit: {
      action: "apply_patch" as const,
      path: "x.py",
      old: "\told\nline",
      new: "",
    },
  };
  assert.deepEqual(changes(p), [
    { sign: "-", text: "\told" },
    { sign: "-", text: "line" },
  ]);
  assert.deepEqual(
    changes({
      ...p,
      edit: { path: "x.py", action: "create_file", content: " <script>" },
    }),
    [{ sign: "+", text: " <script>" }],
  );
});
test("sample data is marked and searchable by id and alias", () => {
  const d = preview(1797268000),
    r = d.runs[0];
  assert(d.session.preview && !d.session.reviewer);
  assert(visible(r, d.details[r.id], "SHIPPING"));
  assert(visible(r, undefined, r.id.slice(1, 6)));
  assert(!visible(r, d.details[r.id], "abc-secret"));
});
test("approval client transmits only the bound decision and never echoes upstream errors", async (t) => {
  const mock = t.mock.method(
    globalThis,
    "fetch",
    async () => new Response("sensitive details", { status: 409 }),
  );
  await assert.rejects(
    api.decide(id, "fingerprint", "reject"),
    /^Error: State changed.*try again\.$/,
  );
  const [path, options] = mock.mock.calls[0].arguments;
  assert(options && typeof options.body === "string");
  assert.equal(path, "/api/forge/runs/" + id + "/approval");
  assert.deepEqual(JSON.parse(options.body), {
    decision: "reject",
    fingerprint: "fingerprint",
  });
  assert.equal(new Headers(options.headers).has("Authorization"), false);
});

import { decoder, follow } from "../lib/stream";
test("replay tolerates gaps, split frames, duplicates and heartbeats", () => {
  const events: number[] = [];
  const feed = decoder(2, (n) => events.push(n));
  const frame = (n: number) =>
    "id: " +
    n +
    "\nevent: started\ndata: " +
    JSON.stringify({ seq: n, event: "started" }) +
    "\n\n";
  for (const c of ": heartbeat\r\n\r\n" +
    frame(2) +
    frame(4) +
    frame(4) +
    frame(3) +
    frame(7))
    feed(c);
  assert.deepEqual(events, [4, 7]);
  assert.throws(() => feed(frame(8).replace("id: 8", "id: 9")));
});

test("disconnected stream resumes from last complete id and discards repeats", async (t) => {
  const cursors: string[] = [];
  const frame = 'id: 9\nevent: started\ndata: {"seq":9,"event":"started"}\n\n';
  t.mock.method(
    globalThis,
    "fetch",
    async (_url: string, init: RequestInit) => {
      cursors.push(new Headers(init.headers).get("last-event-id")!);
      return new Response(frame + "id: 10\n", {
        headers: { "Content-Type": "text/event-stream" },
      });
    },
  );
  let updates = 0;
  await new Promise<void>((resolve, reject) => {
    const timeout = setTimeout(() => reject(Error("missing reconnect")), 3000);
    const stop = follow(
      id,
      4,
      () => updates++,
      (state) => {
        if (state === "Reconnecting" && cursors.length === 2) {
          clearTimeout(timeout);
          resolve();
        }
      },
    );
    t.after(stop);
  });
  assert.deepEqual(cursors, ["4", "9"]);
  assert.equal(updates, 3); // One unique event plus two EOF reconciliations.
});

test("GitHub gateway separates read and publication roles", () => {
  assert.equal(scope("GET", "github/repositories"), "operator");
  for (const action of ["clone", "tasks"])
    assert.equal(scope("POST", "github/" + action), "operator");
  for (const action of ["prepare", "review"])
    assert.equal(scope("POST", "github/" + action), "reviewer");
  for (const action of ["push", "merge", "review/extra", "../review"])
    assert.equal(scope("POST", "github/" + action), null);
});

test("historical diffs require a reviewer and exact run path", () => {
  assert.equal(scope("GET", "runs/" + id + "/diffs"), "reviewer");
  assert.equal(scope("POST", "runs/" + id + "/diffs"), null);
  assert.equal(scope("GET", "runs/../diffs"), null);
});
