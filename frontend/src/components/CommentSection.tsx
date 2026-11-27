import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { all, ApiError, request } from "../services/api";
import type { Row } from "../services/types";
import { useApp } from "../lib/context";
import { errorText } from "../lib/utils";
import {
  Avatar,
  EmptyState,
  ErrorState,
  Modal,
  Skeleton,
  useToast,
} from "./ui";
export function relativeTime(value: string) {
  const minutes = Math.round((Date.parse(value) - Date.now()) / 60000);
  const r = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  return Math.abs(minutes) < 60
    ? r.format(minutes, "minute")
    : Math.abs(minutes) < 1440
      ? r.format(Math.round(minutes / 60), "hour")
      : r.format(Math.round(minutes / 1440), "day");
}
export function CommentSection({
  kind,
  id,
  readOnly = false,
  onDirty,
}: {
  kind: "tasks" | "projects";
  id: number;
  readOnly?: boolean;
  onDirty?: (dirty: boolean) => void;
}) {
  const a = useApp(),
    client = useQueryClient(),
    toast = useToast();
  const key = ["discussion", a.data.user.id, kind, id];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => all(`/${kind}/${id}/comments`, signal),
    retry: false,
  });
  const [body, setBody] = useState(""),
    [editing, setEditing] = useState<number | null>(null),
    [deleting, setDeleting] = useState<Row | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const lock = useRef(false);
  useEffect(() => {
    onDirty?.(!!body);
    return () => onDirty?.(false);
  }, [body, onDirty]);
  useEffect(() => {
    if (!body) return;
    const guard = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [body]);
  async function save() {
    if (lock.current || !body.trim()) return;
    lock.current = true;
    setBusy(true);
    setError("");
    await client.cancelQueries({ queryKey: key });
    const previous = client.getQueryData<Row[]>(key);
    const text = body.trim();
    client.setQueryData<Row[]>(key, (old) =>
      editing
        ? (old ?? []).map((c) =>
            c.id === editing ? { ...c, body: text, pending: true } : c,
          )
        : [
            {
              id: -1,
              author_id: a.data.user.id,
              body: text,
              created_at: new Date().toISOString(),
              pending: true,
            },
            ...(old ?? []),
          ],
    );
    try {
      await request(
        editing ? `/comments/${editing}` : `/${kind}/${id}/comments`,
        editing ? "PATCH" : "POST",
        { body: text },
      );
      setBody("");
      setEditing(null);
      toast("Comment saved.");
    } catch (e) {
      client.setQueryData(key, previous);
      setError(
        `${errorText(e)} Your text is kept below. Check the discussion before retrying.`,
      );
    } finally {
      lock.current = false;
      setBusy(false);
      await query.refetch();
    }
  }
  async function remove() {
    if (lock.current || !deleting) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await request(`/comments/${deleting.id}`, "DELETE");
      setDeleting(null);
      toast("Comment deleted.");
      await query.refetch();
    } catch (e) {
      setError(errorText(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState
        error={
          query.error instanceof ApiError && query.error.status === 403
            ? "You don't have access to this discussion. Ask the manager to check project membership."
            : query.error
        }
        retry={() => query.refetch()}
      />
    );
  return (
    <section aria-label="Discussion">
      <h2>Discussion</h2>
      <p className="muted">Visible to managers and current project members.</p>
      {!query.data?.length && (
        <EmptyState
          title="No comments yet. Start the discussion."
          description="Keep updates and questions with this work."
        />
      )}
      {(query.data ?? []).map((c) => (
        <article className="comment" key={c.id}>
          <div className="person">
            <Avatar name={a.person(c.author_id)} size="small" />
            <strong>{a.person(c.author_id)}</strong>
          </div>
          <time
            dateTime={c.created_at}
            title={new Date(c.created_at).toLocaleString()}
          >
            {relativeTime(c.created_at)}
          </time>
          {c.edited_at && <small> · edited</small>}
          {c.pending && <small role="status"> · Saving…</small>}
          <p style={{ whiteSpace: "pre-wrap" }}>{c.body}</p>
          {!readOnly && !c.pending && (
            <div className="heading-actions">
              {c.author_id === a.data.user.id && (
                <button
                  className="text-button"
                  onClick={() => {
                    setEditing(c.id);
                    setBody(c.body);
                    setError("");
                  }}
                >
                  Edit
                </button>
              )}
              {(c.author_id === a.data.user.id ||
                a.data.user.role === "admin_manager") && (
                <button
                  className="text-button danger"
                  onClick={() => {
                    setDeleting(c);
                    setError("");
                  }}
                >
                  Delete
                </button>
              )}
            </div>
          )}
        </article>
      ))}
      {error && (
        <p role="alert" className="field-error">
          {error}{" "}
          <button className="text-button" onClick={() => query.refetch()}>
            Refresh discussion
          </button>
        </p>
      )}
      {!readOnly ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <label className="field">
            {editing ? "Edit your comment" : "Add a comment"}
            <textarea
              required
              maxLength={2000}
              value={body}
              disabled={busy}
              onChange={(e) => setBody(e.target.value)}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                  e.preventDefault();
                  void save();
                }
              }}
            />
          </label>
          <small>Ctrl/⌘ + Enter to post · {body.length}/2000</small>
          <div className="form-actions">
            {editing && (
              <button
                type="button"
                className="button secondary"
                onClick={() => {
                  setEditing(null);
                  setBody("");
                }}
              >
                Cancel edit
              </button>
            )}
            <button className="button primary" disabled={busy || !body.trim()}>
              {busy ? "Saving…" : editing ? "Save comment" : "Post comment"}
            </button>
          </div>
        </form>
      ) : (
        <p className="notice">Archived work is read-only.</p>
      )}
      <Modal
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title="Delete this comment?"
        description="This cannot be undone here."
        busy={busy}
      >
        {error && <p role="alert">{error}</p>}
        <button
          className="button danger secondary"
          disabled={busy}
          onClick={() => void remove()}
        >
          Confirm delete
        </button>
      </Modal>
    </section>
  );
}
