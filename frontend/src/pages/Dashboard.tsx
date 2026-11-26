import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowUpRight,
  Check,
  CheckCircle2,
  Circle,
  Folder,
  Layers,
  Plus,
  Timer,
  ArrowRight,
  Video,
} from "lucide-react";
import { useApp } from "../lib/context";
import { all, previewMode } from "../services/api";
import { previewMeetings } from "../services/sample-meetings";
import { dateLabel, today, overdue, timeLabel } from "../lib/utils";
import {
  Avatar,
  AvatarStack,
  EmptyState,
  ErrorState,
  Skeleton,
  StatCard,
} from "../components/ui";
import { DonutChart, ProgressChart } from "../components/Charts";
import { Calendar } from "../components/Calendar";
import { useState } from "react";
export default function Dashboard() {
  const a = useApp(),
    navigate = useNavigate();
  const [date, setDate] = useState(today());
  const { projects, tasks, user } = a.data;
  const mains = tasks.filter((t) => !t.parent_task_id);
  const completed = mains.filter((t) => t.status === "done").length;
  const running = mains.filter((t) =>
    ["in_progress", "in_review"].includes(t.status),
  ).length;
  const due = tasks.filter(
    (t) =>
      t.due_at.slice(0, 10) === date &&
      (user.role === "admin_manager" || t.assignee_id === user.id),
  );
  const activity = useQuery({
    queryKey: ["notifications", user.id],
    queryFn: ({ signal }) => all("/notifications", signal),
  });
  const chart = projects
    .filter((p) => p.status !== "archived")
    .slice(0, 6)
    .map((p) => {
      const list = mains.filter((t) => t.project_id === p.id);
      return {
        name: p.name.split(" ")[0],
        progress: list.length
          ? Math.round(
              list.reduce((n, t) => n + t.progress_percent, 0) / list.length,
            )
          : 0,
      };
    });
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">A little clarity. A lot of progress.</span>
          <h1>
            Your work, in focus<span className="accent">.</span>
          </h1>
          <p>
            Welcome back, {user.full_name.split(" ")[0]}. Here’s what’s
            happening in your workspace.
          </p>
        </div>
        <button
          className="button primary"
          onClick={() =>
            user.role === "admin_manager"
              ? a.open("create_main_task")
              : navigate("/reports")
          }
        >
          <Plus size={17} />
          {user.role === "admin_manager" ? "Create task" : "Write an update"}
        </button>
      </div>
      <div className="stats-grid">
        <StatCard
          label="Total projects"
          value={projects.length}
          icon={<Folder size={18} />}
          detail="Including archived projects"
        />
        <StatCard
          label="Active projects"
          value={projects.filter((p) => p.status === "active").length}
          icon={<Layers size={18} />}
          detail="Currently moving forward"
        />
        <StatCard
          label="Completed tasks"
          value={completed}
          icon={<CheckCircle2 size={18} />}
          detail={`Of ${mains.length} main tasks`}
        />
        <StatCard
          label="Overdue tasks"
          value={tasks.filter(overdue).length}
          icon={<Timer size={18} />}
          detail="Main tasks and subtasks"
        />
      </div>
      <div className="dashboard-grid">
        <section className="card">
          <div className="section-heading">
            <h2>Project progress</h2>
            <Link to="/projects" className="text-button">
              Explore <ArrowUpRight size={14} />
            </Link>
          </div>
          <DonutChart
            done={completed}
            running={running}
            pending={mains.length - completed - running}
          />
          <p className="card-footnote">
            Completion across non-archived main tasks.
          </p>
        </section>
        <section className="card today-card">
          <div className="section-heading">
            <h2>{date === today() ? "Today’s tasks" : dateLabel(date)}</h2>
            <Link to="/tasks" className="text-button">
              View all <ArrowUpRight size={14} />
            </Link>
          </div>
          <button
            className="quick-add"
            onClick={() =>
              user.role === "admin_manager"
                ? a.open("create_main_task")
                : navigate("/tasks")
            }
          >
            <Plus size={15} />
            {user.role === "admin_manager" ? "Add a new task" : "Find my work"}
          </button>
          <div className="task-checklist">
            {due.slice(0, 5).map((t) => (
              <div className="task-check" key={t.id}>
                <button
                  className="icon-button"
                  aria-label={`Open ${t.title}`}
                  onClick={() => navigate(`/tasks?task=${t.id}`)}
                >
                  {t.status === "done" ? (
                    <CheckCircle2 className="green" size={18} />
                  ) : (
                    <Circle size={18} />
                  )}
                </button>
                <button
                  className="task-name"
                  onClick={() => navigate(`/tasks?task=${t.id}`)}
                >
                  {t.title}
                  <small>{a.project(t.project_id)}</small>
                </button>
                <Avatar name={a.person(t.assignee_id)} size="small" />
              </div>
            ))}
            {!due.length && (
              <EmptyState
                title="A little breathing room"
                description="No tasks due on this date."
              />
            )}
          </div>
        </section>
        <section className="card">
          <div className="section-heading">
            <h2>Calendar</h2>
            <Link to="/calendar" className="text-button">
              <ArrowUpRight size={16} />
              <span className="sr-only">Open calendar</span>
            </Link>
          </div>
          <Calendar
            selected={date}
            onSelect={setDate}
            dates={tasks.map((t) => t.due_at.slice(0, 10))}
          />
        </section>
        <section className="card">
          <div className="section-heading">
            <h2>Task progress</h2>
            <span className="subtle-label">By project</span>
          </div>
          <ProgressChart data={chart} />
          <p className="card-footnote">
            Current average main-task progress, not a historical trend.
          </p>
        </section>
        <section className="card">
          <div className="section-heading">
            <h2>Today’s meetings</h2>
            <span className="badge">
              {previewMode ? "Preview" : "Not connected"}
            </span>
          </div>
          {previewMode ? (
            previewMeetings.map((m, i) => (
              <div className={`meeting ${m.color}`} key={m.title}>
                <span>
                  {m.time} <small>{m.duration}</small>
                </span>
                <strong>{m.title}</strong>
                <p>{m.people}</p>
                <Video size={17} />
              </div>
            ))
          ) : (
            <EmptyState
              title="Room for better conversations"
              description="Meeting scheduling is not available in the current backend. No live meetings are shown."
            />
          )}
        </section>
        <section className="card">
          <div className="section-heading">
            <h2>Project timeline</h2>
            <Link to="/projects" className="text-button">
              View projects <ArrowUpRight size={14} />
            </Link>
          </div>
          <div className="timeline">
            {projects
              .filter((p) => p.status !== "archived")
              .slice(0, 4)
              .map((p, i) => {
                const start = Date.parse(p.start_date),
                  end = Date.parse(p.target_end_date),
                  elapsed = Math.max(
                    0,
                    Math.min(
                      100,
                      ((Date.now() - start) / Math.max(1, end - start)) * 100,
                    ),
                  );
                return (
                  <button
                    className="timeline-row"
                    key={p.id}
                    onClick={() => navigate(`/projects/${p.id}`)}
                  >
                    <span>{p.name}</span>
                    <div className="timeline-track">
                      <div
                        style={{
                          width: `${Math.max(8, elapsed)}%`,
                          background: `var(--${["accent", "blue", "green", "orange"][i]})`,
                        }}
                      />
                    </div>
                    <small>
                      {dateLabel(p.start_date)} — {dateLabel(p.target_end_date)}
                    </small>
                  </button>
                );
              })}
          </div>
          <p className="card-footnote">
            Elapsed time between project start and target dates.
          </p>
        </section>
      </div>
      <section className="card activity-card">
        <div className="section-heading">
          <div>
            <h2>Workspace updates</h2>
            <p>Your latest notifications, all in one place.</p>
          </div>
          <Link to="/inbox" className="button secondary">
            Open inbox <ArrowRight size={15} />
          </Link>
        </div>
        {activity.isPending ? (
          <Skeleton count={2} />
        ) : activity.error ? (
          <ErrorState error={activity.error} retry={() => activity.refetch()} />
        ) : activity.data?.length ? (
          <div className="activity-list">
            {activity.data.slice(0, 4).map((n) => (
              <div className="activity" key={n.id}>
                <span className="activity-dot" />
                <div>
                  <p>{n.message}</p>
                  <small>
                    {dateLabel(n.created_at)} · {timeLabel(n.created_at)} PKT
                  </small>
                </div>
                {!n.read_at && <span className="new-dot" aria-label="Unread" />}
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            title="You’re all caught up"
            description="New notifications will appear here."
          />
        )}
      </section>
    </>
  );
}
