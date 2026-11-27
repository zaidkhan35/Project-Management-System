import { TabBar } from "../components/TabBar";
import { ProgressCard } from "../components/ProgressCard";
import { HistoryTimeline } from "../components/HistoryTimeline";
import { TaskDetails } from "../components/TaskDetails";
import { Breadcrumb } from "../components/Breadcrumb";
import { CommentSection } from "../components/CommentSection";
import { BlockerSection } from "../components/BlockerSection";
import { useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Columns3,
  Folder,
  LayoutGrid,
  List,
  Plus,
  Users,
} from "lucide-react";
import { useApp } from "../lib/context";
import { all, request } from "../services/api";
import { dateLabel, errorText, human, today } from "../lib/utils";
import {
  AvatarStack,
  Combobox,
  EmptyState,
  ErrorState,
  Modal,
  MultiSelect,
  PriorityBadge,
  SearchBox,
  Skeleton,
  StatusPill,
  useToast,
} from "../components/ui";
import { DataTable } from "../components/DataTable";
import { WorkflowMenu } from "../components/WorkflowMenu";
import type { Project } from "../services/types";
export default function Projects() {
  const a = useApp(),
    nav = useNavigate(),
    toast = useToast();
  const { projectId, "*": childPath } = useParams();
  const [params, setParams] = useSearchParams();
  const section = ["tasks", "discussion", "blockers", "history"].includes(
    params.get("section") ?? "",
  )
    ? params.get("section")!
    : "tasks";
  const taskId = childPath?.startsWith("tasks/")
    ? Number(childPath.split("/")[1])
    : null;
  const task = a.data.tasks.find(
    (t) => t.id === taskId && t.project_id === Number(projectId),
  );
  const [blockedIds, setBlockedIds] = useState<number[] | null>(null);
  const setSection = (value: string) => {
    const next = new URLSearchParams(params);
    next.set("section", value);
    setParams(next);
  };

  const [view, setView] = useState("cards"),
    [search, setSearch] = useState(""),
    [status, setStatus] = useState(""),
    [membersOpen, setMembersOpen] = useState(false),
    [members, setMembers] = useState<string[]>([]),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const manager = a.data.user.role === "admin_manager";
  const project = a.data.projects.find((p) => p.id === Number(projectId));
  const records = a.data.projects.filter(
    (p) =>
      (!status || p.status === status) &&
      p.name.toLowerCase().includes(search.toLowerCase()),
  );
  const people = (p: Project) =>
    a.data.memberships
      .filter((m) => m.project_id === p.id && !m.left_at)
      .map((m) => a.person(m.user_id));
  async function addMembers() {
    if (!project) return;
    setBusy(true);
    setError("");
    let done = 0;
    try {
      for (const id of members) {
        await request(`/projects/${project.id}/members`, "POST", {
          user_id: Number(id),
        });
        done++;
      }
      setMembersOpen(false);
      setMembers([]);
      toast(`${done} members added.`);
      a.refresh();
    } catch (e) {
      setMembers((old) => old.slice(done));
      setError(
        `${done} added. ${errorText(e)} Other selections were not changed.`,
      );
      a.refresh();
    } finally {
      setBusy(false);
    }
  }
  if (projectId && !project)
    return (
      <EmptyState
        title="Project unavailable"
        description="It may be unavailable to your account."
        action={
          <Link className="button primary" to="/projects">
            All projects
          </Link>
        }
      />
    );
  if (project)
    return (
      <>
        <div className="page-heading">
          <div>
            <Breadcrumb
              items={[
                { label: "Home", to: "/" },
                { label: "Projects", to: "/projects" },
                { label: project.name },
              ]}
            />
            <Link className="text-button" to="/projects">
              ← Back to projects
            </Link>
            <h1>{project.name}</h1>
            <p>
              {project.description ??
                "A shared place to bring this project to life."}
            </p>
          </div>
          <div className="heading-actions">
            <WorkflowMenu
              area="Projects"
              names={[
                "change_project_status",
                "add_project_member",
                "remove_project_member",
              ]}
              context={{ project_id: project.id }}
            />
            {manager && (
              <button
                className="button primary"
                onClick={() =>
                  a.open("update_project", { project_id: project.id }, project)
                }
              >
                Edit project
              </button>
            )}
          </div>
        </div>
        <div className="project-overview card">
          <div>
            <small>Project status</small>
            {manager ? (
              <button
                className="unstyled"
                onClick={() =>
                  a.open(
                    "change_project_status",
                    { project_id: project.id },
                    { status: project.status },
                  )
                }
              >
                <StatusPill value={project.status} />
              </button>
            ) : (
              <StatusPill value={project.status} />
            )}
          </div>
          <div>
            <small>Target date</small>
            <strong>{dateLabel(project.target_end_date)}</strong>
          </div>
          <div>
            <small>Team</small>
            <AvatarStack names={people(project)} />
          </div>
        </div>
        <section className="card">
          <ProgressCard
            projectIds={[project.id]}
            scope={project.name}
            onBlocked={(ids) => {
              setBlockedIds(ids);
              setSection("tasks");
            }}
          />
        </section>
        <TabBar
          label="Project sections"
          value={section}
          onChange={setSection}
          tabs={[
            { id: "tasks", label: "Tasks" },
            { id: "discussion", label: "Discussion" },
            { id: "blockers", label: "Blockers" },
            { id: "history", label: "Progress & scope history" },
          ]}
        >
          {section === "discussion" && (
            <section className="card">
              <CommentSection
                kind="projects"
                id={project.id}
                readOnly={project.status === "archived"}
              />
            </section>
          )}
          {section === "blockers" && (
            <section className="card">
              <BlockerSection
                kind="projects"
                id={project.id}
                readOnly={project.status === "archived"}
              />
            </section>
          )}
          {section === "history" && (
            <section className="card">
              <ProgressCard
                projectIds={[project.id]}
                scope={`Current scope · ${project.name}`}
              />
              <HistoryTimeline projectId={project.id} />
            </section>
          )}
          {section === "tasks" && (
            <div className="detail-columns">
              <section className="card">
                <div className="section-heading">
                  <h2>Project tasks</h2>
                  {manager && (
                    <button
                      className="button primary small"
                      onClick={() =>
                        a.open("create_main_task", { project_id: project.id })
                      }
                    >
                      <Plus size={15} />
                      Add task
                    </button>
                  )}
                </div>
                {blockedIds && (
                  <button
                    className="button secondary"
                    onClick={() => setBlockedIds(null)}
                  >
                    Showing blocked tasks · Show all
                  </button>
                )}
                {a.data.tasks
                  .filter(
                    (t) =>
                      t.project_id === project.id &&
                      (!blockedIds || blockedIds.includes(t.id)),
                  )
                  .map((t) => (
                    <Link
                      className="project-task"
                      key={t.id}
                      to={`/projects/${project.id}/tasks/${t.id}?section=tasks&tab=overview`}
                    >
                      <span>
                        <strong>{t.title}</strong>
                        <small>
                          {a.person(t.assignee_id)} ·{" "}
                          {t.parent_task_id ? "Subtask" : "Main task"}
                          {a.data.tasks.some(
                            (other) =>
                              other.id !== t.id &&
                              other.project_id === t.project_id &&
                              other.title.trim().toLowerCase() ===
                                t.title.trim().toLowerCase(),
                          ) &&
                            " · Same title as another task — compare details"}
                        </small>
                      </span>
                      <PriorityBadge value={t.priority} />
                      <StatusPill value={t.status} />
                      <ArrowUpRight size={16} />
                    </Link>
                  ))}
                {!a.data.tasks.some((t) => t.project_id === project.id) && (
                  <EmptyState
                    title="A fresh start"
                    description="Add a main task to get this project moving."
                  />
                )}
              </section>
              <aside className="card">
                <div className="section-heading">
                  <h2>Project team</h2>
                  {manager && (
                    <button
                      className="icon-button"
                      aria-label="Add project members"
                      onClick={() => setMembersOpen(true)}
                    >
                      <Plus size={18} />
                    </button>
                  )}
                </div>
                {people(project).map((name, i) => (
                  <div className="team-row" key={i}>
                    <Users size={16} />
                    <span>{name}</span>
                    {manager && (
                      <button
                        className="text-button danger"
                        onClick={() =>
                          a.open("remove_project_member", {
                            project_id: project.id,
                            user_id: a.data.memberships.filter(
                              (m) => m.project_id === project.id && !m.left_at,
                            )[i].user_id,
                          })
                        }
                      >
                        Remove
                      </button>
                    )}
                  </div>
                ))}
                <hr />
                <button
                  className="button secondary full"
                  onClick={() => setSection("history")}
                >
                  Progress & scope history
                </button>
                <button
                  className="button secondary full"
                  onClick={() => setSection("blockers")}
                >
                  View project blockers
                </button>
              </aside>
            </div>
          )}
        </TabBar>
        {task && (
          <TaskDetails
            task={task}
            close={() =>
              nav(`/projects/${project.id}?section=${section}`, {
                replace: true,
              })
            }
          />
        )}
        {taskId && !task && (
          <EmptyState
            title="Task unavailable"
            description="It may have been archived or access changed."
            action={<Link to={`/projects/${project.id}`}>Back to project</Link>}
          />
        )}
        <Modal
          open={membersOpen}
          onClose={() => setMembersOpen(false)}
          title="Add project members"
          description={project.name}
          dirty={members.length > 0}
          busy={busy}
        >
          <MultiSelect
            label="People"
            values={members}
            onChange={setMembers}
            options={a.data.people
              .filter(
                (p) =>
                  p.is_active &&
                  p.role === "employee" &&
                  !a.data.memberships.some(
                    (m) =>
                      m.project_id === project.id &&
                      m.user_id === p.id &&
                      !m.left_at,
                  ),
              )
              .map((p) => ({
                value: String(p.id),
                label: p.full_name,
                detail: p.email,
              }))}
          />
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
          <button
            className="button primary"
            disabled={busy || !members.length}
            onClick={() => void addMembers()}
          >
            {busy ? "Adding…" : `Add ${members.length || ""} members`}
          </button>
        </Modal>
      </>
    );
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">From an idea to done</span>
          <h1>Projects</h1>
          <p>Give every initiative a clear home, owner, and next step.</p>
        </div>
        <div className="heading-actions">
          {manager && (
            <button
              className="button primary"
              onClick={() =>
                a.open("create_project", {}, { start_date: today() })
              }
            >
              <Plus size={17} />
              New project
            </button>
          )}
        </div>
      </div>
      <div className="project-toolbar">
        <SearchBox
          value={search}
          onChange={setSearch}
          placeholder="Search projects…"
        />
        <Combobox
          label="Project status"
          value={status}
          onChange={setStatus}
          options={[
            { value: "", label: "All statuses" },
            ...["planned", "active", "completed", "archived"].map((s) => ({
              value: s,
              label: human(s),
            })),
          ]}
        />
        <div className="segmented" aria-label="Project view">
          {[
            { id: "cards", label: "Cards", icon: <LayoutGrid size={16} /> },
            { id: "board", label: "Board", icon: <Columns3 size={16} /> },
            { id: "list", label: "List", icon: <List size={16} /> },
          ].map((v) => (
            <button
              key={v.id}
              aria-pressed={view === v.id}
              className={view === v.id ? "selected" : ""}
              onClick={() => setView(v.id)}
            >
              {v.icon}
              <span>{v.label}</span>
            </button>
          ))}
        </div>
      </div>
      {view === "list" ? (
        <section className="card">
          <DataTable
            name="Projects"
            rows={records}
            columns={[
              {
                accessorKey: "name",
                header: "Project",
                cell: ({ row }) => (
                  <Link
                    className="row-link"
                    to={`/projects/${row.original.id}`}
                  >
                    {row.original.name}
                  </Link>
                ),
              },
              {
                accessorKey: "status",
                header: "Status",
                cell: ({ row }) => <StatusPill value={row.original.status} />,
              },
              {
                accessorKey: "target_end_date",
                header: "Target date",
                cell: ({ getValue }) => dateLabel(getValue()),
              },
              {
                id: "team",
                header: "Team",
                cell: ({ row }) => (
                  <AvatarStack names={people(row.original as Project)} />
                ),
              },
              {
                id: "open",
                header: "",
                cell: ({ row }) => (
                  <button
                    className="icon-button"
                    aria-label={`Open ${row.original.name}`}
                    onClick={() => nav(`/projects/${row.original.id}`)}
                  >
                    <ArrowUpRight size={16} />
                  </button>
                ),
              },
            ]}
          />
        </section>
      ) : (
        <div className={view === "board" ? "project-board" : "project-grid"}>
          {(view === "board"
            ? ["planned", "active", "completed", "archived"]
            : ["all"]
          ).map((column) => (
            <div
              className={view === "board" ? "board-column" : "project-cards"}
              key={column}
            >
              {column !== "all" && (
                <h3>
                  <StatusPill value={column} />
                  <span>
                    {records.filter((p) => p.status === column).length}
                  </span>
                </h3>
              )}
              {records
                .filter((p) => column === "all" || p.status === column)
                .map((p, i) => (
                  <article className="card project-card" key={p.id}>
                    <div className="section-heading">
                      <span className={`project-icon color-${i % 4}`}>
                        <Folder size={22} />
                      </span>
                      {manager ? (
                        <button
                          className="unstyled"
                          aria-label={`Change status for ${p.name}`}
                          onClick={() =>
                            a.open(
                              "change_project_status",
                              { project_id: p.id },
                              { status: p.status },
                            )
                          }
                        >
                          <StatusPill value={p.status} />
                        </button>
                      ) : (
                        <StatusPill value={p.status} />
                      )}
                    </div>
                    <Link className="project-title" to={`/projects/${p.id}`}>
                      {p.name}
                    </Link>
                    <p>{p.description ?? "Ready for the next chapter."}</p>
                    <ProgressCard projectIds={[p.id]} scope={p.name} />
                    <div className="project-card-footer">
                      <AvatarStack names={people(p)} />
                      <span>{dateLabel(p.target_end_date)}</span>
                    </div>
                  </article>
                ))}
            </div>
          ))}
        </div>
      )}
      {!records.length && (
        <EmptyState
          title="No matching projects"
          description="Try another filter or start a new project."
        />
      )}
    </>
  );
}
