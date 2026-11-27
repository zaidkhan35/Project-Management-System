import { NotificationBell } from "./NotificationBell";
import { useEffect, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { Command } from "cmdk";
import {
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronsLeft,
  Command as CommandIcon,
  FileText,
  Folder,
  HelpCircle,
  Home,
  Inbox,
  Layers,
  LogOut,
  Menu,
  Moon,
  Orbit,
  Plus,
  Search,
  Settings,
  Sun,
  Users,
  X,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useApp } from "../lib/context";
import { all, previewMode, request } from "../services/api";
import { remember, storage, today } from "../lib/utils";
import { Avatar, Modal, useToast } from "./ui";
const nav = [
  { to: "/", name: "Dashboard", icon: Home },
  { to: "/tasks", name: "Tasks", icon: Layers },
  { to: "/projects", name: "Projects", icon: Folder },
  { to: "/team", name: "Team", icon: Users },
  { to: "/calendar", name: "Calendar", icon: CalendarDays },
  { to: "/reports", name: "Reports", icon: FileText },
  { to: "/inbox", name: "Inbox", icon: Inbox },
];
export default function AppShell({
  theme,
  toggle,
  logout,
}: {
  theme: string;
  toggle: () => void;
  logout: () => void;
}) {
  const a = useApp(),
    location = useLocation(),
    navigate = useNavigate(),
    toast = useToast();
  const [collapsed, setCollapsed] = useState(storage("orbit-sidebar", false)),
    [mobile, setMobile] = useState(false),
    [command, setCommand] = useState(false),
    [profile, setProfile] = useState(false),
    [workspace, setWorkspace] = useState(false);
  const unreadQuery = useQuery({
    queryKey: ["notification-count", a.data.user.id],
    queryFn: () => request("/notifications/unread-count"),
    refetchInterval: 30000,
  });
  const unread = unreadQuery.data?.unread_count ?? 0;
  const [recent, setRecent] = useState<string[]>(
    storage(`orbit-recent:${a.data.user.id}`, []),
  );
  useEffect(() => {
    function handle(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      const typing =
        ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) ||
        target.isContentEditable;
      if (
        ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") ||
        (e.key === "/" && !typing)
      ) {
        e.preventDefault();
        setCommand(true);
      }
    }
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, []);
  useEffect(() => {
    setMobile(false);
  }, [location.pathname]);
  function visit(path: string) {
    navigate(path);
    setCommand(false);
    setRecent((old) => {
      const next = [path, ...old.filter((p) => p !== path)].slice(0, 5);
      remember(`orbit-recent:${a.data.user.id}`, next);
      return next;
    });
  }
  const quick = [
    { name: "New project", action: "create_project" },
    { name: "Create task", action: "create_main_task" },
    { name: "Invite teammate", action: "create_account_invitation" },
    {
      name:
        a.data.user.role === "admin_manager"
          ? "Reporting controls"
          : "Open my report",
      path: "/reports",
    },
    { name: "Request leave", action: "create_leave_request" },
  ].filter(
    (item) => !item.action || a.operations.some((o) => o.name === item.action),
  );
  const sidebar = (
    <>
      <button
        className="workspace-switcher"
        onClick={() => setWorkspace(true)}
        aria-label="Office workspace details"
      >
        <span className="logo-mark">
          <Orbit size={23} />
        </span>
        <span className="sidebar-label">
          <strong>orbit</strong>
          <small>Office workspace</small>
        </span>
        <ChevronDown size={14} className="sidebar-label" />
      </button>
      <button
        className="sidebar-search"
        onClick={() => setCommand(true)}
        aria-label="Search workspace"
      >
        <Search size={16} />
        <span className="sidebar-label">
          Search anything<kbd>/</kbd>
        </span>
      </button>
      <span className="nav-heading sidebar-label">WORKSPACE</span>
      <nav aria-label="Main navigation">
        {nav.map((item) => (
          <NavLink
            end={item.to === "/"}
            key={item.to}
            to={item.to}
            title={item.name}
            className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
          >
            <item.icon size={19} />
            <span className="sidebar-label">{item.name}</span>
            {item.to === "/inbox" && unread > 0 && (
              <span className="nav-count sidebar-label">{unread}</span>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-projects sidebar-label">
        <div className="nav-heading">
          YOUR PROJECTS
          {a.data.user.role === "admin_manager" && (
            <button
              className="icon-button"
              aria-label="Create project"
              onClick={() => a.open("create_project")}
            >
              <Plus size={13} />
            </button>
          )}
        </div>
        {a.data.projects
          .filter((p) => p.status === "active")
          .slice(0, 4)
          .map((p, i) => (
            <details
              key={p.id}
              open={
                location.pathname.startsWith(`/projects/${p.id}/`) ||
                location.pathname === `/projects/${p.id}`
              }
              className={
                location.pathname === `/projects/${p.id}` ||
                location.pathname.startsWith(`/projects/${p.id}/`)
                  ? "active-project"
                  : ""
              }
            >
              <summary>
                <i className={`project-dot color-${i % 4}`} />
                <span>{p.name}</span>
              </summary>
              <Link to={`/projects/${p.id}`}>Overview</Link>
              <Link to={`/projects/${p.id}?section=tasks`}>Tasks</Link>
            </details>
          ))}
      </div>
      <div className="sidebar-bottom">
        <NavLink className="nav-item" to="/settings" title="Settings">
          <Settings size={19} />
          <span className="sidebar-label">Settings & help</span>
        </NavLink>
        <div className="sidebar-controls">
          <button
            className="icon-button"
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            onClick={toggle}
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <button
            className="icon-button collapse-control"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() =>
              setCollapsed((old) => {
                remember("orbit-sidebar", !old);
                return !old;
              })
            }
          >
            <ChevronsLeft size={18} />
          </button>
        </div>
        <button
          className="sidebar-profile"
          onClick={() => setProfile(true)}
          aria-label="Open account menu"
        >
          <Avatar name={a.data.user.full_name} />
          <span className="sidebar-label">
            <strong>{a.data.user.full_name}</strong>
            <small>
              {a.data.user.role === "admin_manager"
                ? "Workspace manager"
                : a.data.user.seniority + " employee"}
            </small>
          </span>
        </button>
      </div>
    </>
  );
  return (
    <div className={`app-layout ${collapsed ? "rail" : ""}`}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">{sidebar}</aside>
      <div className="main-column">
        {previewMode && (
          <div className="preview-banner">
            DESIGN PREVIEW · Sample data only · No changes reach your database
          </div>
        )}
        <header className="topbar">
          <div className="breadcrumbs">
            <button
              className="icon-button mobile-menu"
              aria-label="Open navigation"
              onClick={() => setMobile(true)}
            >
              <Menu size={20} />
            </button>
            <Link to="/">Home</Link>
            <span>/</span>
            <strong>
              {nav.find(
                (n) => n.to !== "/" && location.pathname.startsWith(n.to),
              )?.name ??
                (location.pathname === "/settings" ? "Settings" : "Dashboard")}
            </strong>
          </div>
          <button className="global-search" onClick={() => setCommand(true)}>
            <Search size={16} />
            <span>Search anything…</span>
            <kbd>Ctrl K</kbd>
          </button>
          <div className="topbar-actions">
            <button
              className="icon-button"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              onClick={toggle}
            >
              {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
            </button>
            <NotificationBell />
            <button
              className="unstyled"
              onClick={() => setProfile(true)}
              aria-label="Open profile"
            >
              <Avatar name={a.data.user.full_name} />
            </button>
          </div>
        </header>
        <main id="main" className="main-content">
          <Outlet />
        </main>
        <footer className="app-footer">
          <span>Office PMS · Built around your work</span>
          <span>{today()} · Pakistan time</span>
        </footer>
      </div>
      <Modal
        open={mobile}
        onClose={() => setMobile(false)}
        title="Workspace navigation"
        description="Choose a page."
      >
        <div className="mobile-sidebar">{sidebar}</div>
      </Modal>
      <Modal
        open={workspace}
        onClose={() => setWorkspace(false)}
        title="Office workspace"
        description="Your team shares one workspace."
      >
        <p>
          You’re connected to your office’s projects, tasks, and reports.
          Multiple workspaces are not supported by this backend.
        </p>
        <button
          className="button secondary"
          onClick={() => setWorkspace(false)}
        >
          Back to work
        </button>
      </Modal>
      <Modal
        open={profile}
        onClose={() => setProfile(false)}
        title={a.data.user.full_name}
        description={a.data.user.email}
      >
        <div className="action-grid">
          <button
            className="button secondary"
            onClick={() => {
              setProfile(false);
              navigate("/settings");
            }}
          >
            Account & preferences
          </button>
          <button
            className="button danger secondary"
            onClick={() => {
              setProfile(false);
              logout();
            }}
          >
            <LogOut size={16} />
            Sign out
          </button>
        </div>
      </Modal>
      <Modal
        open={command}
        onClose={() => setCommand(false)}
        title="Find your next step"
        description="Search projects, tasks, people, or start something new."
      >
        <Command loop label="Global search" className="command-palette">
          <div className="command-input">
            <Search size={18} />
            <Command.Input
              autoFocus
              placeholder="What are you looking for?"
              aria-label="Global search"
            />
          </div>
          <Command.List>
            <Command.Empty>
              No matches. Try a project, task or teammate name.
            </Command.Empty>
            <Command.Group heading="Quick create">
              {quick.map((item) => (
                <Command.Item
                  key={item.name}
                  onSelect={() => {
                    setCommand(false);
                    if (item.path) visit(item.path);
                    else a.open(item.action!);
                  }}
                >
                  <Plus size={17} />
                  {item.name}
                </Command.Item>
              ))}
            </Command.Group>
            {recent.length > 0 && (
              <Command.Group heading="Recent places">
                {recent.map((path) => {
                  const label = path.startsWith("/projects/")
                    ? a.project(Number(path.split("/").pop()))
                    : path.startsWith("/tasks?task=")
                      ? a.task(Number(path.split("=").pop()))
                      : (nav.find((n) => n.to === path)?.name ?? "Workspace");
                  return (
                    <Command.Item key={path} onSelect={() => visit(path)}>
                      <Folder size={16} />
                      {label}
                    </Command.Item>
                  );
                })}
              </Command.Group>
            )}
            <Command.Group heading="Projects">
              {a.data.projects.map((p) => (
                <Command.Item
                  key={p.id}
                  value={`project ${p.name}`}
                  onSelect={() => visit(`/projects/${p.id}`)}
                >
                  <Folder size={16} />
                  {p.name}
                  <small>{p.status}</small>
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="Tasks">
              {a.data.tasks.map((t) => (
                <Command.Item
                  key={t.id}
                  value={`task ${t.title} ${a.project(t.project_id)}`}
                  onSelect={() => visit(`/tasks?task=${t.id}`)}
                >
                  <Layers size={16} />
                  <span>
                    {t.title}
                    <small>{a.project(t.project_id)}</small>
                  </span>
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="People">
              {a.data.people.map((p) => (
                <Command.Item
                  key={p.id}
                  value={`person ${p.full_name} ${p.email}`}
                  onSelect={() => {
                    visit("/team");
                    toast(`Find ${p.full_name} in the team directory.`, "info");
                  }}
                >
                  <Avatar name={p.full_name} size="small" />
                  {p.full_name}
                </Command.Item>
              ))}
            </Command.Group>
          </Command.List>
          <div className="command-footer">
            <span>↑ ↓ Navigate</span>
            <span>↵ Open</span>
            <span>Esc Close</span>
          </div>
        </Command>
      </Modal>
    </div>
  );
}
