import { useEffect } from "react";
import { ResolveBlocker } from "./ResolveBlocker";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { all } from "../services/api";
import { useApp } from "../lib/context";
import { dateLabel } from "../lib/utils";
import { EmptyState, ErrorState, Skeleton, StatusPill } from "./ui";
export function BlockerSection({
  kind,
  id,
  readOnly = false,
}: {
  kind: "tasks" | "projects";
  id: number;
  readOnly?: boolean;
}) {
  const [params] = useSearchParams();
  const a = useApp(),
    manager = a.data.user.role === "admin_manager";
  const q = useQuery({
    queryKey: ["blockers", a.data.user.id, kind, id],
    queryFn: ({ signal }) => all(`/${kind}/${id}/blockers`, signal),
    retry: false,
  });
  useEffect(() => {
    if (q.data && params.get("blocker"))
      document
        .getElementById(`blocker-${params.get("blocker")}`)
        ?.scrollIntoView({ block: "nearest" });
  }, [q.data, params.get("blocker")]);
  if (q.isPending) return <Skeleton />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const context = kind === "tasks" ? { task_id: id } : { project_id: id };
  return (
    <section>
      <div className="section-heading">
        <h2>Blockers ({q.data.length})</h2>
        {!readOnly && (kind === "tasks" || manager) && (
          <button
            className="button primary"
            onClick={() =>
              a.open(
                kind === "tasks"
                  ? "create_task_blocker"
                  : "create_project_blocker",
                context,
              )
            }
          >
            Report blocker
          </button>
        )}
      </div>
      <p>
        A blocker records a problem preventing progress. Resolving it does not
        complete the task.
      </p>
      {!q.data.length && (
        <EmptyState
          title="No blockers reported"
          description="Report a problem here when work needs help."
        />
      )}
      {["open", "resolved"].map((status) => (
        <details
          key={status}
          open={
            status === "open" ||
            q.data.some(
              (b) =>
                String(b.id) === params.get("blocker") && b.status === status,
            )
          }
        >
          <summary>
            {status === "open" ? "Open blockers" : "Resolved"} (
            {q.data.filter((b) => b.status === status).length})
          </summary>
          {q.data
            .filter((b) => b.status === status)
            .map((b) => (
              <article
                className={`report-entry ${String(b.id) === params.get("blocker") ? "highlight-blocker" : ""}`}
                id={`blocker-${b.id}`}
                key={b.id}
              >
                <StatusPill value={b.status} />
                <p>{b.description}</p>
                <small>
                  Reported by {a.person(b.reported_by)} · Responsible:{" "}
                  {a.person(b.responsible_user_id)} · Since{" "}
                  {dateLabel(b.created_at)}
                </small>
                {b.resolution_note && <p>{b.resolution_note}</p>}
                {!readOnly && b.status === "open" && (
                  <div className="form-actions">
                    {(manager ||
                      (b.responsible_user_id === a.data.user.id &&
                        a.data.user.seniority === "senior")) && (
                      <ResolveBlocker blocker={b} />
                    )}
                    {manager && (
                      <button
                        className="button secondary"
                        onClick={() =>
                          a.open("reassign_blocker", {
                            ...context,
                            blocker_id: b.id,
                          })
                        }
                      >
                        Change responsible person
                      </button>
                    )}
                  </div>
                )}
              </article>
            ))}
        </details>
      ))}
    </section>
  );
}
