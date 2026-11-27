import { Link } from "react-router-dom";
import { useApp } from "../lib/context";
import {
  useResponsibleBlockers,
  notificationLink,
} from "../services/notifications";
import { ErrorState, Skeleton } from "./ui";
import { relativeTime } from "./HistoryTimeline";
import { ResolveBlocker } from "./ResolveBlocker";
export function BlockingOthers({ compact = false }: { compact?: boolean }) {
  const a = useApp(),
    q = useResponsibleBlockers();
  if (q.isPending) return compact ? null : <Skeleton count={1} />;
  if (q.error)
    return compact ? null : (
      <ErrorState error={q.error} retry={() => q.refetch()} />
    );
  if (compact)
    return q.data.length ? (
      <p className="notice blocking-signal">
        <Link to="/?blocking=me">
          You are responsible for {q.data.length} open blocker
          {q.data.length === 1 ? "" : "s"} · Review blocking others →
        </Link>
      </p>
    ) : null;
  return (
    <section className="card" id="blocking-others">
      <h2>
        Blocking others{" "}
        <span className="tab-count urgent">{q.data.length}</span>
      </h2>
      <p>
        Work waiting for your help. Resolving a blocker does not complete its
        task.
      </p>
      {!q.data.length && (
        <p>
          No open blockers assigned to you.{" "}
          <Link to="/tasks">View your tasks →</Link>
        </p>
      )}
      {q.data.map((b) => (
        <article className="report-entry" key={b.id}>
          <Link
            to={
              notificationLink({ ...b, blocker_id: b.id }, a.data.tasks) ??
              "/projects"
            }
          >
            {b.task_id ? a.task(b.task_id) : a.project(b.project_id)}
          </Link>
          <p>{b.description}</p>
          <small title={new Date(b.created_at).toLocaleString()}>
            Reported {relativeTime(b.created_at)}
          </small>
          <ResolveBlocker blocker={b} />
        </article>
      ))}
    </section>
  );
}
