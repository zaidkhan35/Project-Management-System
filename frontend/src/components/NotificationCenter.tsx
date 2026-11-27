import { useState } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useApp } from "../lib/context";
import { request } from "../services/api";
import {
  markAllNotifications,
  markNotification,
  notificationLink,
} from "../services/notifications";
import { EmptyState, ErrorState, Skeleton, useToast } from "./ui";
import { relativeTime } from "./HistoryTimeline";
import { errorText, human } from "../lib/utils";
import type { Row } from "../services/types";
export function NotificationCenter({
  onNavigate,
}: {
  onNavigate?: () => void;
}) {
  const a = useApp(),
    client = useQueryClient(),
    toast = useToast(),
    [unread, setUnread] = useState(false),
    [type, setType] = useState("all"),
    [busy, setBusy] = useState(false);
  const q = useInfiniteQuery({
    queryKey: ["notification-pages", a.data.user.id, unread],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) =>
      request<Row[]>(
        `/notifications?limit=20&offset=${pageParam}&unread_only=${unread}`,
        "GET",
        undefined,
        signal,
      ),
    getNextPageParam: (last, pages) =>
      last.length === 20 ? pages.length * 20 : undefined,
    refetchInterval: 30000,
  });
  const rows = (q.data?.pages.flat() ?? []).filter(
    (n) => type === "all" || n.event_type.startsWith("blocker_"),
  );
  async function mark(id?: number) {
    setBusy(true);
    try {
      if (id) await markNotification(id);
      else await markAllNotifications();
      await Promise.all([
        client.invalidateQueries({ queryKey: ["notification-pages"] }),
        client.invalidateQueries({ queryKey: ["notification-count"] }),
        client.invalidateQueries({ queryKey: ["notification-latest"] }),
      ]);
      toast(id ? "Marked as read." : "All notifications marked as read.");
    } catch (e) {
      toast(errorText(e), "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-label="Notifications">
      <div className="notification-controls">
        <label className="check-row">
          <input
            type="checkbox"
            checked={unread}
            onChange={(e) => setUnread(e.target.checked)}
          />
          Unread only
        </label>
        <label>
          Show{" "}
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="all">All updates</option>
            <option value="blockers">Blockers</option>
          </select>
        </label>
        <button
          className="button secondary"
          disabled={busy}
          onClick={() => void mark()}
        >
          Mark all as read
        </button>
      </div>
      {q.isPending ? (
        <Skeleton />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !rows.length ? (
        <EmptyState
          title="You’re all caught up"
          description={
            type === "blockers"
              ? "No blocker updates in the loaded notifications."
              : "No updates match these filters."
          }
          action={
            <button
              className="button secondary"
              onClick={() => {
                setType("all");
                setUnread(false);
                void q.refetch();
              }}
            >
              Show all updates / Refresh
            </button>
          }
        />
      ) : (
        ["Today", "Earlier"].map((group) => {
          const list = rows.filter(
            (n) =>
              (new Date(n.created_at).toDateString() ===
              new Date().toDateString()
                ? "Today"
                : "Earlier") === group,
          );
          return list.length ? (
            <div key={group}>
              <h3>{group}</h3>
              <ul
                className="notification-list"
                aria-label={`${group} notifications`}
              >
                {list.map((n) => (
                  <li
                    className={`notification ${n.read_at ? "" : "unread"}`}
                    key={n.id}
                  >
                    <div>
                      <small>
                        {human(n.event_type)} {!n.read_at && " · Unread"}
                      </small>
                      <p>{n.message}</p>
                      <time title={new Date(n.created_at).toLocaleString()}>
                        {relativeTime(n.created_at)}
                      </time>
                      <div className="form-actions">
                        {notificationLink(n, a.data.tasks) && (
                          <Link
                            className="text-button"
                            onClick={onNavigate}
                            to={notificationLink(n, a.data.tasks)!}
                          >
                            Open update →
                          </Link>
                        )}
                        {!n.read_at && (
                          <button
                            disabled={busy}
                            className="button secondary small"
                            onClick={() => void mark(n.id)}
                          >
                            Mark read
                          </button>
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ) : null;
        })
      )}
      {q.hasNextPage && (
        <button
          className="button secondary"
          disabled={q.isFetchingNextPage}
          onClick={() => void q.fetchNextPage()}
        >
          {q.isFetchingNextPage ? "Loading…" : "Load more"}
        </button>
      )}
    </section>
  );
}
