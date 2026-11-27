import { useQuery } from "@tanstack/react-query";
import { pooled, request } from "./api";
import { useApp } from "../lib/context";
export function useProgress(projectIds: number[]) {
  const a = useApp();
  return useQuery({
    queryKey: ["project-progress", a.data.user.id, projectIds.join(",")],
    queryFn: ({ signal }) =>
      pooled(projectIds, (id) =>
        request(`/projects/${id}/progress`, "GET", undefined, signal),
      ),
    refetchInterval: 30000,
  });
}
export function aggregateProgress(rows: Record<string, any>[]) {
  const total = rows.reduce((n, p) => n + p.main_task_count, 0);
  const done = rows.reduce((n, p) => n + p.completed_main_task_count, 0);
  return {
    total,
    done,
    completion: total ? Math.round((done / total) * 100) : 0,
    average:
      total &&
      !rows.some((p) => p.main_task_count && p.progress_percent == null)
        ? rows.reduce(
            (n, p) => n + (p.progress_percent ?? 0) * p.main_task_count,
            0,
          ) / total
        : null,
    counts: Object.fromEntries(
      ["done", "in_progress", "blocked", "todo"].map((key) => [
        key,
        rows.reduce((n, p) => n + (p.status_counts?.[key] ?? 0), 0),
      ]),
    ),
    blockedIds: rows.flatMap((p) => p.blocked_task_ids ?? []) as number[],
  };
}
