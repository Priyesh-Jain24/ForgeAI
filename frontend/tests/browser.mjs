import { chromium } from "playwright-core";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtemp } from "node:fs/promises";
import { resolve } from "node:path";
import { tmpdir } from "node:os";
import { createServer } from "node:net";
import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";
import { once } from "node:events";
const kids = [];
const port = async () => {
  const server = createServer();
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const value = server.address().port;
  server.close();
  return value;
};
const credentials = {
  FORGEAI_API_TOKEN: randomBytes(24).toString("hex"),
  FORGEAI_REVIEW_TOKEN: randomBytes(24).toString("hex"),
};
const real = process.argv.includes("--live");
const env = {
  ...process.env,
  NEXT_TELEMETRY_DISABLED: "1",
  FORGEAI_LIVE_ENABLED: "0",
  FORGEAI_REPOSITORIES: "{}",
  FORGEAI_MODEL: "ollama_chat/qwen3:4b",
};
delete env.FORGEAI_GITHUB_TOKEN;
delete env.FORGEAI_GITHUB_REPOS;
delete env.FORGEAI_GITHUB_GRADERS;
delete env.FORGEAI_COMPOSE;
delete env.FORGEAI_API_TOKEN;
delete env.FORGEAI_REVIEW_TOKEN;
async function start(cmd, args, config, probe, cwd = process.cwd()) {
  const proc = spawn(cmd, args, {
    windowsHide: true,
    env: config,
    stdio: "inherit",
    cwd,
  });
  kids.push(proc);
  for (let i = 0; i < 100; i++) {
    if (proc.exitCode !== null) throw Error("Server exited early");
    try {
      if ((await fetch(probe)).ok) return proc;
    } catch {}
    await delay(200);
  }
  throw Error("Startup timeout");
}
async function web(config) {
  const p = await port(),
    url = "http://127.0.0.1:" + p;
  const proc = await start(
    process.execPath,
    [
      "node_modules/next/dist/bin/next",
      "start",
      "-H",
      "127.0.0.1",
      "-p",
      String(p),
    ],
    config,
    url,
  );
  return { url, proc };
}
const chrome = await chromium.launch({
  channel: "chrome",
  headless: true,
  env,
});
const page = await chrome.newPage({ viewport: { width: 1360, height: 920 } });
const errors = [];
const responses = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("requestfinished", (r) => {
  if (r.url().includes("/api/forge/") && !r.url().endsWith("/events"))
    responses.push(
      r
        .response()
        .then((res) => res?.text())
        .catch(() => ""),
    );
});
page.setDefaultTimeout(10000);
const button = (name) =>
  page.getByRole("button", { name, exact: true }).first();
