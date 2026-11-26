import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { useApp } from "../lib/context";
import { all } from "../services/api";
import { today, dateLabel } from "../lib/utils";
import { Calendar } from "../components/Calendar";
import { EmptyState, ErrorState, Skeleton, StatusPill } from "../components/ui";
import { WorkflowMenu } from "../components/WorkflowMenu";
export default function CalendarPage() {
  const a = useApp();
  const [date, setDate] = useState(today());
  const manager = a.data.user.role === "admin_manager";
  const holidays = useQuery({
    queryKey: ["holidays"],
    queryFn: ({ signal }) => all("/holidays", signal),
  });
  const leave = useQuery({
    queryKey: ["leaves", a.data.user.id],
    queryFn: ({ signal }) => all("/leaves", signal),
  });
  const due = a.data.tasks.filter((t) => t.due_at.slice(0, 10) === date);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Leave room for what matters</span>
          <h1>Calendar & leave</h1>
          <p>Deadlines, time away, and coverage in one place.</p>
        </div>
        <div className="heading-actions">
          <WorkflowMenu area="Calendar" />
          <button
            className="button primary"
            onClick={() =>
              a.open(
                manager ? "create_email_leave_request" : "create_leave_request",
                {},
                { start_date: date, end_date: date, leave_type: "full_day" },
              )
            }
          >
            <Plus size={17} />
            {manager ? "Record leave" : "Request leave"}
          </button>
        </div>
      </div>
      <div className="calendar-layout">
        <section className="card">
          <Calendar
            selected={date}
            onSelect={setDate}
            dates={[
              ...a.data.tasks.map((t) => t.due_at.slice(0, 10)),
              ...(holidays.data ?? []).map((h) => h.holiday_date),
            ]}
          />
          {manager && (
            <button
              className="button secondary full"
              onClick={() =>
                a.open("create_holiday", {}, { holiday_date: date })
              }
            >
              Add office holiday
            </button>
          )}
        </section>
        <section className="card">
          <div className="section-heading">
            <h2>{dateLabel(date)}</h2>
            <span className="badge">Pakistan time</span>
          </div>
          {holidays.error ? (
            <ErrorState
              error={holidays.error}
              retry={() => holidays.refetch()}
            />
          ) : (
            holidays.data
              ?.filter((h) => h.holiday_date === date)
              .map((h) => (
                <div className="notice" key={h.id}>
                  {h.name} · Office holiday
                </div>
              ))
          )}
          {due.map((t) => (
            <Link
              className="project-task"
              to={`/tasks?task=${t.id}`}
              key={t.id}
            >
              <span>
                <strong>{t.title}</strong>
                <small>
                  {a.project(t.project_id)} · {a.person(t.assignee_id)}
                </small>
              </span>
              <StatusPill value={t.status} />
            </Link>
          ))}
          {!due.length && (
            <EmptyState
              title="No task deadlines"
              description="Select another day to see its schedule."
            />
          )}
        </section>
      </div>
      <section className="card">
        <div className="section-heading">
          <h2>{manager ? "Leave requests" : "My leave requests"}</h2>
          <button
            className="text-button"
            onClick={() => a.open("list_approved_leaves_on_date", {}, {})}
          >
            Who’s away?
          </button>
        </div>
        {leave.isPending ? (
          <Skeleton />
        ) : leave.error ? (
          <ErrorState error={leave.error} retry={() => leave.refetch()} />
        ) : leave.data?.length ? (
          leave.data.map((l) => (
            <article className="leave-row" key={l.id}>
              <div>
                <strong>{a.person(l.user_id)}</strong>
                <small>
                  {dateLabel(l.start_date)} — {dateLabel(l.end_date)} ·{" "}
                  {l.leave_type.replaceAll("_", " ")}
                </small>
                <p>{l.reason}</p>
              </div>
              <StatusPill value={l.status} />
              {manager && l.status === "pending" && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("decide_leave_request", { leave_id: l.id })
                  }
                >
                  Review request
                </button>
              )}
              {l.status === "pending" && (
                <button
                  className="text-button danger"
                  onClick={() =>
                    a.open("cancel_pending_leave_request", { leave_id: l.id })
                  }
                >
                  Cancel
                </button>
              )}
              {manager && l.status === "approved" && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("extend_leave_request", { leave_id: l.id })
                  }
                >
                  Extend
                </button>
              )}
            </article>
          ))
        ) : (
          <EmptyState
            title="No leave requests"
            description="New requests will appear here."
          />
        )}
      </section>
    </>
  );
}
