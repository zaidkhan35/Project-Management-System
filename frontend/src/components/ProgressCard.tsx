import { Link } from "react-router-dom";
import { useProgress, aggregateProgress } from "../services/progress";
import { ErrorState, Skeleton } from "./ui";
export function ProgressCard({
  projectIds,
  scope,
  onBlocked,
}: {
  projectIds: number[];
  scope: string;
  onBlocked?: (ids: number[]) => void;
}) {
  const q = useProgress(projectIds);
  if (q.isPending) return <Skeleton />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const p = aggregateProgress(q.data);
  const labels = {
    done: "Done",
    in_progress: "In progress",
    blocked: "Blocked",
    todo: "To do",
  };
  return (
    <section className="progress-card" aria-label="Project progress">
      <h2>Project progress</h2>
      <p className="card-footnote">{scope}</p>
      <strong className="progress-headline">
        {p.done} of {p.total} main tasks completed ({p.completion}%)
      </strong>
      <div
        className="progress-segments"
        aria-label={`${p.completion}% completed`}
      >
        {Object.entries(labels).map(([key, label]) => (
          <span
            key={key}
            className={`segment-${key}`}
            style={{
              width: `${p.total ? (p.counts[key] / p.total) * 100 : 0}%`,
            }}
            title={`${label}: ${p.counts[key]}`}
          />
        ))}
      </div>
      <div className="progress-legend">
        {Object.entries(labels).map(([key, label]) => (
          <span key={key}>
            <i className={`segment-${key}`} />
            {label} <strong>{p.counts[key]}</strong>
          </span>
        ))}
      </div>
      <p>
        <strong title="Sum of the latest progress percentage of each non-archived main task, divided by the number of those tasks. This includes unfinished work.">
          Average task progress:{" "}
          {p.average == null ? "No tasks yet" : `${p.average.toFixed(1)}%`} ⓘ
        </strong>
      </p>
      <p className="card-footnote">
        Based on {p.total} non-archived main tasks. Subtasks are not counted.
        Completion counts only tasks marked Done; the average includes partial
        work.
      </p>
      {!!p.blockedIds.length && onBlocked && (
        <button
          className="button secondary"
          onClick={() => onBlocked(p.blockedIds)}
        >
          Blocked: {p.blockedIds.length} →
        </button>
      )}
      {!p.total && (
        <Link className="text-button" to="/projects">
          Browse projects to add or find work →
        </Link>
      )}
    </section>
  );
}
