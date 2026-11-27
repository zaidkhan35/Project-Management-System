import { all, pooled } from "./api";
import type { Row, Workspace, Choice } from "./types";
import { dateLabel } from "../lib/utils";
// Matches the backend checkpoint: now for today; end of office day for the past.
export function reportingCheckpoint(day: string, now = new Date()): number {
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || day > today)
    throw new Error("Select today or a past reporting date.");
  return day === today
    ? now.getTime()
    : Date.parse(`${day}T23:59:59.999+05:00`);
}
export function ownerAt(history: Row[], checkpoint: number) {
  return history
    .filter((h) => Date.parse(h.changed_at) <= checkpoint)
    .sort((a, b) => b.sequence_number - a.sequence_number)[0];
}
export async function reportTaskChoices(
  w: Workspace,
  day: string,
  signal?: AbortSignal,
): Promise<Choice[]> {
  const checkpoint = reportingCheckpoint(day);
  // Existing APIs expose assignment history to authenticated users. Coverage changes
  // create assignment events, so future planned coverage does not grant ownership.
  const projects = w.projects.filter((p) => p.status !== "archived");
  const groups = await pooled(projects, async (p) => {
    const membership = await all(
      `/projects/${p.id}/members?include_history=true`,
      signal,
    );
    if (
      !membership.some(
        (m) =>
          m.user_id === w.user.id &&
          Date.parse(m.joined_at) <= checkpoint &&
          (!m.left_at || Date.parse(m.left_at) > checkpoint),
      )
    )
      return [];
    const mains = await all(`/projects/${p.id}/tasks`, signal);
    const children = (
      await pooled(mains, (t) => all(`/tasks/${t.id}/subtasks`, signal))
    ).flat();
    return (
      await pooled([...mains, ...children], async (t) => {
        const history = await all(`/tasks/${t.id}/assignments`, signal);
        const assignment = ownerAt(history, checkpoint);
        return assignment?.new_assignee === w.user.id
          ? {
              value: String(t.id),
              label: t.title,
              detail: `${p.name} · Assigned to you on ${dateLabel(day)} · since ${dateLabel(assignment.changed_at)}`,
            }
          : null;
      })
    ).filter(Boolean) as Choice[];
  });
  return groups.flat();
}
