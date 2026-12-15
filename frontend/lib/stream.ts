// FastAPI assigns monotonic SQLite sequence numbers, possibly with gaps.
export function decoder(after: number, accept: (seq: number) => void) {
  let pending = "",
    cursor = after;
  return (chunk: string) => {
    pending = (pending + chunk).replace(/\r\n/g, "\n");
    let n;
    while ((n = pending.indexOf("\n\n")) >= 0) {
      const frame = pending.slice(0, n);
      pending = pending.slice(n + 2);
      if (frame.startsWith(":")) continue;
      const seq = Number(/^id: (\d+)$/m.exec(frame)?.[1]);
      const payload = JSON.parse(/^data: (.+)$/m.exec(frame)?.[1] ?? "null");
      if (
        !Number.isSafeInteger(seq) ||
        seq !== payload?.seq ||
        payload.event !== /^event: (.+)$/m.exec(frame)?.[1] ||
        typeof payload.event !== "string"
      )
        throw Error("Invalid event");
      if (seq > cursor) {
        cursor = seq;
        accept(seq);
      }
    }
    if (pending.length > 65536) throw Error("Oversized event");
  };
}
export function follow(
  id: string,
  after: number,
  refresh: () => void,
  status: (s: string) => void,
) {
  const stop = new AbortController();
  let cursor = after,
    delay = 500,
    timer: ReturnType<typeof setTimeout>;
  async function connect() {
    if (stop.signal.aborted) return;
    const attempt = new AbortController();
    try {
      const response = await fetch("/api/forge/runs/" + id + "/events", {
        headers: { "X-ForgeAI": "dashboard", "Last-Event-ID": String(cursor) },
        cache: "no-store",
        signal: AbortSignal.any([
          stop.signal,
          attempt.signal,
          AbortSignal.timeout(70000),
        ]),
      });
      if (
        !response.ok ||
        !response.body ||
        !response.headers.get("content-type")?.startsWith("text/event-stream")
      )
        throw Error();
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      const receive = decoder(cursor, (seq) => {
        cursor = seq;
        delay = 500;
        refresh();
      });
      status("Live");
      while (!stop.signal.aborted) {
        const { done, value } = await reader.read();
        if (done) break;
        receive(value);
      }
    } catch {
      /* Reconcile via authenticated snapshot even on transport failure. */
    } finally {
      attempt.abort();
    }
    if (stop.signal.aborted) return;
    status("Reconnecting");
    refresh();
    timer = setTimeout(connect, delay);
    delay = Math.min(delay * 2, 10000);
  }
  queueMicrotask(() => {
    if (!stop.signal.aborted) status("Connecting");
  });
  void connect();
  return () => {
    stop.abort();
    clearTimeout(timer);
  };
}
