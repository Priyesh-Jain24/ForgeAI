import { useState } from "react";
import { request } from "@/lib/api";
import { Button } from "./ui/button";
type Patch = { revision: number; hash: string; patch: string };
export function PatchHistory({ run }: { run: string }) {
  const [rows, setRows] = useState<Patch[]>([]),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true);
    setRows([]);
    setMessage("");
    try {
      const items = await request<Patch[]>("runs/" + run + "/diffs");
      setRows(items);
      if (!items.length) setMessage("No archived edits for this run.");
    } catch {
      setMessage("Patch history unavailable.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="my-3 min-w-0">
      <Button variant="outline" size="sm" disabled={busy} onClick={load}>
        {busy ? "Loading…" : "View historical diffs"}
      </Button>
      <p role="status">{message}</p>
      <div className="max-h-64 overflow-auto">
        {rows.map((row) => (
          <details key={row.revision} className="mt-2 text-xs">
            <summary className="cursor-pointer">
              Revision {row.revision} · {row.hash.slice(0, 12)} · cumulative
            </summary>
            <pre className="bg-black/40 p-2 overflow-auto">
              {row.patch.split("\n").map((line, i) => (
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
          </details>
        ))}
      </div>
    </div>
  );
}
