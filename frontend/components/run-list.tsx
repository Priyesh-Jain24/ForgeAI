import { useState } from "react";
import {
  GitBranch,
  FileCode2,
  ArrowRight,
  MoreHorizontal,
  RefreshCw,
  Terminal,
} from "lucide-react";
import { Button } from "./ui/button";
import { Badge, relative } from "./visuals";
import { visible, title, type Workspace, type Run } from "@/lib/api";
export function RunList({
  data,
  page,
  focusList,
  now,
  pick,
  viewAll,
  details,
  update,
}: {
  data: Workspace;
  page: string;
  focusList: Run[];
  now: number;
  pick: (r: Run) => void;
  viewAll: () => void;
  details: (id: string) => void;
  update: () => void;
}) {
  const [filter, setFilter] = useState("all"),
    [limit, more] = useState(10),
    [query, search] = useState("");
  const runs = data.runs;
  const allMatches = focusList.filter(
    (r) =>
      (filter === "all" || r.status === filter) &&
      visible(r, data?.details[r.id], query),
  );
  const rows =
    page === "Dashboard"
      ? focusList.slice(0, 5)
      : page === "Approvals"
        ? focusList
        : allMatches.slice(0, limit);
  return (
    <section className="panel history">
      <div className="table-head">
        <h2>
          {page === "Dashboard"
            ? "Recent runs"
            : page === "Approvals"
              ? "Pending reviews"
              : "All runs"}
        </h2>
        {page === "Dashboard" ? (
          <Button variant="ghost" size="sm" onClick={() => viewAll()}>
            View all
            <ArrowRight size={14} />
          </Button>
        ) : (
          <Button
            size="icon"
            variant="ghost"
            aria-label="Refresh"
            onClick={update}
          >
            <RefreshCw size={15} />
          </Button>
        )}
      </div>
      {page === "Run history" && (
        <div className="filters">
          <input
            placeholder="Search task, ID or repository"
            aria-label="Filter runs"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <select
            aria-label="Filter status"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="all">All statuses</option>
            {[...new Set(runs.map((r) => r.status))].map((s) => (
              <option key={s} value={s}>
                {s.replaceAll("-", " ")}
              </option>
            ))}
          </select>
        </div>
      )}
      {!rows.length ? (
        <div className="noedit">
          <Terminal />
          <h3>
            {page === "Approvals"
              ? "No approvals pending"
              : runs.length
                ? "No matching runs"
                : "No runs yet"}
          </h3>
          <span>
            {page === "Approvals"
              ? "Proposed edits will appear here."
              : runs.length
                ? "Try another filter or period."
                : "Submit your first task to start a timeline."}
          </span>
        </div>
      ) : (
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Task</th>
                <th>Repository</th>
                <th>Status</th>
                <th>Updated</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={() => pick(r)}>
                  <td>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        pick(r);
                      }}
                    >
                      <FileCode2 size={16} />
                      {title(r, data.details[r.id])}
                    </button>
                  </td>
                  <td>
                    <span>
                      <GitBranch size={14} />
                      {data.details[r.id]?.events[0]?.metadata.repository}
                    </span>
                  </td>
                  <td>
                    <Badge status={r.status} />
                  </td>
                  <td>
                    <span>{relative(now - r.updated)}</span>
                  </td>
                  <td>
                    <Button
                      size="icon"
                      aria-label={"Details " + r.id.slice(0, 7)}
                      variant="ghost"
                      onClick={(e) => {
                        e.stopPropagation();
                        details(r.id);
                      }}
                    >
                      <MoreHorizontal size={17} />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {page === "Run history" && allMatches.length > limit && (
        <Button
          variant="ghost"
          className="m-3"
          onClick={() => more((n) => n + 10)}
        >
          Load more
        </Button>
      )}
    </section>
  );
}
