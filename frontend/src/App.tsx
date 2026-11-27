import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Route, Routes, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AppContext } from "./lib/context";
import {
  getSpec,
  request,
  workspace,
  ApiError,
  previewMode,
} from "./services/api";
import { catalog, canUse, schemaOf } from "./services/catalog";
import { remember, storage, errorText, today } from "./lib/utils";
import type { User, Row, Operation } from "./services/types";
import { ErrorState, Skeleton, useToast } from "./components/ui";
import { ActionDrawer } from "./components/ActionDrawer";
import AppShell from "./components/AppShell";
import Dashboard from "./pages/Dashboard";
import Tasks from "./pages/Tasks";
import Projects from "./pages/Projects";
import Team from "./pages/Team";
import Reports from "./pages/Reports";
import CalendarPage from "./pages/CalendarPage";
import Inbox from "./pages/Inbox";
import Settings from "./pages/Settings";
import Auth, { hasAuthLink } from "./pages/Auth";
function Application() {
  const client = useQueryClient(),
    toast = useToast(),
    navigate = useNavigate();
  const [theme, setTheme] = useState(storage("orbit-theme", "dark"));
  const [authLink, setAuthLink] = useState(hasAuthLink);
  const [stack, setStack] = useState<
    { id: number; op: Operation; context: Row; prefill: Row }[]
  >([]);
  const sequence = useRef(0);
  const [signingOut, setSigningOut] = useState(false);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    remember("orbit-theme", theme);
  }, [theme]);
  const user = useQuery({
    queryKey: ["session"],
    queryFn: async () => {
      try {
        return await request<User>("/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    retry: false,
  });
  const spec = useQuery({
    queryKey: ["spec"],
    queryFn: ({ signal }) => getSpec(signal),
    enabled: !!user.data && !authLink,
    staleTime: Infinity,
  });
  const data = useQuery({
    queryKey: ["workspace", user.data?.id],
    queryFn: ({ signal }) => workspace(user.data!, signal),
    enabled: !!user.data && !authLink,
  });
  useEffect(() => {
    const expired = () => {
      client.clear();
      setStack([]);
      client.setQueryData(["session"], null);
      navigate("/");
    };
    window.addEventListener("pms-session-expired", expired);
    return () => window.removeEventListener("pms-session-expired", expired);
  }, [client, navigate]);
  const refresh = () => {
    client.invalidateQueries({
      predicate: (q) => q.queryKey[0] !== "session" && q.queryKey[0] !== "spec",
    });
  };
  const done = () => {
    setAuthLink(false);
    client.invalidateQueries({ queryKey: ["session"] });
    navigate("/");
  };
  async function logout() {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await request("/auth/logout", "POST");
      client.clear();
      client.setQueryData(["session"], null);
      setStack([]);
      navigate("/");
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        client.clear();
        client.setQueryData(["session"], null);
        setStack([]);
      } else toast(errorText(e), "error");
    } finally {
      setSigningOut(false);
    }
  }
  if (user.isPending)
    return (
      <div className="boot">
        <h1>Opening your workspace</h1>
        <Skeleton count={3} />
      </div>
    );
  if (user.error)
    return (
      <div className="boot">
        <ErrorState error={user.error} retry={() => user.refetch()} />
      </div>
    );
  if (!user.data || authLink) return <Auth done={done} />;
  if (spec.isPending || data.isPending)
    return (
      <div className="boot">
        <h1>Getting everything ready</h1>
        <p>Loading projects, people and task history.</p>
        <Skeleton count={4} />
      </div>
    );
  if (spec.error || data.error || !spec.data || !data.data)
    return (
      <div className="boot">
        <ErrorState
          error={spec.error ?? data.error ?? "Workspace unavailable"}
          retry={() => {
            spec.refetch();
            data.refetch();
          }}
        />
        <button className="button secondary" onClick={() => void logout()}>
          Sign out
        </button>
      </div>
    );
  const operations = catalog(spec.data).filter((op) => canUse(op, user.data!));
  function open(name: string, context: Row = {}, prefill: Row = {}) {
    if (name === "get_project_progress") {
      navigate(
        context.project_id
          ? `/projects/${context.project_id}?section=history`
          : "/projects",
      );
      return;
    }
    if (
      [
        "get_task_assignment_history",
        "get_task_progress_history",
        "get_task_submission_history",
      ].includes(name)
    ) {
      const task = data.data?.tasks.find(
        (t) => t.id === Number(context.task_id),
      );
      navigate(
        task
          ? `/projects/${task.project_id}/tasks/${task.id}?tab=history`
          : "/tasks",
      );
      return;
    }
    if (name === "create_daily_report_draft" && !context.requirement_id) {
      navigate("/reports");
      return;
    }
    const op = operations.find((o) => o.name === name);
    if (!op) {
      toast(
        "This action is unavailable for your account or backend version.",
        "error",
      );
      return;
    }
    const fields = op.body
      ? (schemaOf(op.body, spec.data!).properties ?? {})
      : {};
    const defaults: Row = {};
    if (fields.start_date) defaults.start_date = today();
    if (fields.work_date) defaults.work_date = today();
    if (fields.project_id && !prefill.task_id)
      defaults.project_id = context.project_id ?? null;
    setStack((old) => [
      ...old,
      {
        id: ++sequence.current,
        op,
        context,
        prefill: { ...defaults, ...prefill },
      },
    ]);
  }
  const context = {
    data: data.data,
    spec: spec.data,
    operations,
    open,
    refresh,
    person: (id?: number) =>
      id
        ? (data.data!.people.find((p) => p.id === id)?.full_name ??
          "Unknown user")
        : "Unassigned",
    project: (id?: number) =>
      id
        ? (data.data!.projects.find((p) => p.id === id)?.name ??
          "Unavailable project")
        : "General update",
    task: (id?: number) =>
      id
        ? (data.data!.tasks.find((t) => t.id === id)?.title ??
          "Archived or unavailable task")
        : "General update",
  };
  return (
    <AppContext.Provider value={context}>
      <Routes>
        <Route
          element={
            <AppShell
              theme={theme}
              toggle={() =>
                setTheme((old) => (old === "dark" ? "light" : "dark"))
              }
              logout={() => void logout()}
            />
          }
        >
          <Route index element={<Dashboard />} />
          <Route path="tasks" element={<Tasks />} />
          <Route path="projects" element={<Projects />} />
          <Route path="projects/:projectId/*" element={<Projects />} />
          <Route path="team" element={<Team />} />
          <Route path="reports" element={<Reports />} />
          <Route path="calendar" element={<CalendarPage />} />
          <Route path="inbox" element={<Inbox />} />
          <Route
            path="settings"
            element={
              <Settings
                theme={theme}
                toggle={() =>
                  setTheme((old) => (old === "dark" ? "light" : "dark"))
                }
              />
            }
          />
          <Route
            path="*"
            element={
              <div className="card">
                <h1>Page not found</h1>
                <button
                  className="button primary"
                  onClick={() => navigate("/")}
                >
                  Go home
                </button>
              </div>
            }
          />
        </Route>
      </Routes>
      {stack.map((item) => (
        <ActionDrawer
          key={item.id}
          operation={item.op}
          context={item.context}
          prefill={item.prefill}
          close={() => setStack((old) => old.filter((x) => x.id !== item.id))}
        />
      ))}
    </AppContext.Provider>
  );
}
export default function App() {
  return (
    <BrowserRouter>
      <Application />
    </BrowserRouter>
  );
}
