import contract from "./preview-contract.json";
import type { Row } from "./types";
import { today, storage } from "../lib/utils";
const day = (offset: number) => {
  const d = new Date(today() + "T12:00:00Z");
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
};
export const samplePeople = [
  {
    id: 1,
    full_name: "Muhammad Zaid",
    email: "zaid@example.com",
    role: "admin_manager",
    seniority: null,
    specialty_id: null,
    is_active: true,
  },
  ...[
    "Ahmad Khan",
    "Sara Ahmed",
    "Ali Hassan",
    "Hina Shah",
    "Yahya Malik",
    "Bilal Khan",
  ].map((name, i) => ({
    id: i + 2,
    full_name: name,
    email: `demo${i}@example.com`,
    role: "employee",
    seniority: i < 2 || i === 4 ? "senior" : "junior",
    specialty_id: (i % 2) + 1,
    is_active: true,
  })),
];
const projectNames = [
  "Website experience",
  "Employee portal",
  "Brand refresh",
  "Mobile workspace",
  "Quality & release",
  "Customer onboarding",
];
const projects = projectNames.map((name, i) => ({
  id: i + 1,
  name,
  description: [
    "A clearer, faster way for customers to connect with our team.",
    "Build a welcoming home for everyday work.",
  ][i % 2],
  status: i === 4 ? "completed" : i === 5 ? "planned" : "active",
  created_by: 1,
  start_date: day(-14),
  target_end_date: day(8 + i * 3),
  created_at: day(-14) + "T08:00:00Z",
  archived_at: null,
}));
const titles = [
  "Refine the onboarding flow",
  "Build the project overview",
  "Design reusable form controls",
  "Review accessibility patterns",
  "Connect notification preferences",
  "Polish the calendar experience",
  "Write the release checklist",
  "Improve invitation emails",
  "Prepare component documentation",
  "Test the reporting workflow",
  "Plan the next iteration",
  "Review mobile navigation",
];
const tasks = titles.map((title, i) => ({
  id: i + 1,
  title,
  description:
    "Deliver a thoughtful, accessible experience and document the changes.",
  project_id: (i % 6) + 1,
  status: ["in_progress", "in_progress", "todo", "done", "in_review", "todo"][
    i % 6
  ],
  priority: ["high", "medium", "low"][i % 3],
  assignee_id: (i % 2) + 2,
  reviewer_id: 2,
  progress_percent: [65, 40, 0, 100, 100, 15][i % 6],
  due_at: day(i < 3 ? 0 : i === 6 ? -2 : i + 1) + "T11:30:00Z",
  created_at: day(-8) + "T07:00:00Z",
  created_by: 1,
}));
const notes = [
  {
    id: 1,
    event_type: "report_submitted",
    message: "Ali submitted today’s work update.",
    created_at: new Date(Date.now() - 1800000).toISOString(),
    read_at: null,
  },
  {
    id: 2,
    event_type: "task_review",
    message: "The accessibility review is ready for feedback.",
    created_at: new Date(Date.now() - 3600000).toISOString(),
    read_at: null,
  },
  {
    id: 3,
    event_type: "project_update",
    message: "Website experience is moving forward.",
    created_at: new Date(Date.now() - 7200000).toISOString(),
    read_at: day(0) + "T06:00:00Z",
  },
];
const requirements = samplePeople.slice(1).map((p, i) => ({
  id: 40 + i,
  user_id: p.id,
  work_date: today(),
  due_at: today() + "T11:30:00Z",
  requirement_state: "required",
  exemption_reason: null,
}));
const summaries = samplePeople.slice(1, 4).map((p, i) => ({
  report_id: 100 + i,
  requirement_id: 40 + i,
  employee_id: p.id,
  employee_name: p.full_name,
  work_date: today(),
  report_type: p.seniority === "senior" ? "senior_summary" : "junior_update",
  revision_id: 200 + i,
  version_number: 1,
  submitted_at: today() + "T10:00:00Z",
  due_at: today() + "T11:30:00Z",
  is_late: false,
  delay_seconds: 0,
  correction_in_progress: false,
}));
export async function previewRequest(
  path: string,
  method: string,
  body?: unknown,
): Promise<any> {
  await new Promise((r) => setTimeout(r, 100));
  const url = new URL(path, "http://preview.local");
  const p = url.pathname;
  const id = Number(p.split("/")[2]);
  const role = storage("orbit-preview-role", "manager");
  const user =
    role === "manager"
      ? samplePeople[0]
      : role === "senior"
        ? samplePeople[1]
        : samplePeople[3];
  if (p === "/openapi.json") return contract;
  if (p === "/auth/me") return user;
  if (p === "/auth/login") return { message: "Preview sign-in" };
  if (p === "/auth/logout") return { message: "Preview session" };
  if (method !== "GET") {
    if (p.startsWith("/notifications/") && p.endsWith("/read")) {
      const note = notes.find((n) => n.id === id);
      if (note) note.read_at = new Date().toISOString();
      return note;
    }
    throw new Error(
      "Preview only: this action is not saved. Connect your backend to use it.",
    );
  }
  let result: unknown = [];
  if (p === "/projects") result = projects;
  else if (/^\/projects\/\d+$/.test(p))
    return projects.find((x) => x.id === id);
  else if (/^\/projects\/\d+\/tasks$/.test(p))
    result = tasks.filter((t) => t.project_id === id);
  else if (/^\/tasks\/\d+\/subtasks$/.test(p)) result = [];
  else if (/^\/projects\/\d+\/members$/.test(p))
    result = samplePeople.slice(1).map((u, i) => ({
      id: id * 10 + i,
      project_id: id,
      user_id: u.id,
      joined_at: day(-20) + "T08:00:00Z",
      left_at: null,
    }));
  else if (p === "/employees/directory") {
    const q = (url.searchParams.get("q") ?? "").toLowerCase(),
      specialty = url.searchParams.get("specialty"),
      level = url.searchParams.get("level");
    const items = samplePeople
      .map(({ id, full_name, role, seniority, specialty_id }) => ({
        id,
        full_name,
        role,
        seniority,
        specialty_id,
        specialty_name:
          specialty_id === 1
            ? "Frontend development"
            : specialty_id === 2
              ? "Product design"
              : null,
      }))
      .filter(
        (u) =>
          (!q ||
            `${u.full_name} ${u.specialty_name ?? ""}`
              .toLowerCase()
              .includes(q)) &&
          (!specialty || String(u.specialty_id) === specialty) &&
          (!level || u.seniority === level),
      );
    const limit = Number(url.searchParams.get("limit") ?? 20),
      offset = Number(url.searchParams.get("offset") ?? 0);
    return {
      items: items.slice(offset, offset + limit),
      total: items.length,
      limit,
      offset,
    };
  } else if (p === "/users") result = samplePeople;
  else if (p === "/specialties")
    result = [
      { id: 1, name: "Frontend development", is_active: true },
      { id: 2, name: "Product design", is_active: true },
    ];
  else if (p === "/notifications") result = notes;
  else if (p === "/notifications/unread-count")
    return { unread_count: notes.filter((n) => !n.read_at).length };
  else if (p === "/report-requirements/coverage/today")
    return {
      work_date: today(),
      expected_employee_count: 6,
      existing_requirement_count: 6,
      missing_employee_count: 0,
      is_complete: true,
      missing_employees: [],
    };
  else if (p === "/report-requirements")
    result =
      user.role === "admin_manager"
        ? requirements
        : requirements.filter((r) => r.user_id === user.id);
  else if (p === "/daily-reports/submitted")
    result = summaries.filter(
      (s) =>
        !url.searchParams.get("employee_id") ||
        String(s.employee_id) === url.searchParams.get("employee_id"),
    );
  else if (/^\/daily-reports\/submitted\//.test(p))
    return {
      ...summaries.find((s) => s.revision_id === Number(p.split("/").pop())),
      entries: [
        {
          id: 300,
          task_id: 1,
          project_id: null,
          completed_work:
            "Completed the interaction design and reviewed keyboard navigation.",
          remaining_work: "Connect the final validation states.",
          blocker_note: null,
        },
      ],
      contributions: [],
    };
  else if (p === "/daily-reports/status")
    result = requirements.map((r, i) => ({
      ...r,
      requirement_id: r.id,
      employee_id: r.user_id,
      employee_name: samplePeople[i + 1].full_name,
      status: i < 3 ? "submitted" : "pending",
      has_draft: i === 3,
      submitted_revision_id: i < 3 ? 200 + i : null,
      is_late: false,
    }));
  else if (/^\/daily-reports\/requirements\//.test(p))
    return {
      id: 100,
      requirement_id: Number(p.split("/").pop()),
      report_type: "senior_summary",
      revision: {
        id: 200,
        report_id: 100,
        version_number: 1,
        created_at: today() + "T08:00:00Z",
        submitted_at: null,
        entries: [],
      },
    };
  else if (
    p === "/daily-reports/reviews/pending" ||
    p === "/daily-reports/reviewer-assignments/pending"
  )
    result = [];
  else if (p === "/leaves")
    result = [
      {
        id: 1,
        user_id: 4,
        start_date: day(2),
        end_date: day(3),
        leave_type: "full_day",
        status: "approved",
        reason: "Personal leave",
      },
    ];
  else if (p === "/holidays")
    result = [{ id: 1, name: "Office day off", holiday_date: day(10) }];
  else if (p.endsWith("/progress") && p.startsWith("/projects/"))
    return {
      project_id: id,
      main_task_count: 2,
      completed_main_task_count: 1,
      progress_percent: 65,
      status_counts: {done:1,in_progress:1,blocked:0,todo:0},
      blocked_task_ids: [],
      latest_scope_event: null,
    };
  else if (p.endsWith("/comments"))
    result = [
      {
        id: 1,
        body: "The next review is ready. Please share your feedback.",
        author_id: 2,
        created_at: today() + "T08:00:00Z",
      },
    ];
  if (Array.isArray(result)) {
    const offset = Number(url.searchParams.get("offset") ?? 0),
      limit = Number(url.searchParams.get("limit") ?? 100);
    return result.slice(offset, offset + limit);
  }
  return result;
}
