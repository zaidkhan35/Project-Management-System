import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApp } from "../lib/context";
import { all } from "../services/api";
import { dateLabel, human } from "../lib/utils";
import { Avatar, EmptyState, ErrorState, Skeleton } from "./ui";
import type { Row } from "../services/types";
export function relativeTime(value: string) {
  const minutes = Math.max(
    0,
    Math.floor((Date.now() - Date.parse(value)) / 60000),
  );
  return minutes < 1
    ? "Just now"
    : minutes < 60
      ? `${minutes}m ago`
      : minutes < 1440
        ? `${Math.floor(minutes / 60)}h ago`
        : `${Math.floor(minutes / 1440)}d ago`;
}
export function HistoryTimeline({
  taskId,
  projectId,
}: {
  taskId?: number;
  projectId?: number;
}) {
  const a = useApp(),
    [filter, setFilter] = useState("all"),
    [limit, setLimit] = useState(20);
  const q = useQuery({
    queryKey: ["timeline", a.data.user.id, taskId, projectId],
    queryFn: async ({ signal }) => {
      if (projectId)
        return (await all(`/projects/${projectId}/scope-history`, signal)).map(
          (r) => ({
            ...r,
            kind: "scope",
            at: r.created_at,
            actor: r.changed_by,
            sentence: human(r.event_type),
            note: r.reason,
          }),
        );
      const [progress, assignments, submissions] = await Promise.all(
        ["progress", "assignments", "submissions"].map((kind) =>
          all(`/tasks/${taskId}/${kind}`, signal),
        ),
      );
      const sorted = [...progress].sort(
        (a, b) => a.sequence_number - b.sequence_number,
      );
      return [
        ...sorted.map((r, i) => ({
          ...r,
          kind: "progress",
          at: r.changed_at,
          actor: r.changed_by,
          sentence: `updated progress to ${r.progress_percent}%.`,
          delta: i
            ? `${sorted[i - 1].progress_percent}% → ${r.progress_percent}%`
            : `Initial progress: ${r.progress_percent}%`,
          note: r.reason,
        })),
        ...assignments.map((r) => ({
          ...r,
          kind: "assignments",
          at: r.changed_at,
          actor: r.changed_by,
          sentence: `assigned this task to ${a.person(r.new_assignee)}.`,
          note: r.reason,
        })),
        ...submissions.flatMap((r) => [
          {
            ...r,
            kind: "submissions",
            at: r.submitted_at,
            actor: r.submitted_by,
            sentence: "submitted work.",
            note: r.submission_note,
          },
          ...(r.review
            ? [
                {
                  ...r.review,
                  kind: "submissions",
                  at: r.review.reviewed_at,
                  actor: r.review.reviewer_id,
                  sentence: `reviewed the submission: ${human(r.review.decision)}.`,
                  note: r.review.feedback,
                },
              ]
            : []),
        ]),
      ];
    },
  });
  const rows = (q.data ?? [])
    .filter((r: Row) => filter === "all" || r.kind === filter)
    .sort((a: Row, b: Row) => Date.parse(b.at) - Date.parse(a.at));
  let date = "";
  return (
    <section>
      <h2>{projectId ? "Progress & scope history" : "Task history"}</h2>
      {projectId && (
        <p>
          Scope events record changes to the work included. Earlier totals were
          not stored, so historical before-and-after percentages are
          unavailable.
        </p>
      )}
      {!projectId && (
        <div className="timeline-filters" aria-label="History filters">
          {[
            ["all", "All"],
            ["progress", "Progress"],
            ["assignments", "Assignments"],
            ["submissions", "Submissions & feedback"],
          ].map(([id, label]) => (
            <button
              key={id}
              className="button secondary"
              aria-pressed={filter === id}
              onClick={() => {
                setFilter(id);
                setLimit(20);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {q.isPending ? (
        <Skeleton />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !rows.length ? (
        <EmptyState
          title={
            filter === "all"
              ? "No history yet"
              : `No ${filter === "assignments" ? "assignment changes" : filter} yet`
          }
          description="Saved activity will appear here."
          action={
            <button className="button secondary" onClick={() => q.refetch()}>
              Refresh history
            </button>
          }
        />
      ) : (
        <ol className="history-timeline">
          {rows.slice(0, limit).map((r: Row, i) => {
            const label =
              new Date(r.at).toDateString() === new Date().toDateString()
                ? "Today"
                : dateLabel(r.at);
            const heading = label !== date;
            date = label;
            return (
              <li key={`${r.kind}-${r.id}-${i}`}>
                {heading && <h3>{label}</h3>}
                <article>
                  <Avatar name={a.person(r.actor)} />
                  <div>
                    <p>
                      <strong>{a.person(r.actor)}</strong> {r.sentence}
                    </p>
                    <time
                      dateTime={r.at}
                      title={new Date(r.at).toLocaleString()}
                    >
                      {relativeTime(r.at)}
                    </time>
                    {r.delta && <span className="tab-count">{r.delta}</span>}
                    {r.note && <blockquote>{r.note}</blockquote>}
                    {r.kind === "submissions" &&
                      !r.review &&
                      r.submitted_at && (
                        <small>
                          {r.is_late
                            ? "Submitted after the deadline"
                            : "Submitted on time"}{" "}
                          · Review feedback appears as a separate event when
                          available.
                        </small>
                      )}
                  </div>
                </article>
              </li>
            );
          })}
        </ol>
      )}
      {rows.length > limit && (
        <button
          className="button secondary"
          onClick={() => setLimit((n) => n + 20)}
        >
          Load more
        </button>
      )}
    </section>
  );
}
