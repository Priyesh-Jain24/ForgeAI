// Only these operations may carry the dashboard's server-side credentials.
export function scope(method: string, path: string) {
  if (method === "GET" && /^runs\/[a-f0-9]{32}\/diffs$/.test(path))
    return "reviewer";
  if (method === "GET" && path === "github/publications") return "reviewer";
  if (method === "GET" && path === "github/repositories") return "operator";
  if (method === "POST" && ["github/clone", "github/tasks"].includes(path))
    return "operator";
  if (method === "POST" && ["github/prepare", "github/review"].includes(path))
    return "reviewer";
  if (
    method === "GET" &&
    (/^(repositories|runs|models)$/.test(path) ||
      /^runs\/[a-f0-9]{32}(\/(history|events))?$/.test(path))
  )
    return "operator";
  if (
    method === "POST" &&
    (path === "tasks" || /^runs\/[a-f0-9]{32}\/(cancel|recover)$/.test(path))
  )
    return "operator";
  if (
    (method === "PUT" && path === "models") ||
    (["GET", "POST"].includes(method) &&
      /^runs\/[a-f0-9]{32}\/approval$/.test(path))
  )
    return "reviewer";
  return null;
}
export function localRequest(headers: Headers, method: string) {
  const host = headers.get("host") ?? "";
  const origin = headers.get("origin");
  return (
    /^(localhost|127\.0\.0\.1)(:\d{1,5})?$/.test(host) &&
    headers.get("x-forgeai") === "dashboard" &&
    ((!origin && method === "GET") || origin === "http://" + host)
  );
}
