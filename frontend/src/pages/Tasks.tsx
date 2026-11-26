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
  const [project, setProject] = useState(params.get("project") ?? ""),
    [status, setStatus] = useState(""),
    [mine, setMine] = useState(a.data.user.role === "employee");
  const [bulk, setBulk] = useState<Row[]>([]),
    [reason, setReason] = useState(""),
    [busy, setBusy] = useState(false),
    [failure, setFailure] = useState("");
  const selected = a.data.tasks.find(
    (t) => t.id === Number(params.get("task")),
  );
  const tasks = a.data.tasks.filter(
    (t) =>
      (!project || String(t.project_id) === project) &&
      (!status || t.status === status) &&
      (!mine || t.assignee_id === a.data.user.id),
  );
  const manager = a.data.user.role === "admin_manager";
  const choose = (t: Task) =>
    setParams({ task: String(t.id), ...(project ? { project } : {}) });
  useEffect(() => {
    setProject(params.get("project") ?? "");
  }, [params.get("project")]);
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
      <div className="page-heading">
        <div>
          <span className="eyebrow">Make space for meaningful work</span>
          <h1>{mine ? "My tasks" : "Tasks"}</h1>
          <p>Plan, focus, and move your work forward.</p>
        </div>
        <div className="heading-actions">
          <WorkflowMenu area="Tasks" />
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
        <Drawer
          open
          onClose={() => {
            params.delete("task");
            setParams(params);
          }}
          title={selected.title}
          description={a.project(selected.project_id)}
        >
          <div className="detail-meta">
            <StatusPill value={selected.status} />
            <PriorityBadge value={selected.priority} />
            <span>{dateLabel(selected.due_at)}</span>
          </div>
          <p>{selected.description ?? "No description yet."}</p>
          <div className="assignee-card">
            <Avatar name={a.person(selected.assignee_id)} />
            <div>
              <small>Assigned to</small>
              <strong>{a.person(selected.assignee_id)}</strong>
            </div>
          </div>
          <div className="progress-line">
            <span>Progress</span>
            <strong>{selected.progress_percent}%</strong>
          </div>
          <progress max={100} value={selected.progress_percent} />
          <div className="action-grid">
            {selected.assignee_id === a.data.user.id && (
              <>
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open(
                      "update_task_progress",
                      { task_id: selected.id },
                      { progress_percent: selected.progress_percent },
                    )
                  }
                >
                  Update progress
                </button>
                <button
                  className="button primary"
                  disabled={
                    selected.progress_percent !== 100 ||
                    selected.status === "done" ||
                    selected.status === "in_review"
                  }
                  onClick={() =>
                    a.open("submit_task", { task_id: selected.id })
                  }
                >
                  Submit for completion
                </button>
              </>
            )}
            {a.data.user.seniority === "senior" &&
              !selected.parent_task_id &&
              selected.assignee_id === a.data.user.id && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("create_subtask", { parent_task_id: selected.id })
                  }
                >
                  Add subtask
                </button>
              )}
            {manager && (
              <>
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open(
                      "update_task_details",
                      { task_id: selected.id },
                      selected,
                    )
                  }
                >
                  Edit details
                </button>
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("reassign_task", { task_id: selected.id })
                  }
                >
                  Reassign task
                </button>
                {selected.parent_task_id && (
                  <button
                    className="button secondary"
                    onClick={() =>
                      a.open("change_subtask_reviewer", {
                        task_id: selected.id,
                      })
                    }
                  >
                    Change reviewer
                  </button>
                )}
              </>
            )}
            <button
              className="button secondary"
              onClick={() =>
                a.open("get_task_submission_history", { task_id: selected.id })
              }
            >
              Submissions & feedback
            </button>
            <button
              className="button secondary"
              onClick={() =>
                a.open("get_task_progress_history", { task_id: selected.id })
              }
            >
              Progress history
            </button>
            <button
              className="button secondary"
              onClick={() =>
                a.open("list_task_comments", { task_id: selected.id })
              }
            >
              Read comments
            </button>
            <button
              className="button secondary"
              onClick={() =>
                a.open("create_task_comment", { task_id: selected.id })
              }
            >
              Add comment
            </button>
            <button
              className="button secondary"
              onClick={() =>
                a.open("create_task_blocker", { task_id: selected.id })
              }
            >
              Report blocker
            </button>
            {manager && (
              <button
                className="button danger secondary"
                onClick={() =>
                  a.open("archive_task_endpoint", { task_id: selected.id })
                }
              >
                Archive task
              </button>
            )}
          </div>
          <p className="notice">
            Task status follows progress, submission and review. Completing a
            checkbox does not bypass approval.
          </p>
        </Drawer>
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
