import routes from "./routes.json";
import type { Spec, Schema, Operation, User, Row } from "./types";
import { human } from "../lib/utils";
const labels: Record<string, string> = {
  create_main_task: "Create task",
  create_subtask: "Add subtask",
  list_main_tasks: "Browse tasks",
  update_task_details: "Edit task",
  get_project_progress: "Project progress",
  create_account_invitation: "Invite teammate",
  prepare_today_report_requirement: "Prepare today’s requirements",
  get_requirement_coverage_today: "Today’s requirement coverage",
  recover_historical_report_requirement: "Recover a missing reporting day",
  create_daily_report_draft: "Write daily report",
  get_my_daily_report: "Open my report",
  submit_my_daily_report: "Submit report",
  get_submitted_reports: "Team reports",
  get_submitted_report: "Read report",
  get_employee_report_statuses: "Reporting status",
  assign_general_entry_reviewer: "Assign senior reviewer",
  reassign_report_entry_reviewer: "Change report reviewer",
  list_pending_reviewer_assignments: "Entries needing a reviewer",
  get_my_pending_reviews: "My review inbox",
  review_report_entry: "Review entry",
  create_my_report_correction: "Start a correction",
  update_my_draft_entry: "Edit report entry",
  add_my_draft_entry: "Add report entry",
  remove_my_draft_entry: "Remove report entry",
  get_my_report_reviews: "My feedback",
  resolve_email_job_endpoint: "Close email investigation",
  list_account_invitations_endpoint: "Invitation history",
  reissue_invitation_endpoint: "Resend invitation",
  archive_task_endpoint: "Archive task",
};
export function area(path: string) {
  if (/invitations/.test(path)) return "Team";
  if (/specialties|^\/users/.test(path)) return "Team";
  if (/daily-reports|report-requirements/.test(path)) return "Reports";
  if (/leaves|holidays|coverage|task-coverages/.test(path)) return "Calendar";
  if (/notifications/.test(path)) return "Inbox";
  if (/email-jobs/.test(path)) return "Settings";
  if (/tasks|task-submissions|blockers|comments/.test(path)) return "Tasks";
  return "Projects";
}
export function catalog(spec: Spec): Operation[] {
  return routes
    .map((route) => {
      const space = route.key.indexOf(" "),
        method = route.key.slice(0, space),
        path = route.key.slice(space + 1),
        item = spec.paths[path]?.[method.toLowerCase()];
      if (!item) return null;
      return {
        ...route,
        role: route.role as Operation["role"],
        method,
        path,
        area: area(path),
        label:
          labels[route.name] ??
          human(
            route.name
              .replace(/_endpoint$/, "")
              .replace(/^(get|list)_/, "view_"),
          ),
        parameters: item.parameters ?? [],
        body: item.requestBody?.content?.["application/json"]?.schema,
      };
    })
    .filter(Boolean) as Operation[];
}
export function canUse(op: Operation, user: User) {
  return (
    op.role === "all" ||
    (op.role === "manager" && user.role === "admin_manager") ||
    (op.role === "employee" && user.role === "employee") ||
    (op.role === "senior" &&
      user.role === "employee" &&
      user.seniority === "senior")
  );
}
export function schemaOf(input: Schema, spec: Spec): Schema {
  let s = input;
  if (s.$ref)
    s = {
      ...spec.components.schemas[s.$ref.split("/").pop()!],
      ...s,
      $ref: undefined,
    };
  if (s.allOf)
    s = s.allOf.reduce((out, v) => ({ ...out, ...schemaOf(v, spec) }), {
      ...s,
      allOf: undefined,
    });
  if (s.anyOf) {
    const choices = s.anyOf.map((v) => schemaOf(v, spec));
    s = {
      ...s,
      ...choices.find((v) => v.type !== "null"),
      anyOf: undefined,
      nullable: choices.some((v) => v.type === "null"),
    };
  }
  return s;
}
export function defaults(input: Schema, spec: Spec, required = false): any {
  const s = schemaOf(input, spec);
  if (s.default !== undefined) return s.default;
  if (s.const !== undefined) return s.const;
  if (s.properties)
    return Object.fromEntries(
      Object.entries(s.properties).map(([k, v]) => [
        k,
        defaults(v, spec, !!s.required?.includes(k)),
      ]),
    );
  if (s.type === "array") return [];
  if (s.nullable) return null;
  return s.type === "boolean" ? false : required ? "" : undefined;
}
export function serialize(
  input: Schema,
  value: any,
  spec: Spec,
  required: boolean,
  label: string,
): any {
  const s = schemaOf(input, spec);
  if (value === null && s.nullable) return null;
  if (value === "" || value === undefined || value === null) {
    if (!required) return undefined;
    throw new Error(`${label} is required.`);
  }
  if (s.properties) {
    const result: Row = {};
    for (const [k, v] of Object.entries(s.properties)) {
      const item = serialize(
        v,
        value[k],
        spec,
        !!s.required?.includes(k),
        human(k),
      );
      if (item !== undefined) result[k] = item;
    }
    if (result.task_id && result.project_id)
      throw new Error("Choose a task or a project, not both.");
    if (
      result.decision === "changes_requested" &&
      !String(result.feedback ?? "").trim()
    )
      throw new Error("Explain the changes you are requesting.");
    if (
      "confirm_reporting_expected" in result &&
      !result.confirm_reporting_expected
    )
      throw new Error("Confirm that reporting was expected.");
    return result;
  }
  if (s.type === "array") {
    if (
      !Array.isArray(value) ||
      value.length > (s.maxItems ?? Infinity) ||
      value.length < (s.minItems ?? 0)
    )
      throw new Error(`${label} has too many or too few entries.`);
    return value.map((v) => serialize(s.items ?? {}, v, spec, true, label));
  }
  if (s.type === "integer" || s.type === "number") {
    const n = Number(value);
    if (
      !Number.isFinite(n) ||
      (s.type === "integer" && !Number.isSafeInteger(n)) ||
      n < (s.minimum ?? -Infinity) ||
      n > (s.maximum ?? Infinity) ||
      n <= (s.exclusiveMinimum ?? -Infinity)
    )
      throw new Error(`${label} is outside the allowed range.`);
    return n;
  }
  if (s.type === "boolean") return value === true;
  if (s.format === "date-time") {
    const d = new Date(value);
    if (!Number.isFinite(d.getTime()))
      throw new Error("Choose a valid date and time.");
    return d.toISOString();
  }
  const str = String(value);
  if (s.enum && !s.enum.includes(value))
    throw new Error(`${label}: choose one of the available options.`);
  if (s.format === "email" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(str))
    throw new Error("Enter a valid email address.");
  if (
    s.format === "date" &&
    (!/^\d{4}-\d{2}-\d{2}$/.test(str) ||
      !Number.isFinite(new Date(str + "T00:00:00Z").getTime()) ||
      new Date(str + "T00:00:00Z").toISOString().slice(0, 10) !== str)
  )
    throw new Error("Choose a valid date.");
  if (
    str.trim().length < (s.minLength ?? 0) ||
    str.length > (s.maxLength ?? Infinity)
  )
    throw new Error(
      `${label}: use ${s.minLength ?? 0}–${s.maxLength ?? "unlimited"} characters.`,
    );
  return str;
}
