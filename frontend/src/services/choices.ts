import { reportTaskChoices } from "./reportEligibility";
import { all, pooled, request } from "./api";
import { dateLabel, human } from "../lib/utils";
import type { Choice, Operation, Row, Workspace } from "./types";
const option = (
  r: Row,
  label: string,
  detail?: string,
  value = r.id,
): Choice => ({ value: String(value), label, detail });
export async function choicesFor(
  field: string,
  v: Row,
  w: Workspace,
  op: Operation,
  signal?: AbortSignal,
): Promise<Choice[]> {
  const projectId =
    Number(v.project_id) ||
    w.tasks.find((t) => t.id === Number(v.task_id ?? v.parent_task_id))
      ?.project_id;
  if (field === "project_id")
    return w.projects.map((p) => option(p, p.name, human(p.status)));
  if (field === "specialty_id")
    return w.specialties
      .filter((s) => s.is_active)
      .map((s) => option(s, s.name));
  if (
    field === "task_id" &&
    ["create_daily_report_draft", "add_my_draft_entry"].includes(op.name)
  ) {
    let day = v.work_date ?? v.__work_date;
    if (!day && v.requirement_id) {
      const reqs = await all("/report-requirements", signal);
      day = reqs.find((r) => r.id === Number(v.requirement_id))?.work_date;
    }
    if (!day)
      throw new Error(
        "Open your report from Reports and select a reporting date first.",
      );
    return reportTaskChoices(w, day, signal);
  }
  if (["task_id", "parent_task_id"].includes(field))
    return w.tasks
      .filter(
        (t) =>
          (!projectId || t.project_id === projectId) &&
          (field !== "parent_task_id" || !t.parent_task_id),
      )
      .map((t) =>
        option(t, t.title, w.projects.find((p) => p.id === t.project_id)?.name),
      );
  if (
    [
      "user_id",
      "employee_id",
      "assignee_id",
      "reviewer_id",
      "expected_reviewer_id",
      "responsible_user_id",
      "replacement_id",
    ].includes(field)
  ) {
    if (!w.directoryAvailable && !["user_id", "employee_id"].includes(field))
      return [];
    let people = w.people;
    if (!["user_id", "employee_id", "expected_reviewer_id"].includes(field))
      people = people.filter(
        (p) => p.is_active !== false && p.role === "employee",
      );
    if (field.includes("reviewer"))
      people = people.filter((p) => p.seniority === "senior");
    if (field === "assignee_id" && op.name === "create_main_task")
      people = people.filter((p) => p.seniority === "senior");
    if (field === "assignee_id" && op.name === "create_subtask")
      people = people.filter(
        (p) =>
          p.seniority === "junior" && p.specialty_id === w.user.specialty_id,
      );
    if (
      projectId &&
      [
        "assignee_id",
        "reviewer_id",
        "replacement_id",
        "responsible_user_id",
      ].includes(field)
    )
      people = people.filter((p) =>
        w.memberships.some(
          (m) => m.project_id === projectId && m.user_id === p.id && !m.left_at,
        ),
      );
    return people.map((p) =>
      option(
        p,
        p.full_name,
        [
          p.seniority && human(p.seniority),
          w.specialties.find((s) => s.id === p.specialty_id)?.name,
          p.email,
        ]
          .filter(Boolean)
          .join(" · "),
      ),
    );
  }
  if (field === "requirement_id") {
    const list = await all(
      "/report-requirements" + (v.user_id ? `?user_id=${v.user_id}` : ""),
      signal,
    );
    return list.map((r) =>
      option(
        r,
        `${dateLabel(r.work_date)} · ${w.people.find((p) => p.id === r.user_id)?.full_name ?? "My report"}`,
        human(r.requirement_state),
      ),
    );
  }
  if (
    [
      "revision_id",
      "senior_revision_id",
      "entry_id",
      "junior_entry_id",
    ].includes(field)
  ) {
    if (field === "entry_id" && op.name === "assign_general_entry_reviewer") {
      const list = await all(
        "/daily-reports/reviewer-assignments/pending",
        signal,
      );
      return list.map((r) =>
        option(
          r,
          `${r.employee_name} · ${dateLabel(r.work_date)}`,
          r.project_name ?? "General daily update",
          r.entry_id,
        ),
      );
    }
    if (field === "entry_id" && op.name === "review_report_entry") {
      const list = await all("/daily-reports/reviews/pending", signal);
      return list.map((r) =>
        option(
          r,
          `${r.employee_name} · ${dateLabel(r.work_date)}`,
          r.completed_work,
          r.entry_id,
        ),
      );
    }
    let summaries = await all("/daily-reports/submitted", signal);
    if (field === "junior_entry_id")
      summaries = summaries.filter(
        (r) =>
          r.report_type === "junior_update" &&
          (!v.__work_date || r.work_date === v.__work_date),
      );
    if (
      (field === "revision_id" || field === "senior_revision_id") &&
      op.name !== "get_submitted_report" &&
      w.user.role === "employee"
    )
      summaries = summaries.filter((r) => r.employee_id === w.user.id);
    if (field === "revision_id" || field === "senior_revision_id") {
      const options = summaries.map((r) =>
        option(
          r,
          `${r.employee_name} · ${dateLabel(r.work_date)}`,
          `Submitted · Version ${r.version_number}`,
          r.revision_id,
        ),
      );
      if (w.user.role === "employee") {
        const reqs = await all("/report-requirements", signal);
        const drafts = await pooled(reqs, async (r) => {
          try {
            return await request(
              `/daily-reports/requirements/${r.id}`,
              "GET",
              undefined,
              signal,
            );
          } catch (e: any) {
            if (e.status === 404) return null;
            throw e;
          }
        });
        for (let i = 0; i < drafts.length; i++) {
          const d = drafts[i];
          if (
            d?.revision &&
            !options.some((o) => o.value === String(d.revision.id))
          )
            options.unshift(
              option(
                d.revision,
                `${w.user.full_name} · ${dateLabel(reqs[i].work_date)}`,
                d.revision.submitted_at ? "Submitted" : "Draft",
              ),
            );
        }
      }
      return options;
    }
    if (
      field === "entry_id" &&
      ["update_my_draft_entry", "remove_my_draft_entry"].includes(op.name)
    ) {
      const reqs = await all("/report-requirements", signal);
      const drafts = await pooled(reqs, async (r) => {
        try {
          return await request(
            `/daily-reports/requirements/${r.id}`,
            "GET",
            undefined,
            signal,
          );
        } catch (e: any) {
          if (e.status === 404) return null;
          throw e;
        }
      });
      return drafts.flatMap((d, i) =>
        d?.revision && !d.revision.submitted_at
          ? (d.revision.entries ?? []).map((r: Row) =>
              option(r, r.completed_work, dateLabel(reqs[i].work_date)),
            )
          : [],
      );
    }
    if (
      field !== "junior_entry_id" &&
      (v.revision_id || v.senior_revision_id)
    ) {
      const detail = await request(
        `/daily-reports/submitted/${v.revision_id ?? v.senior_revision_id}`,
        "GET",
        undefined,
        signal,
      );
      return (detail.entries ?? []).map((r: Row) =>
        option(r, r.completed_work, r.remaining_work),
      );
    }
    const details = await pooled(summaries, (s) =>
      request(
        `/daily-reports/submitted/${s.revision_id}`,
        "GET",
        undefined,
        signal,
      ),
    );
    return details.flatMap((d) =>
      (d.entries ?? []).map((r: Row) =>
        option(
          r,
          `${d.employee_name} · ${dateLabel(d.work_date)}`,
          r.completed_work,
        ),
      ),
    );
  }
  if (field === "submission_id") {
    const tasks = v.task_id
      ? w.tasks.filter((t) => t.id === Number(v.task_id))
      : w.tasks;
    const groups = await pooled(tasks, (t) =>
      all(`/tasks/${t.id}/submissions`, signal),
    );
    return groups.flatMap((list, i) =>
      list.map((r) =>
        option(
          r,
          tasks[i].title,
          `Attempt ${r.attempt_number} · ${dateLabel(r.submitted_at)}`,
        ),
      ),
    );
  }
  if (["leave_id", "leave_request_id"].includes(field)) {
    const list = await all("/leaves", signal);
    return list.map((r) =>
      option(
        r,
        `${w.people.find((p) => p.id === r.user_id)?.full_name ?? "My leave"} · ${dateLabel(r.start_date)}`,
        `${human(r.status)} · until ${dateLabel(r.end_date)}`,
      ),
    );
  }
  if (field === "holiday_id")
    return (await all("/holidays", signal)).map((r) =>
      option(r, r.name, dateLabel(r.holiday_date)),
    );
  if (field === "notification_id")
    return (await all("/notifications", signal)).map((r) =>
      option(r, r.message, dateLabel(r.created_at)),
    );
  if (field === "job_id")
    return (await all("/email-jobs", signal)).map((r) =>
      option(
        r,
        r.employee_name ?? "Email investigation",
        `${human(r.status)} · ${dateLabel(r.scheduled_at)}`,
        r.job_id,
      ),
    );
  if (field === "expected_invitation_id") {
    if (!v.user_id) return [];
    return (await all(`/users/${v.user_id}/invitations`, signal)).map((r) =>
      option(
        r,
        `Invitation sent ${dateLabel(r.created_at)}`,
        r.accepted_at
          ? "Accepted"
          : r.revoked_at
            ? "Revoked"
            : `Expires ${dateLabel(r.expires_at)}`,
      ),
    );
  }
  if (field === "coverage_id") {
    const tasks = v.task_id
      ? w.tasks.filter((t) => t.id === Number(v.task_id))
      : w.tasks;
    const groups = await pooled(tasks, (t) =>
      all(`/tasks/${t.id}/coverage`, signal),
    );
    return groups.flatMap((list, i) =>
      list.map((r) =>
        option(
          r,
          tasks[i].title,
          `${human(r.status)} · ${dateLabel(r.starts_at)}`,
        ),
      ),
    );
  }
  if (field === "contribution_id") {
    let revisions: Row[] = [];
    if (v.revision_id)
      revisions = [{ id: v.revision_id, label: "Selected senior report" }];
    else {
      const reqs = await all("/report-requirements", signal);
      revisions = (
        await pooled(reqs, async (r) => {
          try {
            const d = await request(
              `/daily-reports/requirements/${r.id}`,
              "GET",
              undefined,
              signal,
            );
            return d.revision && !d.revision.submitted_at
              ? { id: d.revision.id, label: dateLabel(r.work_date) }
              : null;
          } catch (e: any) {
            if (e.status === 404) return null;
            throw e;
          }
        })
      ).filter(Boolean) as Row[];
    }
    const summaries = await all("/daily-reports/submitted", signal);
    const details = await pooled(
      summaries.filter((r) => r.report_type === "junior_update"),
      (r) =>
        request(
          `/daily-reports/submitted/${r.revision_id}`,
          "GET",
          undefined,
          signal,
        ),
    );
    const entries = new Map<number, { label: string; detail: string }>();
    for (const report of details)
      for (const entry of report.entries ?? [])
        entries.set(entry.id, {
          label: `${report.employee_name} · ${entry.completed_work}`,
          detail: dateLabel(report.work_date),
        });
    return (
      await pooled(revisions, async (rev) =>
        (
          await all(`/daily-reports/revisions/${rev.id}/contributions`, signal)
        ).map((r) =>
          option(
            r,
            entries.get(r.junior_entry_id)?.label ??
              "Historical junior contribution",
            `${rev.label} · ${entries.get(r.junior_entry_id)?.detail ?? "Original entry is no longer in the latest submitted feed"}`,
          ),
        ),
      )
    ).flat();
  }

  if (["comment_id", "blocker_id"].includes(field)) {
    const suffix = field === "comment_id" ? "comments" : "blockers";
    const targets = v.task_id
      ? [
          {
            url: `/tasks/${v.task_id}/${suffix}`,
            label:
              w.tasks.find((t) => t.id === Number(v.task_id))?.title ?? "Task",
          },
        ]
      : v.project_id
        ? [
            {
              url: `/projects/${v.project_id}/${suffix}`,
              label:
                w.projects.find((p) => p.id === Number(v.project_id))?.name ??
                "Project",
            },
          ]
        : [
            ...w.projects
              .filter((p) => p.status !== "archived")
              .map((p) => ({
                url: `/projects/${p.id}/${suffix}`,
                label: p.name,
              })),
            ...w.tasks.map((t) => ({
              url: `/tasks/${t.id}/${suffix}`,
              label: t.title,
            })),
          ];
    return (
      await pooled(targets, async (t) =>
        (await all(t.url, signal)).map((r) =>
          option(r, r.body ?? r.description, t.label),
        ),
      )
    ).flat();
  }
  return [];
}
