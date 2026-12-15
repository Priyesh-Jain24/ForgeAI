import {
  models,
  type Workspace,
  type Audit,
  type Run,
  type Proposal,
  type Details,
} from "./api";
export function preview(now: number): Workspace {
  const titles = [
    "Fix shipping fee calculation",
    "Inspect session middleware",
    "Resolve duplicate entries",
    "Find request validators",
    "Update retry handling",
    "Inspect dependency graph",
    "Fix bulk discount rounding",
    "Check module imports",
  ];
  const details: Record<string, Details> = {};
  const runs: Run[] = Array.from({ length: 36 }, (_, i) => {
    const id = (0x8fc3a21 - i * 0x13231).toString(16).padEnd(32, "0");
    const status =
      i === 0
        ? "awaiting-approval"
        : i === 1 || i === 5
          ? "running"
          : [4, 13, 20].includes(i)
            ? "failed"
            : i % 2
              ? "completed"
              : "verified";
    const updated = now - [0, 22, 480, 1190, 1860, 2140][i] || now - i * 14870;
    const repo = [
      "shipping",
      "flask",
      "duplicates",
      "requests",
      "forgeai",
      "django",
      "discount",
    ][i % 7];
    const steps =
      i === 0
        ? [
            "queued",
            "read_file",
            "run_tests",
            "apply_patch",
            "approval_requested",
          ]
        : [
            "queued",
            "read_file",
            "search_text",
            ...(status === "running" ? ["decision_requested"] : ["finished"]),
          ];
    const events: Audit[] = steps.map((name, j) => ({
      seq: j + 1,
      at: updated - [34, 32, 25, 13, 0][j],
      event: ["read_file", "run_tests", "search_text", "apply_patch"].includes(
        name,
      )
        ? "tool_finished"
        : name,
      metadata:
        j === 0
          ? {
              repository: repo,
              kind: i % 2 ? "inspect" : "fix-shipping",
              model: models[0],
            }
          : { action: name, exit_code: name === "run_tests" ? 1 : undefined },
    }));
    const proposal: Proposal | undefined =
      i === 0
        ? {
            expires: now + 3600,
            fingerprint: "preview",
            edit: {
              action: "apply_patch",
              path: "src/shipping.py",
              old: "    if total > FREE_SHIPPING_THRESHOLD:",
              new: "    if total >= FREE_SHIPPING_THRESHOLD:",
            },
          }
        : undefined;
    details[id] = { title: titles[i % titles.length], events, proposal };
    return { id, status, updated, seq: events.length };
  });
  return {
    session: { preview: true, reviewer: false },
    runs,
    model: models[0],
    repos: ["shipping"],
    details,
  };
}
