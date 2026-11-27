import type { Row, User } from "./types";
export const reportStateActions = {
  missing: "Write report",
  draft: "Continue draft",
  submitted: "View submitted report",
  changes_requested: "Revise report",
} as const;
export function reportState(
  report: Row | null | undefined,
  reviews: Row[] = [],
  user?: User,
): keyof typeof reportStateActions {
  if (!report?.revision) return "missing";
  if (!report.revision.submitted_at) return "draft";
  if (
    user?.role === "employee" &&
    user.seniority === "junior" &&
    reviews.some((r) => r.decision === "changes_requested")
  )
    return "changes_requested";
  return "submitted";
}
export function reportTabs(user: User) {
  if (user.role === "admin_manager")
    return [
      { id: "setup", name: "Reporting setup" },
      { id: "status", name: "Team reporting status" },
      { id: "team", name: "Submitted reports" },
      { id: "review", name: "Reviewer assignments" },
    ];
  return [
    { id: "mine", name: "My report" },
    { id: "team", name: "My report history" },
    ...(user.seniority === "senior"
      ? [{ id: "review", name: "Reviews assigned to me" }]
      : []),
  ];
}
