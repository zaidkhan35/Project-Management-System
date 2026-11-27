import type { Row } from "../services/types";
import { useApp } from "../lib/context";
import { human, dateLabel } from "../lib/utils";
import { StatusPill, EmptyState } from "./ui";
export function RecordDetails({ value }: { value: any }) {
  const a = useApp();
  if (value === null || value === undefined)
    return <span className="muted">Not set</span>;
  if (Array.isArray(value))
    return value.length ? (
      <div className="record-list">
        {value.map((v, i) => (
          <RecordDetails key={i} value={v} />
        ))}
      </div>
    ) : (
      <EmptyState title="Nothing to show yet" />
    );
  if (typeof value !== "object") return <span>{String(value)}</span>;
  const r = value as Row;
  const refs: Record<string, string> = {
    project_id: a.project(r.project_id),
    task_id: a.task(r.task_id),
    user_id: a.person(r.user_id),
    employee_id: r.employee_name ?? a.person(r.employee_id),
    assignee_id: a.person(r.assignee_id),
    reviewer_id: a.person(r.reviewer_id),
    author_id: a.person(r.author_id),
    new_assignee: a.person(r.new_assignee),
    changed_by: a.person(r.changed_by),
    submitted_by: a.person(r.submitted_by),
    responsible_user_id: a.person(r.responsible_user_id),
  };
  return (
    <article className="record-detail">
      <dl>
        {Object.entries(r)
          .filter(
            ([k]) =>
              k !== "id" &&
              !k.endsWith("_id") &&
              k !== "token" &&
              !["new_assignee", "changed_by", "submitted_by"].includes(k),
          )
          .map(([k, v]) => (
            <div key={k}>
              <dt>{human(k)}</dt>
              <dd>
                {k === "status" || k === "requirement_state" ? (
                  <StatusPill value={String(v)} />
                ) : typeof v === "object" ? (
                  <RecordDetails value={v} />
                ) : typeof v === "boolean" ? (
                  v ? (
                    "Yes"
                  ) : (
                    "No"
                  )
                ) : k.endsWith("_at") || k.endsWith("_date") ? (
                  dateLabel(v as string)
                ) : (
                  String(v ?? "Not set")
                )}
              </dd>
            </div>
          ))}
        {Object.entries(refs)
          .filter(([k]) => r[k] != null)
          .map(([k, v]) => (
            <div key={k}>
              <dt>{human(k.replace("_id", ""))}</dt>
              <dd>{v}</dd>
            </div>
          ))}
      </dl>
      {r.token && (
        <p className="notice">
          Local testing invitation:{" "}
          <button
            className="text-button"
            onClick={() =>
              navigator.clipboard.writeText(
                `${location.origin}/accept-invitation#token=${r.token}`,
              )
            }
          >
            Copy invitation link
          </button>
        </p>
      )}
    </article>
  );
}
