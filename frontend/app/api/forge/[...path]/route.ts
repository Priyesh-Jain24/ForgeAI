import "server-only";
import { localRequest, scope } from "@/lib/gateway";
export const dynamic = "force-dynamic";
const reply = (status: number, value: unknown = null) =>
  Response.json(value, {
    status,
    headers: { "Cache-Control": "private, no-store" },
  });
async function handle(
  req: Request,
  ctx: { params: Promise<{ path: string[] }> },
) {
  if (!localRequest(req.headers, req.method)) return reply(403);
  const path = (await ctx.params).path.join("/");
  const operator = process.env.FORGEAI_API_TOKEN;
  const review =
    process.env.FORGEAI_DASHBOARD_REVIEW === "1"
      ? process.env.FORGEAI_REVIEW_TOKEN
      : undefined;
  if (path === "session" && req.method === "GET")
    return reply(200, {
      preview: !operator,
      reviewer: Boolean(operator && review),
    });
  const role = scope(req.method, path);
  if (!role) return reply(404);
  const token = role === "operator" ? operator : review;
  if (!operator || !token) return reply(403);
  const port = process.env.FORGEAI_API_PORT || "8000";
  if (!/^\d{1,5}$/.test(port)) return reply(503);
  const stream = path.endsWith("/events");
  const cursor = req.headers.get("last-event-id") ?? "0";
  if (stream && (!/^\d{1,10}$/.test(cursor) || Number(cursor) > 2147483647))
    return reply(400);
  let body: string | undefined;
  if (req.method !== "GET") {
    const size = Number(req.headers.get("content-length") ?? 0);
    if (
      !Number.isSafeInteger(size) ||
      size < 0 ||
      size > 8192 ||
      req.headers.has("transfer-encoding")
    )
      return reply(413);
    body = await req.text();
    if (Buffer.byteLength(body) > 8192) return reply(413);
    if (
      body &&
      !req.headers.get("content-type")?.startsWith("application/json")
    )
      return reply(415);
  }
  try {
    const host = process.env.FORGEAI_COMPOSE === "1" ? "api" : "127.0.0.1";
    const res = await fetch("http://" + host + ":" + port + "/" + path, {
      method: req.method,
      body,
      headers: {
        ...(stream
          ? { "Last-Event-ID": cursor, Accept: "text/event-stream" }
          : {}),
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.any([
        req.signal,
        AbortSignal.timeout(
          path.startsWith("github/") ? 150000 : stream ? 60000 : 8000,
        ),
      ]),
    });
    if (!res.ok) return reply(res.status);
    if (stream) {
      if (
        !res.body ||
        !res.headers.get("content-type")?.startsWith("text/event-stream")
      )
        return reply(502);
      // Check whole FastAPI frames before forwarding, including split secrets.
      let buffer = "";
      const frames = res.body
        .pipeThrough(new TextDecoderStream())
        .pipeThrough(
          new TransformStream<string, string>({
            transform(chunk, controller) {
              buffer += chunk;
              let boundary;
              while ((boundary = buffer.indexOf("\n\n")) >= 0) {
                const frame = buffer.slice(0, boundary + 2);
                buffer = buffer.slice(boundary + 2);
                if (
                  frame.length > 65536 ||
                  [operator, process.env.FORGEAI_REVIEW_TOKEN].some(
                    (key) => key && frame.includes(key),
                  )
                )
                  throw Error("Unsafe frame");
                controller.enqueue(frame);
              }
              if (buffer.length > 65536) throw Error("Frame too large");
            },
          }),
        )
        .pipeThrough(new TextEncoderStream());
      // Upstream restarts and the bounded stream deadline both end the
      // response cleanly. The browser resumes from its last complete frame.
      const reader = frames.getReader();
      const body = new ReadableStream<Uint8Array>({
        async pull(controller) {
          const result = await reader.read().catch(() => null);
          if (!result || result.done) controller.close();
          else controller.enqueue(result.value);
        },
        cancel() {
          return reader.cancel().catch(() => undefined);
        },
      });
      return new Response(body, {
        headers: {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-store, no-transform",
          "X-Accel-Buffering": "no",
        },
      });
    }
    const data: unknown = await res.json();
    const serialized = JSON.stringify(data);
    if (
      [operator, process.env.FORGEAI_REVIEW_TOKEN].some(
        (v) => v && serialized.includes(v),
      )
    )
      return reply(502);
    return reply(res.status, data);
  } catch {
    return reply(503);
  }
}
export { handle as GET, handle as POST, handle as PUT };
