import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Modal, useToast } from "./ui";
import { request } from "../services/api";
import { errorText } from "../lib/utils";
import type { Row } from "../services/types";
export function ResolveBlocker({ blocker }: { blocker: Row }) {
  const [open, setOpen] = useState(false),
    [note, setNote] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const client = useQueryClient(),
    toast = useToast();
  async function resolve() {
    setBusy(true);
    setError("");
    try {
      await request(`/blockers/${blocker.id}/resolve`, "POST", {
        resolution_note: note,
      });
      await client.invalidateQueries();
      setOpen(false);
      toast(
        "Blocker resolved. The reporter and affected stakeholders have been notified.",
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className="button secondary" onClick={() => setOpen(true)}>
        Resolve
      </button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Resolve this blocker?"
        description="Confirm the obstacle has been removed. This will notify the reporter and affected stakeholders."
        busy={busy}
        dirty={!!note}
      >
        <p>{blocker.description}</p>
        <label>
          Resolution note (required by your reporting policy)
          <textarea
            value={note}
            maxLength={3000}
            onChange={(e) => setNote(e.target.value)}
            placeholder="What changed so work can continue?"
          />
        </label>
        {error && (
          <p role="alert" className="field-error">
            {error} Please retry.
          </p>
        )}
        <div className="form-actions">
          <button
            className="button secondary"
            disabled={busy}
            onClick={() => setOpen(false)}
          >
            Cancel
          </button>
          <button
            className="button primary"
            disabled={busy || !note.trim()}
            onClick={() => void resolve()}
          >
            {busy ? "Resolving…" : "Confirm resolution"}
          </button>
        </div>
      </Modal>
    </>
  );
}
