import { useQuery } from "@tanstack/react-query";
import { all, request } from "./api";
import { useApp } from "../lib/context";
import type { Row, Task } from "./types";
export function useResponsibleBlockers() {
  const a = useApp();
  return useQuery({
    queryKey: ["responsible-blockers", a.data.user.id],
    queryFn: ({ signal }) => all("/blockers/responsible-for-me", signal),
    refetchInterval: 30000,
  });
}
export function notificationLink(n: Row, tasks: Task[]) {
  const project =
    n.project_id ?? tasks.find((t) => t.id === n.task_id)?.project_id;
  if (n.task_id)
    return `${project ? `/projects/${project}/tasks/${n.task_id}` : `/tasks?task=${n.task_id}`}${project ? "?" : "&"}tab=${n.blocker_id ? "blockers" : "overview"}${n.blocker_id ? `&blocker=${n.blocker_id}` : ""}`;
  if (project)
    return `/projects/${project}?section=${n.blocker_id ? "blockers" : "tasks"}${n.blocker_id ? "&blocker=" + n.blocker_id : ""}`;
  if (n.report_id) return "/reports";
  if (n.leave_request_id) return "/calendar";
  return null;
}
export const markNotification = (id: number) =>
  request(`/notifications/${id}/read`, "PATCH");
export const markAllNotifications = () =>
  request("/notifications/read-all", "PATCH");
