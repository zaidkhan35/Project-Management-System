import { useResponsibleBlockers } from "../services/notifications";
import { useProgress, aggregateProgress } from "../services/progress";
import { TaskDetails } from "../components/TaskDetails";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  CheckCircle2,
  Clock3,
  ListTodo,
  Plus,
  Timer,
  ArrowUpRight,
} from "lucide-react";
import { useApp } from "../lib/context";
import { dateLabel, overdue, errorText } from "../lib/utils";
import { request, previewMode } from "../services/api";
import {
  EmptyState,
  Avatar,
  Combobox,
  Drawer,
  Modal,
  PriorityBadge,
  StatCard,
  StatusPill,
  useToast,
} from "../components/ui";
import { DataTable } from "../components/DataTable";
import { WorkflowMenu } from "../components/WorkflowMenu";
import type { Task, Row } from "../services/types";
export default function Tasks() {
  const a = useApp(),
    toast = useToast();
  const [params, setParams] = useSearchParams();
  const project = params.get("project") ?? "",
    status = params.get("status") ?? "";
  const mine = params.has("mine")
    ? params.get("mine") === "true"
    : a.data.user.role === "employee";
  const filter = (key: string, value: string) =>
    setParams((old) => {
      const next = new URLSearchParams(old);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    });
  const setProject = (value: string) => filter("project", value),
    setStatus = (value: string) => filter("status", value),
    setMine = (value: boolean) => filter("mine", String(value));
  const [bulk, setBulk] = useState<Row[]>([]),
    [reason, setReason] = useState(""),
    [busy, setBusy] = useState(false),
    [failure, setFailure] = useState("");
  const selected = a.data.tasks.find(
    (t) => t.id === Number(params.get("task")),
  );
  const responsible = useResponsibleBlockers();
  const progressQuery = useProgress(
    a.data.projects.filter((p) => p.status !== "archived").map((p) => p.id),
  );
  const blockedIds = aggregateProgress(progressQuery.data ?? []).blockedIds;
  const tasks = a.data.tasks.filter(
    (t) =>
      (params.get("blocked") !== "true" || blockedIds.includes(t.id)) &&
      (params.get("main") !== "true" || !t.parent_task_id) &&
      (!project || String(t.project_id) === project) &&
      (!status || t.status === status) &&
      (!mine || t.assignee_id === a.data.user.id),
  );
  const manager = a.data.user.role === "admin_manager";
  const choose = (t: Task) =>
    setParams((old) => {
      const next = new URLSearchParams(old);
      next.set("task", String(t.id));
      return next;
    });
  async function archive() {
    setBusy(true);
    setFailure("");
    let saved = 0;
    try {
      for (const t of bulk) {
        await request(`/tasks/${t.id}/archive`, "POST", { reason });
        saved++;
      }
      toast(`${saved} tasks archived.`);
      setBulk([]);
      a.refresh();
    } catch (e) {
      a.refresh();
      setBulk((old) => old.slice(saved));
      setFailure(
        `${saved} archived. ${errorText(e)} Remaining tasks were not changed.`,
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {params.has("task") && !selected && (
        <EmptyState
          title="Task unavailable"
          description="This task may be archived or no longer available to your account."
          action={
            <button
              className="button secondary"
              onClick={() =>
                setParams((old) => {
                  const next = new URLSearchParams(old);
                  next.delete("task");
                  next.delete("tab");
                  next.delete("blocker");
                  return next;
                })
              }
            >
              Back to available tasks
            </button>
          }
        />
      )}
      <div className="page-heading">
        <div>
          <span className="eyebrow">Make space for meaningful work</span>
          <h1>{mine ? "My tasks" : "Tasks"}</h1>
          <p>Plan, focus, and move your work forward.</p>
        </div>
        <div className="heading-actions">
          {manager && (
            <button
              className="button primary"
              onClick={() =>
                a.open(
                  "create_main_task",
                  project ? { project_id: Number(project) } : {},
                )
              }
            >
              <Plus size={17} />
              Add task
            </button>
          )}
        </div>
      </div>
      <div className="stats-grid">
        <StatCard
          label="Total tasks"
          value={tasks.length}
          icon={<ListTodo size={18} />}
          detail="Matching your current filters"
        />
        <StatCard
          label="In progress"
          value={tasks.filter((t) => t.status === "in_progress").length}
          icon={<Clock3 size={18} />}
          detail="Work in motion"
        />
        <StatCard
          label="Completed"
          value={tasks.filter((t) => t.status === "done").length}
          icon={<CheckCircle2 size={18} />}
          detail="Reviewed and completed"
        />
        <StatCard
          label="Overdue"
          value={tasks.filter(overdue).length}
          icon={<Timer size={18} />}
          detail="Past the task deadline"
        />
      </div>
      <section className="card">
        {params.get("main") === "true" && (
          <p className="notice">
            Showing non-archived main tasks, matching the dashboard completion
            scope.{" "}
            <button
              className="text-button"
              onClick={() => {
                const next = new URLSearchParams(params);
                next.delete("main");
                setParams(next);
              }}
            >
              Include subtasks
            </button>
          </p>
        )}
        <div className="filter-row">
          <Combobox
            label="Project"
            value={project}
            onChange={setProject}
            options={[
              { value: "", label: "All projects" },
              ...a.data.projects.map((p) => ({
                value: String(p.id),
                label: p.name,
              })),
            ]}
          />
          <Combobox
            label="Status"
            value={status}
            onChange={setStatus}
            options={[
              { value: "", label: "All statuses" },
              ...["todo", "in_progress", "in_review", "done"].map((s) => ({
                value: s,
                label: s.replaceAll("_", " "),
              })),
            ]}
          />
          <label className="check-row">
            <input
              type="checkbox"
              checked={mine}
              onChange={(e) => setMine(e.target.checked)}
            />
            Assigned to me
          </label>
        </div>
        <DataTable
          name={`Tasks-${a.data.user.id}`}
          rows={tasks.map((t) => ({
            ...t,
            projectName: a.project(t.project_id),
            assigneeName: a.person(t.assignee_id),
          }))}
          emptyAction={
            manager ? (
              <button
                className="button primary"
                onClick={() => a.open("create_main_task")}
              >
                Create your first task
              </button>
            ) : undefined
          }
          bulk={
            manager
              ? (rows) => {
                  setBulk(rows);
                  setReason("");
                  setFailure("");
                }
              : undefined
          }
          columns={[
            {
              accessorKey: "title",
              header: "Task name",
              cell: ({ row }) => (
                <button
                  className="row-link"
                  onClick={() => choose(row.original as Task)}
                >
                  <strong>{row.original.title}</strong>
                  {row.original.assignee_id === a.data.user.id &&
                    !!responsible.data?.length && (
                      <small className="blocking-signal">
                        You are responsible for {responsible.data.length} open
                        blocker{responsible.data.length === 1 ? "" : "s"}
                      </small>
                    )}
                  <small>
                    {row.original.parent_task_id ? "Subtask" : "Main task"} ·{" "}
                    {row.original.progress_percent}% complete
                  </small>
                </button>
              ),
            },
            { accessorKey: "projectName", header: "Project" },
            {
              accessorKey: "assigneeName",
              header: "Assignee",
              cell: ({ getValue }) => (
                <span className="person">
                  <Avatar name={getValue()} size="small" />
                  {getValue()}
                </span>
              ),
            },
            {
              accessorKey: "priority",
              header: "Priority",
              cell: ({ row }) =>
                manager ? (
                  <button
                    className="unstyled"
                    aria-label={`Change priority for ${row.original.title}`}
                    onClick={() =>
                      a.open(
                        "update_task_details",
                        { task_id: row.original.id },
                        { ...row.original, reason: "" },
                      )
                    }
                  >
                    <PriorityBadge value={row.original.priority} />
                  </button>
                ) : (
                  <PriorityBadge value={row.original.priority} />
                ),
            },
            {
              accessorKey: "status",
              header: "Status",
              cell: ({ row }) => (
                <button
                  className="unstyled"
                  onClick={() => choose(row.original as Task)}
                  aria-label={`Open workflow for ${row.original.title}`}
                >
                  <StatusPill value={row.original.status} />
                </button>
              ),
            },
            {
              accessorKey: "due_at",
              header: "Due date",
              cell: ({ row }) => (
                <span className={overdue(row.original) ? "danger" : ""}>
                  {dateLabel(row.original.due_at)}
                </span>
              ),
            },
            {
              id: "actions",
              header: "",
              enableSorting: false,
              cell: ({ row }) => (
                <button
                  className="icon-button"
                  aria-label={`Open ${row.original.title}`}
                  onClick={() => choose(row.original as Task)}
                >
                  <ArrowUpRight size={16} />
                </button>
              ),
            },
          ]}
        />
      </section>
      {selected && (
        <TaskDetails
          task={selected}
          close={() => {
            const next = new URLSearchParams(params);
            next.delete("task");
            next.delete("tab");
            setParams(next);
          }}
        />
      )}
      <Modal
        open={bulk.length > 0}
        onClose={() => setBulk([])}
        title={`Archive ${bulk.length} selected tasks?`}
        description="Archiving can also archive a main task’s eligible subtasks. This action cannot be undone here."
        busy={busy}
        dirty={!!reason}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void archive();
          }}
        >
          <label className="field">
            Reason *
            <textarea
              minLength={10}
              maxLength={1000}
              required
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          {failure && (
            <p className="field-error" role="alert">
              {failure}
            </p>
          )}
          <button
            className="button danger solid"
            disabled={busy || reason.trim().length < 10}
          >
            {busy ? "Archiving…" : "Confirm archive"}
          </button>
        </form>
      </Modal>
    </>
  );
}