const dialog = page.getByRole("dialog");
try {
  const preview = await web(env);
  await page.goto(preview.url);
  await page.getByText("Preview mode").waitFor();
  await page.evaluate(() => document.fonts.ready);
  await delay(500);
  for (const width of [1360, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 850 : 920 });
    await delay(300);
    if (process.env.CAPTURE)
      await page.screenshot({
        path: resolve("..", ".tools", "dashboard-" + width + ".png"),
      });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await button("Toggle navigation").click();
  await button("Run history").click();
  await page
    .getByPlaceholder("Search task, ID or repository")
    .fill("no_such_task");
  await page.getByText("No matching runs").waitFor();
  await page.setViewportSize({ width: 1360, height: 880 });
  await button("Dashboard").click();
  await button("Expand diff").click();
  await dialog.getByText("Code diff").waitFor();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Control+k");
  await dialog.getByPlaceholder("Task, repository or run ID").waitFor();
  await page.keyboard.press("Escape");
  await button("Toggle navigation").click();
  await delay(280);
  assert(await page.locator("aside").evaluate((n) => n.clientWidth < 100));
  await button("Toggle navigation").click();
  await page.goto("about:blank");
  preview.proc.kill();
  console.log("Preview, navigation, search, mobile overflow, diff passed");
  const apiPort = String(await port());
  const db = await mkdtemp(resolve(tmpdir(), "forgeai-dashboard-"));
  const launch = () =>
    start(
      resolve(
        "..",
        ".venv",
        process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
      ),
      [
        "-I",
        "-c",
        'import sys,uvicorn; from pathlib import Path; from forgeai.api import create_app; uvicorn.run(create_app(db=Path(sys.argv[1])/"api.sqlite3"),host="127.0.0.1",port=int(sys.argv[2]),access_log=False,log_level="error")',
        db,
        apiPort,
      ],
      { ...env, ...credentials, FORGEAI_LIVE_ENABLED: real ? "1" : "0" },
      "http://127.0.0.1:" + apiPort + "/openapi.json",
      resolve(".."),
    );
  let api = await launch();
  const operator = await web({
    ...env,
    ...credentials,
    FORGEAI_API_PORT: apiPort,
  });
  const authHeaders = {
    "X-ForgeAI": "dashboard",
    Origin: operator.url,
    "Content-Type": "application/json",
  };
  assert.equal(
    (
      await fetch(operator.url + "/api/forge/models", {
        method: "PUT",
        headers: authHeaders,
        body: JSON.stringify({ model: "ollama_chat/qwen2.5:3b" }),
      })
    ).status,
    403,
  );
  assert.equal(
    (
      await fetch(operator.url + "/api/forge/github/review", {
        method: "POST",
        headers: authHeaders,
        body: "{}",
      })
    ).status,
    403,
  );
  operator.proc.kill();
  const live = await web({
    ...env,
    ...credentials,
    FORGEAI_DASHBOARD_REVIEW: "1",
    FORGEAI_API_PORT: apiPort,
  });
  const base = live.url + "/api/forge/";
  assert.equal((await fetch(base + "runs")).status, 403);
  assert.equal(
    (
      await fetch(base + "tasks", {
        method: "POST",
        headers: {
          "X-ForgeAI": "dashboard",
          Origin: "https://untrusted.invalid",
        },
      })
    ).status,
    403,
  );
  await page.goto(live.url);
  await page.getByText("No runs yet").waitFor();
  if (real) {
    const focus = page.locator(".focus");
    const state = focus.locator(".badge");
    const streams = [];
    page.on("response", (r) => {
      if (r.url().endsWith("/events"))
        console.log("SSE", r.status(), r.request().headers()["last-event-id"]);
    });
    page.on("requestfailed", (r) => {
      if (r.url().endsWith("/events")) console.log("stream disconnected");
    });
    page.on("response", (r) => {
      if (r.url().endsWith("/events") && r.ok()) streams.push(r);
    });
    const submit = async (kind, text) => {
      await button("New task").click();
      await dialog.getByLabel("Task type").selectOption(kind);
      await dialog.getByRole("textbox").fill(text);
      const result = page.waitForResponse((r) => r.url() === base + "tasks");
      await button("Submit task").click();
      const response = await result;
      assert(response.ok(), "submission " + response.status());
      const { id } = await response.json();
      await state.filter({ hasText: /queued|running/ }).waitFor();
      return id;
    };
    const report = async (id) => {
      const events = await page.evaluate(
        async (url) =>
          (await fetch(url, { headers: { "X-ForgeAI": "dashboard" } })).json(),
        base + "runs/" + id + "/history",
      );
      const last = events.at(-1);
      console.log(
        last.event,
        events.length,
        "events",
        Math.round(last.at - events[0].at),
        "s",
        events.findLast((e) => e.metadata.usage)?.metadata.usage,
        events.map((e) => e.metadata.exit_code).filter((x) => x != null),
      );
      assert.equal(events[0].metadata.model, "ollama_chat/qwen3:4b");
      return events;
    };
    const confirm = async (name, label) => {
      await button(name).click();
      await dialog.getByRole("button", { name: label, exact: true }).click();
    };
    const inspect =
      "Find the exact declaration of fee in shipping.py. Read the definition and return its exact declaration and citation.";
    const first = await submit("inspect", inspect);
    await page.getByText("Live", { exact: true }).first().waitFor();
    await confirm("Cancel run", "Cancel run");
    await state.filter({ hasText: "cancelled" }).waitFor();
    await report(first);
    const second = await submit("inspect", inspect);
    await page.getByText("Live", { exact: true }).first().waitFor();
    api.kill();
    await once(api, "exit");
    api = await launch();
    await button("Recover").waitFor({ timeout: 30000 });
    await confirm("Recover", "Recover run");
    await state.filter({ hasText: "completed" }).waitFor({ timeout: 125000 });
    await report(second);
    const id = await submit(
      "fix-shipping",
      "Fix fee in shipping.py so orders at or above the free shipping threshold cost zero and smaller orders pay the existing flat fee. Read the code and reproduce the failure before editing. Make a minimal exact replacement of the faulty return statement using one Python conditional expression. Run tests to verify.",
    );
    await state
      .filter({ hasNotText: /queued|running/ })
      .waitFor({ timeout: 100000 });
    await report(id);
    const patch = await focus.locator(".diff").innerText();
    assert(patch.includes("shipping.py"));
    const added = await focus.locator(".diff .added").allTextContents();
    assert.equal(added.length, 1);
    assert(/^\d+\+\s*return 0 if total >= 50 else 5\s*$/.test(added[0]));
    await confirm("Approve", "Approve edit");
    await state.filter({ hasText: "verified" }).waitFor({ timeout: 95000 });
    const history = await report(id);
    assert(history.some((e) => e.metadata.exit_code === 0));
    const replay = await page.evaluate(
      async (url) =>
        (
          await fetch(url, {
            headers: { "X-ForgeAI": "dashboard", "Last-Event-ID": "3" },
          })
        ).text(),
      base + "runs/" + id + "/events",
    );
    assert.deepEqual(
      Array.from(replay.matchAll(/^id: (\d+)/gm), (m) => Number(m[1])),
      history.filter((e) => e.seq > 3).map((e) => e.seq),
    );
    assert(
      Object.values(credentials).every((secret) => !replay.includes(secret)),
    );
    assert(streams.length >= 4);
    console.log(
      "Verified browser repair, recovery, cancellation and replay",
      streams.length,
      "streams",
    );
  } else {
    await button("GitHub").click();
    await button("Discover repositories").click();
    await page
      .getByText("No repositories configured on the API server.")
      .waitFor();
    const repo = "forge-test/fees",
      run = "d".repeat(32),
      fingerprint = "f".repeat(64);
    const responsesByPath = {
      publications: [],
      repositories: [repo],
      clone: {
        alias: "gh-fixture",
        sha: "e".repeat(40),
        issues: [
          { number: 7, title: "Fix fee", body: "Boundary", fingerprint },
        ],
      },
      prepare: {
        run,
        repo,
        fingerprint,
        title: "Fix issue #7",
        body: "Refs #7",
        branch: "forgeai-test",
        base: "main",
        commit: "a".repeat(40),
        sha: "b".repeat(40),
        diff: "+return 0 if total >= 50 else 5",
        expires: Date.now() / 1000 + 600,
      },
      review: { url: "https://github.com/forge-test/fees/pull/8" },
    };
    let approvals = 0;
    await page.route("**/api/forge/github/*", async (route) => {
      const op = route.request().url().split("/").at(-1);
      if (op === "review") {
        assert.deepEqual(route.request().postDataJSON(), {
          run,
          fingerprint,
          decision: "publish",
        });
        approvals++;
      }
      await route.fulfill({ json: responsesByPath[op] });
    });
    await page.route("**/api/forge/runs", (route) =>
      route.fulfill({
        json: [
          { id: run, status: "verified", seq: 1, updated: Date.now() / 1000 },
        ],
      }),
    );
    await page.route("**/api/forge/runs/" + run + "/history", (route) =>
      route.fulfill({
        json: [
          {
            seq: 1,
            at: Date.now() / 1000,
            event: "queued",
            metadata: {
              kind: "repair",
              repository: "gh-fixture",
              agent: "reviewer",
              handoffs: 7,
            },
          },
        ],
      }),
    );
    await page.reload();
    await page.getByLabel("Agent activity").getByText("7 decisions").waitFor();
    await page.route("**/api/forge/runs/" + run + "/diffs", (route) =>
      route.fulfill({
        json: [{ revision: 1, hash: "a".repeat(64), patch: "+archived edit" }],
      }),
    );
    await button("View run details").click();
    await button("View historical diffs").click();
    await page.getByText(/Revision 1 ·/).click();
    await page.getByText("+archived edit").waitFor();
    await page.keyboard.press("Escape");
    await button("New task").click();
    await dialog.getByLabel("Task type").selectOption("fix-shipping");
    await dialog.getByLabel("Coding strategy").selectOption("team");
    await page.keyboard.press("Escape");
    await button("GitHub").click();
    await button("Discover repositories").click();
    await page.getByLabel("GitHub repository").selectOption(repo);
    await button("Clone and list issues").click();
    await page.getByText("#7 Fix fee").waitFor();
    await page.getByLabel("Coding strategy").selectOption("team");
    await button("Prepare local commit").click();
    await page.getByText("+return 0 if total >= 50 else 5").waitFor();
    assert.equal(approvals, 0);
    await button("Approve push and draft PR").click();
    await page.getByText("View draft pull request").waitFor();
    assert.equal(approvals, 1);
    await page.unrouteAll({ behavior: "wait" });
    await page.reload();
    await page.getByText("No runs yet").waitFor();
    console.log(
      "Mock GitHub discovery, issue listing, commit review and explicit draft approval passed",
    );
    await button("New task").click();
    await dialog.getByLabel("Task type").selectOption("find");
    await dialog.getByRole("textbox").fill("def fee");
    await button("Submit task").click();
    await page.getByText("shipping.py:1").waitFor();
    await button("New task").click();
    await dialog.getByLabel("Task type").selectOption("demo");
    await button("Submit task").click();
    await button("Reject").waitFor();
    await button("Reject").click();
    await dialog.getByRole("button", { name: "Reject edit" }).click();
    await page.getByText("Edit rejected").waitFor();
    await button("Model settings").click();
    await page.getByText("Qwen2.5 3B", { exact: false }).first().click();
    await button("Save changes").click();
    await page.getByText("Model updated").waitFor();
  }
  assert(!errors.length, errors.join("\n"));
  console.log("Checking finite responses");
  const output =
    (
      await Promise.race([
        Promise.all(responses),
        delay(5000, null, { ref: false }).then(() => {
          throw Error("Completed response capture timed out");
        }),
      ])
    ).join("") + (await page.content());
  assert(
    Object.values(credentials).every((secret) => !output.includes(secret)),
  );
  console.log("Credentials checked");
  api.kill();
  await button("Run history").click();
  await button("Refresh").click();
  await page
    .getByText("Cannot reach the ForgeAI backend.", { exact: false })
    .waitFor();
  console.log(
    real
      ? "Live credential isolation and outage passed"
      : "FastAPI empty state, task, approval rejection, model change, CSRF, credential checks and outage passed",
  );
} finally {
  for (const child of kids)
    if (child.exitCode === null && !child.killed) child.kill();
  await chrome.close();
}
