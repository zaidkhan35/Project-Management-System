import { useQuery } from "@tanstack/react-query";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useState } from "react";
import { useApp } from "../lib/context";
import { all } from "../services/api";
import type { Task } from "../services/types";
import { dateLabel } from "../lib/utils";
import {
  Avatar,
  Drawer,
  EmptyState,
  ErrorState,
  PriorityBadge,
  Skeleton,
  StatusPill,
} from "./ui";
import { CommentSection } from "./CommentSection";
import { BlockerSection } from "./BlockerSection";
import { TabBar } from "./TabBar";
import { HistoryTimeline } from "./HistoryTimeline";
import { Breadcrumb } from "./Breadcrumb";
import { BlockingOthers } from "./BlockingOthers";
export function TaskDetails({
  task: t,
  close,
}: {
  task: Task;
  close: () => void;
}) {
  const a = useApp(),
    [params, setParams] = useSearchParams(),
    [dirty, setDirty] = useState(false);
  const nav = useNavigate(),
    { projectId } = useParams();
  const tabs = ["overview", "subtasks", "discussion", "blockers", "history"];
  const tab = tabs.includes(params.get("tab") ?? "")
    ? params.get("tab")!
    : "overview";
  const manager = a.data.user.role === "admin_manager",
    owner = t.assignee_id === a.data.user.id;
  const active = ["planned", "active"].includes(
    a.data.projects.find((p) => p.id === t.project_id)?.status ?? "",
  );
  const editable = active && ["todo", "in_progress"].includes(t.status);
  const underway =
    a.data.projects.find((p) => p.id === t.project_id)?.status === "active";
  const parent = t.parent_task_id
    ? a.data.tasks.find((p) => p.id === t.parent_task_id)
    : null;
  const parentEditable =
    !parent || ["todo", "in_progress"].includes(parent.status);
  const readOnly =
    a.data.projects.find((p) => p.id === t.project_id)?.status === "archived";
  const children = a.data.tasks.filter(
    (child) => child.parent_task_id === t.id,
  );
  const submissions = useQuery({
    queryKey: ["task-submissions", a.data.user.id, t.id],
    queryFn: ({ signal }) => all(`/tasks/${t.id}/submissions`, signal),
  });
  const blockers = useQuery({
    queryKey: ["blockers", a.data.user.id, "tasks", t.id],
    queryFn: ({ signal }) => all(`/tasks/${t.id}/blockers`, signal),
    retry: false,
  });
  const pending = submissions.data?.find((s) => !s.review);
  const canReview =
    underway &&
    parentEditable &&
    t.status === "in_review" &&
    !!t.parent_task_id &&
    a.data.user.role === "employee" &&
    a.data.user.seniority === "senior" &&
    t.reviewer_id === a.data.user.id;
  const action = (name: string, label: string, extra = {}, prefill = {}) => (
    <button
      className="button secondary"
      onClick={() => a.open(name, { task_id: t.id, ...extra }, prefill)}
    >
      {label}
    </button>
  );
  return (
    <Drawer
      open
      onClose={close}
      dirty={dirty}
      headerExtra={<StatusPill value={t.status} />}
      title={t.title}
      description={
        <Link to={`/projects/${t.project_id}`}>{a.project(t.project_id)}</Link>
      }
    >
      <button className="text-button" onClick={close}>
        ← Back to {projectId ? a.project(t.project_id) : "tasks"}
      </button>
      <Breadcrumb
        items={[
          { label: "Home", to: "/" },
          ...(projectId
            ? [
                { label: "Projects", to: "/projects" },
                {
                  label: a.project(t.project_id),
                  to: `/projects/${t.project_id}`,
                },
              ]
            : [{ label: "Tasks", to: "/tasks" }]),
          {
            label: t.title,
            to: projectId
              ? `/projects/${projectId}/tasks/${t.id}`
              : `/tasks?task=${t.id}`,
          },
          { label: tab[0].toUpperCase() + tab.slice(1) },
        ]}
      />
      <BlockingOthers compact />
      <TabBar
        label="Task sections"
        value={tab}
        tabs={tabs.map((name) => ({
          id: name,
          label: name[0].toUpperCase() + name.slice(1),
          count:
            name === "subtasks"
              ? `${children.filter((c) => c.status === "done").length}/${children.length}`
              : name === "blockers"
                ? blockers.data?.filter((b) => b.status === "open").length
                : undefined,
          urgent:
            name === "blockers" &&
            !!blockers.data?.some((b) => b.status === "open"),
        }))}
        onChange={(name) => {
          if (dirty && !window.confirm("Discard your unsaved comment?")) return;
          const next = new URLSearchParams(params);
          next.set("tab", name);
          setParams(next);
        }}
      >
        {tab === "overview" && (
          <>
            <div className="detail-meta">
              <StatusPill value={t.status} />
              <PriorityBadge value={t.priority} />
              <span>Due {dateLabel(t.due_at)}</span>
            </div>
            <p>{t.description ?? "No description yet."}</p>
            <div className="person">
              <Avatar name={a.person(t.assignee_id)} />
              <span>Assigned to {a.person(t.assignee_id)}</span>
            </div>
            <p>Progress: {t.progress_percent}%</p>
            <progress max={100} value={t.progress_percent} />
            <div className="action-grid">
              {owner &&
                editable &&
                underway &&
                parentEditable &&
                action(
                  "update_task_progress",
                  "Update progress",
                  {},
                  { progress_percent: t.progress_percent },
                )}
              {owner &&
                editable &&
                underway &&
                parentEditable &&
                t.progress_percent === 100 &&
                action("submit_task", "Submit for review")}
              {manager &&
                editable &&
                action(
                  "update_task_details",
                  "Edit details",
                  {},
                  { ...t, reason: "" },
                )}
              {manager && editable && action("reassign_task", "Reassign task")}
              {manager &&
                editable &&
                t.parent_task_id &&
                action("change_subtask_reviewer", "Change reviewer")}
              {manager &&
                editable &&
                action("archive_task_endpoint", "Archive task")}
              {canReview &&
                pending &&
                action("review_task_submission", "Review submission", {
                  submission_id: pending.id,
                  __preview: pending,
                })}
            </div>
            {submissions.error && (
              <ErrorState
                error={submissions.error}
                retry={() => submissions.refetch()}
              />
            )}
            <p className="notice">
              Progress, submission, and review control task status. At 100%
              progress, submit for review. Use History for feedback.
            </p>
          </>
        )}
        {tab === "subtasks" && (
          <>
            <div className="section-heading">
              <h2>Subtasks</h2>
              {!t.parent_task_id &&
                owner &&
                a.data.user.seniority === "senior" &&
                editable &&
                action("create_subtask", "Add subtask", {
                  parent_task_id: t.id,
                })}
            </div>
            {!children.length && (
              <EmptyState
                title="No subtasks"
                description={
                  t.parent_task_id
                    ? "Subtasks cannot contain further subtasks."
                    : "The assigned senior can divide eligible work into junior subtasks."
                }
              />
            )}{" "}
            {children.map((c) => (
              <button
                className="project-task full"
                key={c.id}
                onClick={() => {
                  if (projectId) {
                    nav(`/projects/${projectId}/tasks/${c.id}?tab=overview`);
                    return;
                  }
                  const next = new URLSearchParams(params);
                  next.set("task", String(c.id));
                  next.set("tab", "overview");
                  setParams(next);
                }}
              >
                <span>
                  {c.title}
                  <small>{a.person(c.assignee_id)}</small>
                </span>
                <StatusPill value={c.status} />
              </button>
            ))}
          </>
        )}
        {tab === "discussion" && (
          <CommentSection
            onDirty={setDirty}
            key={t.id}
            kind="tasks"
            id={t.id}
            readOnly={readOnly}
          />
        )}
        {tab === "blockers" && (
          <BlockerSection kind="tasks" id={t.id} readOnly={readOnly} />
        )}
        {tab === "history" && <HistoryTimeline taskId={t.id} />}
      </TabBar>
    </Drawer>
  );
}
