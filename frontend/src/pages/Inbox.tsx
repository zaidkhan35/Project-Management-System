import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Mail, ArrowUpRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useApp } from "../lib/context";
import { all, request } from "../services/api";
import type { Row } from "../services/types";
import { dateLabel, errorText, timeLabel } from "../lib/utils";
import { EmptyState, ErrorState, Skeleton, useToast } from "../components/ui";
export default function Inbox() {
  const a = useApp(),
    client = useQueryClient(),
    toast = useToast();
  const [unread, setUnread] = useState(false);
  const pending = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  const key = ["notifications", a.data.user.id];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => all("/notifications", signal),
  });
  const restore = (id: number) =>
    client.setQueryData<Row[]>(key, (old) =>
      old?.map((n) => (n.id === id ? { ...n, read_at: null } : n)),
    );
  useEffect(
    () => () => {
      for (const [id, timer] of pending.current) {
        clearTimeout(timer);
        restore(id);
      }
      pending.current.clear();
    },
    [],
  );
  function mark(id: number) {
    if (pending.current.has(id)) return;
    client.setQueryData<Row[]>(key, (old) =>
      old?.map((n) =>
        n.id === id ? { ...n, read_at: new Date().toISOString() } : n,
      ),
    );
    const timer = setTimeout(async () => {
      pending.current.delete(id);
      try {
        await request(`/notifications/${id}/read`, "PATCH");
        client.invalidateQueries({ queryKey: key });
      } catch (e) {
        restore(id);
        toast(errorText(e), "error");
      }
    }, 6000);
    pending.current.set(id, timer);
    toast("Marked as read. Saving in a few seconds.", "success", () => {
      const timer = pending.current.get(id);
      if (timer) {
        clearTimeout(timer);
        pending.current.delete(id);
        restore(id);
      }
    });
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">A quieter way to stay up to date</span>
          <h1>Inbox</h1>
          <p>Only the updates intended for you.</p>
        </div>
        <label className="check-row">
          <input
            type="checkbox"
            checked={unread}
            onChange={(e) => setUnread(e.target.checked)}
          />
          Unread only
        </label>
      </div>
      <section className="card">
        {query.isPending ? (
          <Skeleton />
        ) : query.error ? (
          <ErrorState error={query.error} retry={() => query.refetch()} />
        ) : query.data?.filter((n) => !unread || !n.read_at).length ? (
          query.data
            .filter((n) => !unread || !n.read_at)
            .map((n) => (
              <article
                className={`notification ${n.read_at ? "" : "unread"}`}
                key={n.id}
              >
                <span className="notification-icon">
                  <Mail size={19} />
                </span>
                <div>
                  <p>{n.message}</p>
                  <small>
                    {dateLabel(n.created_at)} · {timeLabel(n.created_at)} PKT
                  </small>
                </div>
                {n.task_id ? (
                  <Link
                    className="icon-button"
                    aria-label="Open related task"
                    to={`/tasks?task=${n.task_id}`}
                  >
                    <ArrowUpRight size={17} />
                  </Link>
                ) : n.project_id ? (
                  <Link
                    className="icon-button"
                    aria-label="Open related project"
                    to={`/projects/${n.project_id}`}
                  >
                    <ArrowUpRight size={17} />
                  </Link>
                ) : null}
                {!n.read_at && (
                  <button
                    className="button secondary small"
                    onClick={() => mark(n.id)}
                  >
                    <Check size={15} />
                    Mark read
                  </button>
                )}
              </article>
            ))
        ) : (
          <EmptyState
            title="You’re all caught up"
            description="We’ll show new notifications here."
          />
        )}
      </section>
    </>
  );
}
