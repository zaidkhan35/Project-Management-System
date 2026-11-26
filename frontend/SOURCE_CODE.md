# Office PMS frontend — complete source

See README.md for setup, architecture and API limitations. Generated route metadata, preview OpenAPI JSON, and the dependency lockfile are included as separate files in the ZIP.

## index.html

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="theme-color" content="#111118" />
    <title>Orbit · Office PMS</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>

```

## playwright.config.ts

```typescript
import { defineConfig, devices } from "@playwright/test";
export default defineConfig({
  testDir: "./tests/browser",
  use: { baseURL: "http://localhost:5175", trace: "retain-on-failure" },
  webServer: {
    command: "npm run dev -- --port 5175",
    url: "http://localhost:5175",
    reuseExistingServer: false,
    env: { VITE_PREVIEW_MODE: "true" },
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    {
      name: "mobile",
      use: { ...devices["iPhone 13"], defaultBrowserType: "chromium" },
    },
  ],
});

```

## src/App.tsx

```tsx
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
          "Name unavailable to this account")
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
          <Route path="projects/:projectId" element={<Projects />} />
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

```

## src/components/ActionDrawer.tsx

```tsx
import { useEffect, useMemo, useRef, useState } from "react";
import { useForm, Controller } from "react-hook-form";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { Plus, Trash2 } from "lucide-react";
import { useApp } from "../lib/context";
import { today, human, errorText, remember, storage } from "../lib/utils";
import { defaults, schemaOf, serialize } from "../services/catalog";
import { choicesFor } from "../services/choices";
import { all, request, ApiError, previewMode } from "../services/api";
import type { Operation, Row, Schema } from "../services/types";
import { Combobox, Drawer, ErrorState, Spinner, useToast } from "./ui";
import { RecordDetails } from "./RecordDetails";
function NamedPicker({
  name,
  value,
  change,
  values,
  operation,
  required,
}: {
  name: string;
  value: any;
  change: (v: any) => void;
  values: Row;
  operation: Operation;
  required: boolean;
}) {
  const a = useApp();
  const query = useQuery({
    queryKey: [
      "choices",
      name,
      operation.key,
      values.project_id,
      values.task_id,
      values.user_id,
      values.revision_id,
      a.data.user.id,
    ],
    queryFn: ({ signal }) =>
      choicesFor(name, values, a.data, operation, signal),
  });
  useEffect(() => {
    if (
      query.isSuccess &&
      value !== null &&
      value !== undefined &&
      value !== "" &&
      !query.data.some((o) => o.value === String(value))
    )
      change(null);
  }, [query.data, query.isSuccess, value]);
  const create =
    name === "project_id" && a.data.user.role === "admin_manager"
      ? () => a.open("create_project")
      : name === "specialty_id" && a.data.user.role === "admin_manager"
        ? () => a.open("create_specialty")
        : undefined;
  return (
    <>
      <Combobox
        label={human(name.replace(/_id$/, "")) + (required ? " *" : "")}
        value={value}
        onChange={(v) => change(v ? Number(v) : null)}
        options={[
          ...(!required
            ? [{ value: "", label: "None", detail: "Leave unassigned" }]
            : []),
          ...(query.data ?? []),
        ]}
        loading={query.isPending}
        error={query.error ? errorText(query.error) : undefined}
        onCreate={create}
        createLabel={`Create ${name === "project_id" ? "project" : "specialty"}`}
      />
      {!query.isPending && !query.data?.length && !query.error && (
        <small className="notice">
          No available {human(name.replace(/_id$/, "")).toLowerCase()} options.
          {!a.data.directoryAvailable &&
          /assignee|reviewer|replacement|responsible/.test(name)
            ? " The API does not expose an employee directory to your role. A manager can perform the assignment; preview mode contains sample choices."
            : " Create or load the related record first."}
        </small>
      )}
    </>
  );
}
function InputField({
  name,
  input,
  value,
  change,
  required,
  values,
  operation,
}: {
  name: string;
  input: Schema;
  value: any;
  change: (v: any) => void;
  required: boolean;
  values: Row;
  operation: Operation;
}) {
  const a = useApp();
  const s = schemaOf(input, a.spec);
  const [target, setTarget] = useState(
    value?.task_id ? "task" : value?.project_id ? "project" : "general",
  );
  if (s.properties) {
    const isEntry =
      "completed_work" in s.properties && "task_id" in s.properties;
    return (
      <div className="form-section">
        {isEntry && (
          <Combobox
            label="Update about"
            value={target}
            options={[
              { value: "general", label: "General daily update" },
              { value: "project", label: "A project" },
              { value: "task", label: "An assigned task" },
            ]}
            onChange={(v) => {
              setTarget(v);
              change({ ...value, task_id: null, project_id: null });
            }}
          />
        )}
        {Object.entries(s.properties)
          .filter(
            ([k]) =>
              !isEntry ||
              (k !== "task_id" && k !== "project_id") ||
              (target === "task" && k === "task_id") ||
              (target === "project" && k === "project_id"),
          )
          .map(([k, child]) => (
            <InputField
              key={k}
              name={k}
              input={child}
              required={!!s.required?.includes(k)}
              value={value?.[k]}
              change={(v) => change({ ...value, [k]: v })}
              values={{ ...values, ...value }}
              operation={operation}
            />
          ))}
      </div>
    );
  }
  if (s.type === "array") {
    const list = Array.isArray(value) ? value : [];
    return (
      <div className="entries">
        <div className="section-heading">
          <h3>{human(name)}</h3>
          <span>
            {list.length} / {s.maxItems ?? 30}
          </span>
        </div>
        {list.map((entry, i) => (
          <div className="entry-form" key={i}>
            <div className="section-heading">
              <strong>Work update {i + 1}</strong>
              <button
                type="button"
                className="icon-button"
                aria-label={`Remove entry ${i + 1}`}
                onClick={() => change(list.filter((_, j) => i !== j))}
              >
                <Trash2 size={15} />
              </button>
            </div>
            <InputField
              name="entry"
              input={s.items ?? {}}
              value={entry}
              change={(v) => change(list.map((old, j) => (i === j ? v : old)))}
              required
              values={values}
              operation={operation}
            />
          </div>
        ))}
        <button
          type="button"
          className="button secondary dashed"
          disabled={list.length >= (s.maxItems ?? 30)}
          onClick={() =>
            change([...list, defaults(s.items ?? {}, a.spec, true)])
          }
        >
          <Plus size={15} />
          Add work update
        </button>
      </div>
    );
  }
  if (name.endsWith("_id"))
    return (
      <NamedPicker
        name={name}
        value={value}
        change={change}
        values={values}
        operation={operation}
        required={required}
      />
    );
  if (s.enum)
    return (
      <Combobox
        label={human(name) + (required ? " *" : "")}
        value={value}
        onChange={(v) => change(v || null)}
        options={[
          ...(!required ? [{ value: "", label: "Any" }] : []),
          ...s.enum.map((v) => ({ value: String(v), label: human(String(v)) })),
        ]}
      />
    );
  if (s.type === "boolean")
    return (
      <label className="check-row">
        <input
          type="checkbox"
          checked={value === true}
          onChange={(e) => change(e.target.checked)}
        />
        <span>
          {human(name)}
          {name === "worker_stopped_confirmed" && (
            <small>
              Only confirm after checking that the original worker has stopped.
            </small>
          )}
        </span>
      </label>
    );
  const long =
    /description|note|reason|feedback|body|completed_work|remaining_work/.test(
      name,
    );
  const props = {
    value: value ?? "",
    required: required && !s.nullable,
    minLength: s.minLength,
    maxLength: s.maxLength,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      change(e.target.value === "" ? (s.nullable ? null : "") : e.target.value),
  };
  return (
    <label className="field">
      <span>
        {human(name)}
        {required && !s.nullable ? " *" : ""}
      </span>
      {long ? (
        <textarea
          {...props}
          rows={3}
          placeholder={
            name === "completed_work"
              ? "What did you accomplish?"
              : name === "remaining_work"
                ? "What comes next?"
                : "Add a short explanation…"
          }
        />
      ) : (
        <input
          {...props}
          type={
            s.format === "date"
              ? "date"
              : s.format === "date-time"
                ? "datetime-local"
                : s.format === "email"
                  ? "email"
                  : s.type === "integer" || s.type === "number"
                    ? "number"
                    : "text"
          }
          min={
            s.minimum ??
            (s.exclusiveMinimum !== undefined
              ? s.exclusiveMinimum + 1
              : undefined)
          }
          max={s.maximum}
          step={s.type === "integer" ? 1 : "any"}
        />
      )}{" "}
      {s.format === "date-time" && (
        <small>
          Time is entered in your device timezone and saved with its UTC offset.
        </small>
      )}
      {s.nullable && required && (
        <small>Leave empty to clear this field.</small>
      )}
    </label>
  );
}
export function ActionDrawer({
  operation,
  context = {},
  prefill = {},
  close,
}: {
  operation: Operation;
  context?: Row;
  prefill?: Row;
  close: () => void;
}) {
  const a = useApp();
  const toast = useToast();
  const saving = useRef(false);
  const [busy, setBusy] = useState(false),
    [result, setResult] = useState<any>(),
    [error, setError] = useState("");
  const params = operation.parameters.filter(
    (p) =>
      ["path", "query"].includes(p.in) && !["limit", "offset"].includes(p.name),
  );
  const initial = useMemo(() => {
    const values: Row = {};
    for (const p of params)
      values[p.name] =
        context[p.name] ??
        (p.name === "project_id" && operation.name === "create_main_task"
          ? storage<number | null>(`orbit-last-project:${a.data.user.id}`, null)
          : undefined) ??
        (p.schema?.format === "date"
          ? today()
          : defaults(p.schema ?? {}, a.spec, !!p.required));
    const body = operation.body
      ? { ...defaults(operation.body, a.spec, true), ...prefill }
      : undefined;
    if (body?.due_at) {
      const date = new Date(body.due_at);
      if (Number.isFinite(date.getTime()))
        body.due_at = new Date(
          date.getTime() - date.getTimezoneOffset() * 60000,
        )
          .toISOString()
          .slice(0, 16);
    }
    return { params: values, body };
  }, [operation.key]);
  const form = useForm<Row>({ defaultValues: initial, mode: "onChange" });
  const values = form.watch();
  function prepare(v: Row) {
    let path = operation.path;
    const query = new URLSearchParams();
    for (const p of params) {
      const val = serialize(
        p.schema ?? {},
        v.params?.[p.name],
        a.spec,
        !!p.required,
        human(p.name.replace("_id", "")),
      );
      if (p.in === "path")
        path = path.replace(`{${p.name}}`, encodeURIComponent(String(val)));
      else if (val !== undefined && val !== null)
        query.set(p.name, String(val));
    }
    return {
      path: path + (query.size ? "?" + query : ""),
      body: operation.body
        ? serialize(operation.body, v.body, a.spec, true, "Details")
        : undefined,
    };
  }
  const validator = z.any().superRefine((v, ctx) => {
    try {
      prepare(v);
    } catch (e) {
      ctx.addIssue({ code: "custom", message: errorText(e) });
    }
  });
  const validation = validator.safeParse(values);
  const execute = async (v: Row) => {
    if (saving.current) return;
    saving.current = true;
    setError("");
    try {
      const p = prepare(v);
      setBusy(true);
      const data =
        operation.method === "GET" &&
        operation.parameters.some((x) => x.name === "offset")
          ? await all(p.path)
          : await request(p.path, operation.method, p.body);
      setResult(data);
      form.reset(v);
      if (operation.method !== "GET") {
        a.refresh();
        toast(`${operation.label} completed`);
        remember(
          `orbit-last-project:${a.data.user.id}`,
          v.params?.project_id ?? v.body?.project_id ?? null,
        );
      }
    } catch (e) {
      setError(errorText(e));
      if (e instanceof ApiError)
        for (const [k, v] of Object.entries(e.fields))
          form.setError(`body.${k}`, { message: v });
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };
  return (
    <Drawer
      open
      onClose={close}
      title={operation.label}
      description={
        operation.method === "GET"
          ? "Choose the records you want to see."
          : "Select existing records by name. New titles and descriptions are written here."
      }
      dirty={form.formState.isDirty}
      busy={busy}
    >
      {context.__preview && (
        <section className="result-section">
          <h3>Work to review</h3>
          <RecordDetails value={context.__preview} />
        </section>
      )}
      <form onSubmit={form.handleSubmit(execute)}>
        <fieldset disabled={busy}>
          {params
            .filter((p) => context[p.name] === undefined)
            .map((p) => (
              <Controller
                key={p.name}
                name={`params.${p.name}`}
                control={form.control}
                render={({ field }) => (
                  <InputField
                    name={p.name}
                    input={p.schema ?? {}}
                    value={field.value}
                    change={field.onChange}
                    required={!!p.required}
                    values={{ ...context, ...values.params, ...values.body }}
                    operation={operation}
                  />
                )}
              />
            ))}
          {operation.body && (
            <Controller
              name="body"
              control={form.control}
              render={({ field }) => (
                <InputField
                  name="details"
                  input={operation.body!}
                  value={field.value}
                  change={field.onChange}
                  required
                  values={{ ...context, ...values.params, ...values.body }}
                  operation={operation}
                />
              )}
            />
          )}{" "}
          {Object.keys(context).length > 0 && (
            <p className="context-note">
              Opened from the selected record. Related references are already
              filled in.
            </p>
          )}{" "}
          {!validation.success && form.formState.isDirty && (
            <p className="field-error" role="status">
              {validation.error.issues[0].message}
            </p>
          )}
          {error && <ErrorState error={error} />}
          <div className="drawer-actions">
            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() => {
                if (
                  !form.formState.isDirty ||
                  confirm("Discard your unsaved changes?")
                )
                  close();
              }}
            >
              Cancel
            </button>
            <button
              className="button primary"
              disabled={busy || !validation.success}
            >
              {busy ? <Spinner /> : null}
              {operation.method === "GET"
                ? "Show results"
                : previewMode
                  ? "Preview action"
                  : "Confirm & save"}
            </button>
          </div>
        </fieldset>
      </form>
      {result !== undefined && (
        <section className="result-section">
          <h3>
            {operation.method === "GET" ? "Results" : "Saved successfully"}
          </h3>
          <RecordDetails value={result} />
        </section>
      )}
    </Drawer>
  );
}

```

## src/components/AppShell.tsx

```tsx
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
  Bell,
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
import { all, previewMode } from "../services/api";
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
  const [recent, setRecent] = useState<string[]>(
    storage(`orbit-recent:${a.data.user.id}`, []),
  );
  const notifications = useQuery({
    queryKey: ["notifications", a.data.user.id],
    queryFn: ({ signal }) => all("/notifications", signal),
  });
  const unread = notifications.data?.filter((n) => !n.read_at).length ?? 0;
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
    { name: "Write my report", path: "/reports" },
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
            <details key={p.id}>
              <summary>
                <i className={`project-dot color-${i % 4}`} />
                <span>{p.name}</span>
              </summary>
              <Link to={`/projects/${p.id}`}>Overview</Link>
              <Link to={`/tasks?project=${p.id}`}>Tasks</Link>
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
            <Link
              className="icon-button bell"
              aria-label={`Notifications, ${unread} unread`}
              to="/inbox"
            >
              <Bell size={20} />
              {unread > 0 && <i />}
            </Link>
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

```

## src/components/Calendar.tsx

```tsx
import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { today } from "../lib/utils";
export function Calendar({
  selected = today(),
  onSelect,
  dates = [],
}: {
  selected?: string;
  onSelect: (date: string) => void;
  dates?: string[];
}) {
  const [month, setMonth] = useState(() => new Date(selected + "T12:00:00"));
  const year = month.getFullYear(),
    m = month.getMonth();
  const first = new Date(year, m, 1);
  const count = new Date(year, m + 1, 0).getDate();
  const leading = (first.getDay() + 6) % 7;
  return (
    <div className="calendar">
      <div className="calendar-heading">
        <strong>
          {month.toLocaleDateString("en-GB", {
            month: "long",
            year: "numeric",
          })}
        </strong>
        <div>
          <button
            className="icon-button"
            aria-label="Previous month"
            onClick={() => setMonth(new Date(year, m - 1, 1))}
          >
            <ChevronLeft size={15} />
          </button>
          <button
            className="icon-button"
            aria-label="Next month"
            onClick={() => setMonth(new Date(year, m + 1, 1))}
          >
            <ChevronRight size={15} />
          </button>
        </div>
      </div>
      <div className="calendar-grid">
        {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d) => (
          <span className="weekday" key={d}>
            {d}
          </span>
        ))}
        {Array.from({ length: leading }, (_, i) => (
          <span key={"blank" + i} />
        ))}
        {Array.from({ length: count }, (_, i) => {
          const date = `${year}-${String(m + 1).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`;
          return (
            <button
              key={date}
              className={`${selected === date ? "selected" : ""} ${date === today() ? "today" : ""} ${dates.includes(date) ? "has-event" : ""}`}
              aria-label={date}
              aria-pressed={selected === date}
              onClick={() => onSelect(date)}
            >
              {i + 1}
            </button>
          );
        })}
      </div>
    </div>
  );
}

```

## src/components/Charts.tsx

```tsx
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
export function DonutChart({
  done,
  running,
  pending,
}: {
  done: number;
  running: number;
  pending: number;
}) {
  const data = [
    { name: "Completed", value: done },
    { name: "In progress", value: running },
    { name: "Pending", value: pending },
  ];
  const total = done + running + pending;
  return (
    <div className="donut">
      <div
        className="donut-graphic"
        role="img"
        aria-label={`${done} completed, ${running} in progress, ${pending} pending. ${total ? Math.round((done / total) * 100) : 0} percent completed.`}
      >
        <ResponsiveContainer width="100%" height={190}>
          <PieChart>
            <Pie
              data={total ? data : [{ name: "No tasks", value: 1 }]}
              dataKey="value"
              innerRadius={68}
              outerRadius={84}
              cornerRadius={5}
              paddingAngle={total ? 4 : 0}
              stroke="none"
              startAngle={90}
              endAngle={-270}
            >
              {(total ? data : [{ name: "Empty", value: 1 }]).map((_, i) => (
                <Cell
                  key={i}
                  fill={
                    total
                      ? ["var(--accent)", "var(--blue)", "var(--track)"][i]
                      : "var(--track)"
                  }
                />
              ))}
            </Pie>
            <Tooltip
              contentStyle={{
                background: "var(--panel)",
                border: "1px solid var(--border)",
                borderRadius: 10,
                color: "var(--text)",
              }}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="donut-center">
          <strong>
            {total ? Math.round((done / total) * 100) : 0}
            <span>%</span>
          </strong>
          <small>Completed</small>
        </div>
      </div>
      <div className="chart-legend">
        {data.map((item, i) => (
          <div key={item.name}>
            <i
              style={{
                background: ["var(--accent)", "var(--blue)", "var(--track)"][i],
              }}
            />
            <span>{item.name}</span>
            <strong>{item.value}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}
export function ProgressChart({
  data,
}: {
  data: { name: string; progress: number }[];
}) {
  return (
    <>
      <div className="bar-chart">
        <ResponsiveContainer width="100%" height={190}>
          <BarChart data={data}>
            <CartesianGrid
              stroke="var(--border)"
              vertical={false}
              strokeDasharray="3 3"
            />
            <XAxis
              dataKey="name"
              tick={{ fill: "var(--muted)", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              domain={[0, 100]}
              tick={{ fill: "var(--muted)", fontSize: 10 }}
              width={30}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: "var(--hover)" }}
              contentStyle={{
                background: "var(--panel)",
                border: "1px solid var(--border)",
                borderRadius: 10,
                color: "var(--text)",
              }}
            />
            <Bar
              dataKey="progress"
              name="Average progress (%)"
              fill="var(--accent)"
              radius={[5, 5, 0, 0]}
              maxBarSize={28}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="chart-values">
        <summary>View chart values</summary>
        {data.map((d) => (
          <p key={d.name}>
            {d.name}: {d.progress}%
          </p>
        ))}
      </details>
    </>
  );
}

```

## src/components/DataTable.tsx

```tsx
import { useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import type {
  ColumnDef,
  SortingState,
  VisibilityState,
  RowSelectionState,
} from "@tanstack/react-table";
import {
  ArrowDownUp,
  ChevronLeft,
  ChevronRight,
  Columns3,
  Download,
  Bookmark,
  Trash2,
} from "lucide-react";
import { csv, storage, remember } from "../lib/utils";
import { EmptyState, SearchBox, useToast } from "./ui";
import type { Row } from "../services/types";
export function DataTable({
  name,
  rows,
  columns,
  bulk,
  emptyAction,
}: {
  name: string;
  rows: Row[];
  columns: ColumnDef<Row, any>[];
  bulk?: (selected: Row[]) => void;
  emptyAction?: React.ReactNode;
}) {
  const displayName = name.replace(/-\d+$/, "");
  const saved = storage<{
    sorting: SortingState;
    visibility: VisibilityState;
    search: string;
  }>(`orbit-view:${name}`, { sorting: [], visibility: {}, search: "" });
  const [sorting, setSorting] = useState<SortingState>(saved.sorting),
    [visibility, setVisibility] = useState<VisibilityState>(saved.visibility),
    [selection, setSelection] = useState<RowSelectionState>({}),
    [search, setSearch] = useState(saved.search);
  const toast = useToast();
  const allColumns: ColumnDef<Row, any>[] = [
    {
      id: "select",
      header: ({ table }) => (
        <input
          type="checkbox"
          aria-label="Select this page"
          checked={table.getIsAllPageRowsSelected()}
          onChange={table.getToggleAllPageRowsSelectedHandler()}
        />
      ),
      cell: ({ row }) => (
        <input
          type="checkbox"
          aria-label={`Select row ${row.index + 1}`}
          checked={row.getIsSelected()}
          onChange={row.getToggleSelectedHandler()}
        />
      ),
      enableHiding: false,
      enableSorting: false,
    },
    ...columns,
  ];
  const table = useReactTable({
    data: rows,
    columns: allColumns,
    getRowId: (row, i) =>
      String(
        row.id ?? row.entry_id ?? row.requirement_id ?? row.revision_id ?? i,
      ),
    state: {
      sorting,
      columnVisibility: visibility,
      rowSelection: selection,
      globalFilter: search,
    },
    onSortingChange: setSorting,
    onColumnVisibilityChange: setVisibility,
    onRowSelectionChange: setSelection,
    onGlobalFilterChange: setSearch,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 8 } },
    enableRowSelection: true,
  });
  const selected = table
    .getFilteredSelectedRowModel()
    .rows.map((r) => r.original);
  return (
    <div className="data-table">
      <div className="table-toolbar">
        <SearchBox
          value={search}
          onChange={setSearch}
          placeholder={`Search ${displayName.toLowerCase()}…`}
        />
        <div className="toolbar-actions">
          <details className="column-picker">
            <summary className="button secondary">
              <Columns3 size={15} />
              Columns
            </summary>
            <div>
              {table
                .getAllLeafColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <label key={c.id}>
                    <input
                      type="checkbox"
                      checked={c.getIsVisible()}
                      onChange={c.getToggleVisibilityHandler()}
                    />
                    {typeof c.columnDef.header === "string"
                      ? c.columnDef.header
                      : c.id}
                  </label>
                ))}
            </div>
          </details>
          <button
            className="button secondary"
            onClick={() => {
              remember(`orbit-view:${name}`, { sorting, visibility, search });
              toast("View saved on this device.");
            }}
          >
            <Bookmark size={15} />
            Save view
          </button>
        </div>
      </div>
      {selected.length > 0 && (
        <div className="bulk-bar">
          <strong>{selected.length} selected</strong>
          <button
            className="button ghost"
            onClick={() => csv(selected, `${displayName.toLowerCase()}.csv`)}
          >
            <Download size={14} />
            Export selected
          </button>
          {bulk && (
            <button
              className="button ghost danger"
              onClick={() => bulk(selected)}
            >
              <Trash2 size={14} />
              Archive selected
            </button>
          )}
          <button className="button ghost" onClick={() => setSelection({})}>
            Clear
          </button>
        </div>
      )}
      {!rows.length ? (
        <EmptyState
          title={`No ${displayName.toLowerCase()} yet`}
          description="Your records will appear here when they are available."
          action={emptyAction}
        />
      ) : (
        <>
          <div className="table-scroll">
            <table>
              <thead>
                {table.getHeaderGroups().map((g) => (
                  <tr key={g.id}>
                    {g.headers.map((h) => (
                      <th key={h.id}>
                        {h.column.getCanSort() ? (
                          <button onClick={h.column.getToggleSortingHandler()}>
                            {flexRender(
                              h.column.columnDef.header,
                              h.getContext(),
                            )}
                            <ArrowDownUp size={12} />
                            {h.column.getIsSorted() === "asc"
                              ? " ↑"
                              : h.column.getIsSorted() === "desc"
                                ? " ↓"
                                : ""}
                          </button>
                        ) : (
                          flexRender(h.column.columnDef.header, h.getContext())
                        )}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody>
                {table.getRowModel().rows.map((r) => (
                  <tr key={r.id} data-selected={r.getIsSelected()}>
                    {r.getVisibleCells().map((c) => (
                      <td key={c.id}>
                        {flexRender(c.column.columnDef.cell, c.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!table.getFilteredRowModel().rows.length && (
            <EmptyState
              title="No matches"
              description="Try another search or clear your filters."
            />
          )}
          <div className="table-footer">
            <span>
              {table.getFilteredRowModel().rows.length} records ·{" "}
              {selected.length} selected
            </span>
            <div>
              <label className="sr-only" htmlFor={`size-${name}`}>
                Rows per page
              </label>
              <select
                id={`size-${name}`}
                value={table.getState().pagination.pageSize}
                onChange={(e) => table.setPageSize(Number(e.target.value))}
              >
                {[8, 20, 50].map((n) => (
                  <option value={n} key={n}>
                    {n} / page
                  </option>
                ))}
              </select>
              <button
                className="icon-button"
                aria-label="Previous page"
                disabled={!table.getCanPreviousPage()}
                onClick={() => table.previousPage()}
              >
                <ChevronLeft size={17} />
              </button>
              <span>
                Page {table.getState().pagination.pageIndex + 1} of{" "}
                {Math.max(1, table.getPageCount())}
              </span>
              <button
                className="icon-button"
                aria-label="Next page"
                disabled={!table.getCanNextPage()}
                onClick={() => table.nextPage()}
              >
                <ChevronRight size={17} />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

```

## src/components/RecordDetails.tsx

```tsx
import type { Row } from "../services/types";
import { useApp } from "../lib/context";
import { human, dateLabel } from "../lib/utils";
import { StatusPill, EmptyState } from "./ui";
export function RecordDetails({ value }: { value: any }) {
  const a = useApp();
  if (value === null || value === undefined)
    return <span className="muted">Not set</span>;
  if (Array.isArray(value))
    return value.length ? (
      <div className="record-list">
        {value.map((v, i) => (
          <RecordDetails key={i} value={v} />
        ))}
      </div>
    ) : (
      <EmptyState title="Nothing to show yet" />
    );
  if (typeof value !== "object") return <span>{String(value)}</span>;
  const r = value as Row;
  const refs: Record<string, string> = {
    project_id: a.project(r.project_id),
    task_id: a.task(r.task_id),
    user_id: a.person(r.user_id),
    employee_id: r.employee_name ?? a.person(r.employee_id),
    assignee_id: a.person(r.assignee_id),
    reviewer_id: a.person(r.reviewer_id),
    author_id: a.person(r.author_id),
    responsible_user_id: a.person(r.responsible_user_id),
  };
  return (
    <article className="record-detail">
      <dl>
        {Object.entries(r)
          .filter(([k]) => k !== "id" && !k.endsWith("_id") && k !== "token")
          .map(([k, v]) => (
            <div key={k}>
              <dt>{human(k)}</dt>
              <dd>
                {k === "status" || k === "requirement_state" ? (
                  <StatusPill value={String(v)} />
                ) : typeof v === "object" ? (
                  <RecordDetails value={v} />
                ) : typeof v === "boolean" ? (
                  v ? (
                    "Yes"
                  ) : (
                    "No"
                  )
                ) : k.endsWith("_at") || k.endsWith("_date") ? (
                  dateLabel(v as string)
                ) : (
                  String(v ?? "Not set")
                )}
              </dd>
            </div>
          ))}
        {Object.entries(refs)
          .filter(([k]) => r[k] != null)
          .map(([k, v]) => (
            <div key={k}>
              <dt>{human(k.replace("_id", ""))}</dt>
              <dd>{v}</dd>
            </div>
          ))}
      </dl>
      {r.token && (
        <p className="notice">
          Local testing invitation:{" "}
          <button
            className="text-button"
            onClick={() =>
              navigator.clipboard.writeText(
                `${location.origin}/accept-invitation#token=${r.token}`,
              )
            }
          >
            Copy invitation link
          </button>
        </p>
      )}
    </article>
  );
}

```

## src/components/WorkflowMenu.tsx

```tsx
import { useState } from "react";
import { MoreHorizontal, ArrowRight } from "lucide-react";
import { useApp } from "../lib/context";
import { Modal, SearchBox } from "./ui";
import type { Row } from "../services/types";
export function WorkflowMenu({
  area,
  context = {},
}: {
  area: string;
  context?: Row;
}) {
  const a = useApp();
  const [open, setOpen] = useState(false),
    [q, setQ] = useState("");
  const list = a.operations.filter(
    (o) => o.area === area && o.label.toLowerCase().includes(q.toLowerCase()),
  );
  return (
    <>
      <button className="button secondary" onClick={() => setOpen(true)}>
        <MoreHorizontal size={17} />
        More actions
      </button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={`${area} workflows`}
        description="Choose what you want to do. Existing records are selected by name."
      >
        <SearchBox value={q} onChange={setQ} placeholder="Find a workflow…" />
        <div className="workflow-list">
          {list.map((o) => (
            <button
              key={o.key}
              onClick={() => {
                setOpen(false);
                a.open(o.name, context);
              }}
            >
              <span>{o.label}</span>
              <ArrowRight size={16} />
            </button>
          ))}
        </div>
      </Modal>
    </>
  );
}

```

## src/components/ui.tsx

```tsx
import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import * as Popover from "@radix-ui/react-popover";
import { Command } from "cmdk";
import {
  Check,
  CheckCheck,
  ChevronDown,
  Plus,
  Search,
  X,
  AlertCircle,
  Inbox,
  LoaderCircle,
} from "lucide-react";
import { initials, human } from "../lib/utils";
import type { Choice } from "../services/types";
export function Avatar({
  name,
  size = "normal",
}: {
  name: string;
  size?: "normal" | "small";
}) {
  const hash = [...name].reduce((n, c) => n + c.charCodeAt(0), 0);
  return (
    <span
      className={`avatar ${size}`}
      style={{ "--avatar-hue": hash % 360 } as React.CSSProperties}
      aria-label={name}
    >
      {initials(name)}
    </span>
  );
}
export function AvatarStack({ names }: { names: string[] }) {
  return (
    <div className="avatar-stack" aria-label={names.join(", ")}>
      {names.slice(0, 4).map((name, i) => (
        <Avatar key={i} name={name} size="small" />
      ))}
      {names.length > 4 && (
        <span className="avatar small">+{names.length - 4}</span>
      )}
    </div>
  );
}
export function StatusPill({ value }: { value: string }) {
  return (
    <span className={`pill status-${value}`}>
      <i />
      {human(value)}
    </span>
  );
}
export function PriorityBadge({ value }: { value: string }) {
  return (
    <span className={`priority priority-${value}`}>
      <span aria-hidden="true">▰</span> {human(value)}
    </span>
  );
}
export function StatCard({
  label,
  value,
  detail,
  icon,
}: {
  label: string;
  value: ReactNode;
  detail?: string;
  icon?: ReactNode;
}) {
  return (
    <article className="stat">
      <div className="stat-label">
        {label}
        <span className="stat-icon">{icon}</span>
      </div>
      <strong>{value}</strong>
      <small>{detail ?? "Current workspace"}</small>
    </article>
  );
}
export function Skeleton({ count = 3 }: { count?: number }) {
  return (
    <div className="skeletons" aria-label="Loading" role="status">
      {Array.from({ length: count }, (_, i) => (
        <div className="skeleton" key={i} />
      ))}
    </div>
  );
}
export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Inbox size={25} />
      </span>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  );
}
export function ErrorState({
  error,
  retry,
}: {
  error: unknown;
  retry?: () => void;
}) {
  return (
    <div className="error-state" role="alert">
      <AlertCircle size={18} />
      <div>
        <strong>We couldn’t load this</strong>
        <p>{error instanceof Error ? error.message : String(error)}</p>
        {retry && (
          <button className="button secondary" onClick={retry}>
            Try again
          </button>
        )}
      </div>
    </div>
  );
}
export function Combobox({
  label,
  value,
  onChange,
  options,
  placeholder = "Search and choose…",
  disabled,
  loading,
  error,
  onCreate,
  createLabel = "Create new",
}: {
  label: string;
  value?: string | number | null;
  onChange: (value: string) => void;
  options: Choice[];
  placeholder?: string;
  disabled?: boolean;
  loading?: boolean;
  error?: string;
  onCreate?: () => void;
  createLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const selected = options.find((o) => o.value === String(value));
  return (
    <div className="field">
      <label id={id}>{label}</label>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger asChild>
          <button
            type="button"
            className="combo-trigger"
            role="combobox"
            aria-expanded={open}
            aria-labelledby={id}
            aria-invalid={!!error}
            disabled={disabled || loading}
          >
            <span>
              {loading ? "Loading options…" : (selected?.label ?? placeholder)}
            </span>
            <ChevronDown size={15} />
          </button>
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content
            className="combo-popover"
            align="start"
            sideOffset={6}
          >
            <Command loop label={`Search ${label}`}>
              <Command.Input
                aria-label={`Search ${label}`}
                placeholder="Type to filter…"
              />
              <Command.List>
                <Command.Empty>No matching options.</Command.Empty>
                {options.map((o) => (
                  <Command.Item
                    key={o.value}
                    value={`${o.label} ${o.detail ?? ""} ${o.value}`}
                    disabled={o.disabled}
                    onSelect={() => {
                      onChange(o.value);
                      setOpen(false);
                    }}
                  >
                    <Avatar name={o.label} size="small" />
                    <span>
                      <strong>{o.label}</strong>
                      <small>{o.detail}</small>
                    </span>
                    {o.value === String(value) && <Check size={16} />}
                  </Command.Item>
                ))}
              </Command.List>
              {onCreate && (
                <button
                  type="button"
                  className="combo-create"
                  onClick={() => {
                    setOpen(false);
                    onCreate();
                  }}
                >
                  <Plus size={16} />
                  {createLabel}
                </button>
              )}
            </Command>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {error && (
        <small className="field-error" role="alert">
          {error}
        </small>
      )}
    </div>
  );
}
export function MultiSelect({
  label,
  values,
  onChange,
  options,
}: {
  label: string;
  values: string[];
  onChange: (values: string[]) => void;
  options: Choice[];
}) {
  return (
    <div className="multi">
      <Combobox
        label={label}
        options={options.filter((o) => !values.includes(o.value))}
        onChange={(v) => onChange([...values, v])}
        placeholder={
          values.length
            ? `${values.length} selected · add another`
            : "Choose people…"
        }
      />
      <div className="chips">
        {values.map((v) => (
          <span className="chip" key={v}>
            {options.find((o) => o.value === v)?.label ??
              "Unavailable selection"}
            <button
              type="button"
              aria-label={`Remove ${options.find((o) => o.value === v)?.label ?? "selection"}`}
              onClick={() => onChange(values.filter((x) => x !== v))}
            >
              <X size={12} />
            </button>
          </span>
        ))}
      </div>
    </div>
  );
}
export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  drawer = false,
  dirty = false,
  busy = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  drawer?: boolean;
  dirty?: boolean;
  busy?: boolean;
}) {
  const close = () => {
    if (busy) return;
    if (dirty && !window.confirm("Discard your unsaved changes?")) return;
    onClose();
  };
  useEffect(() => {
    if (!dirty) return;
    const guard = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [dirty]);
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className={drawer ? "dialog drawer" : "dialog"}
          onInteractOutside={(e) => {
            e.preventDefault();
          }}
        >
          <div className="dialog-header">
            <div>
              <Dialog.Title>{title}</Dialog.Title>
              <Dialog.Description>
                {description ??
                  "Choose the details below. Your changes are saved only when you confirm."}
              </Dialog.Description>
            </div>
            <button
              className="icon-button"
              onClick={close}
              disabled={busy}
              aria-label="Close dialog"
            >
              <X size={20} />
            </button>
          </div>
          <div className="dialog-body">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export const Drawer = (props: React.ComponentProps<typeof Modal>) => (
  <Modal {...props} drawer />
);
type ToastItem = {
  id: number;
  text: string;
  type: "success" | "error" | "info";
  undo?: () => void;
};
const ToastContext = createContext<
  (text: string, type?: ToastItem["type"], undo?: () => void) => void
>(() => {});
export const useToast = () => useContext(ToastContext);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const counter = useRef(0);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const toast = (
    text: string,
    type: ToastItem["type"] = "success",
    undo?: () => void,
  ) => {
    const id = ++counter.current;
    setItems((old) => [...old, { id, text, type, undo }]);
    timers.current.push(
      setTimeout(
        () => setItems((old) => old.filter((x) => x.id !== id)),
        undo ? 5500 : 6500,
      ),
    );
  };
  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toast-stack" aria-live="polite" aria-atomic="false">
        {items.map((t) => (
          <div
            key={t.id}
            className={`toast ${t.type}`}
            role={t.type === "error" ? "alert" : "status"}
          >
            {t.type === "error" ? (
              <AlertCircle size={18} />
            ) : (
              <CheckCheck size={18} />
            )}
            <span>{t.text}</span>
            {t.undo && (
              <button
                onClick={() => {
                  t.undo?.();
                  setItems((old) => old.filter((x) => x.id !== t.id));
                }}
              >
                Undo
              </button>
            )}
            <button
              aria-label="Dismiss notification"
              onClick={() =>
                setItems((old) => old.filter((x) => x.id !== t.id))
              }
            >
              <X size={15} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
export function Spinner() {
  return <LoaderCircle size={16} className="spin" />;
}
export function SearchBox({
  value,
  onChange,
  placeholder = "Search…",
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <label className="search-input">
      <Search size={16} />
      <input
        aria-label={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
      />
    </label>
  );
}

```

## src/lib/context.tsx

```tsx
import { createContext, useContext } from "react";
import type { Operation, Row, Spec, Workspace } from "../services/types";
export interface AppContextValue {
  data: Workspace;
  spec: Spec;
  operations: Operation[];
  open: (name: string, context?: Row, prefill?: Row) => void;
  refresh: () => void;
  person: (id?: number) => string;
  project: (id?: number) => string;
  task: (id?: number) => string;
}
export const AppContext = createContext<AppContextValue | null>(null);
export function useApp() {
  const context = useContext(AppContext);
  if (!context) throw new Error("Workspace unavailable");
  return context;
}

```

## src/lib/utils.ts

```typescript
import type { Row } from "../services/types";
export const human = (s: string) =>
  s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const today = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
export const dateLabel = (v?: string) =>
  v
    ? new Intl.DateTimeFormat("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "Asia/Karachi",
      }).format(new Date(v.length === 10 ? v + "T12:00:00Z" : v))
    : "Not set";
export const timeLabel = (v?: string) =>
  v
    ? new Intl.DateTimeFormat("en-GB", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Asia/Karachi",
      }).format(new Date(v))
    : "";
export const errorText = (e: unknown) =>
  e instanceof Error ? e.message : "Something went wrong. Please retry.";
export const initials = (name: string) =>
  name
    .split(" ")
    .map((x) => x[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
export const overdue = (r: Row) =>
  r.status !== "done" &&
  r.status !== "completed" &&
  !!r.due_at &&
  Date.parse(r.due_at) < Date.now();
export const percent = (a: number, b: number) =>
  b ? Math.round((a / b) * 100) : 0;
export function storage<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null") ?? fallback;
  } catch {
    return fallback;
  }
}
export function remember(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Storage may be disabled. */
  }
}
export function csv(rows: Row[], filename: string) {
  const keys = [...new Set(rows.flatMap(Object.keys))].filter(
    (k) => !k.endsWith("_id") && k !== "id",
  );
  const quote = (v: unknown) =>
    '"' +
    String(v ?? "")
      .replace(/^[=+@-]/, "'")
      .replaceAll('"', '""') +
    '"';
  const text = [
    keys.map(quote).join(","),
    ...rows.map((row) =>
      keys
        .map((k) =>
          quote(typeof row[k] === "object" ? JSON.stringify(row[k]) : row[k]),
        )
        .join(","),
    ),
  ].join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob(["\uFEFF" + text], { type: "text/csv;charset=utf-8;" }),
  );
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

```

## src/main.tsx

```tsx
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import App from "./App";
import { ToastProvider } from "./components/ui";
import "./styles.css";
const client = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30000, retry: 1, refetchOnWindowFocus: false },
    mutations: { retry: false },
  },
});
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <ToastProvider>
        <App />
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);

```

## src/pages/Auth.tsx

```tsx
import { useState } from "react";
import { useForm } from "react-hook-form";
import { ArrowRight, Eye, EyeOff, Orbit } from "lucide-react";
import { request } from "../services/api";
import { errorText } from "../lib/utils";
import { Spinner } from "../components/ui";
const bootstrap = (() => {
  const u = new URL(location.href);
  const token =
    new URLSearchParams(u.hash.slice(1)).get("token") ??
    u.searchParams.get("token") ??
    "";
  const mode = u.pathname.includes("accept-invitation")
    ? "invite"
    : /reset-password|password-reset/.test(u.pathname)
      ? "reset"
      : "login";
  if (token) {
    u.hash = "";
    u.searchParams.delete("token");
    history.replaceState({}, "", u.pathname + u.search);
  }
  return { token, mode };
})();
export const hasAuthLink = bootstrap.mode !== "login";
export default function Auth({ done }: { done: () => void }) {
  const [mode, setMode] = useState(bootstrap.mode),
    [busy, setBusy] = useState(false),
    [show, setShow] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const form = useForm({
    defaultValues: {
      email: "",
      password: "",
      confirm: "",
      token: bootstrap.token,
    },
    mode: "onChange",
  });
  const newPassword = mode === "invite" || mode === "reset";
  const values = form.watch();
  const valid =
    mode === "forgot"
      ? /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)
      : newPassword
        ? values.token.length > 0 &&
          values.password.length >= 15 &&
          values.password.length <= 128 &&
          values.password === values.confirm
        : values.email.length > 0 && values.password.length > 0;
  async function submit() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await request(
        mode === "login"
          ? "/auth/login"
          : mode === "forgot"
            ? "/auth/password-reset/request"
            : mode === "reset"
              ? "/auth/password-reset/confirm"
              : "/auth/accept-invitation",
        "POST",
        mode === "login"
          ? { email: values.email.trim(), password: values.password }
          : mode === "forgot"
            ? { email: values.email.trim() }
            : mode === "reset"
              ? { token: values.token, new_password: values.password }
              : { token: values.token, password: values.password },
      );
      if (mode === "login") done();
      else {
        setNotice(result.message ?? "Completed. You can now sign in.");
        if (newPassword) {
          setMode("login");
          form.reset({ ...values, password: "", confirm: "", token: "" });
        }
      }
    } catch (e) {
      setError(errorText(e));
      form.setValue("password", "");
      form.setValue("confirm", "");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-page">
      <section className="auth-story">
        <div className="wordmark">
          <span>
            <Orbit size={25} />
          </span>
          orbit<small>OFFICE PMS</small>
        </div>
        <div>
          <span className="eyebrow">A shared space for good work</span>
          <h1>
            Less searching.
            <br />
            More <em>moving forward.</em>
          </h1>
          <p>Bring your team, projects, and daily progress into focus.</p>
          <div className="auth-art">
            <div className="art-line" />
            <div className="art-card">
              <small>Website experience</small>
              <strong>One step closer.</strong>
              <progress value={72} max={100} />
              <span>
                72% complete <b>↗</b>
              </span>
            </div>
            <div className="art-chip">✓ A little progress, every day</div>
          </div>
        </div>
        <small>Built for your team. Designed for clarity.</small>
      </section>
      <section className="auth-panel">
        <span className="eyebrow">WELCOME TO YOUR WORKSPACE</span>
        <h1>
          {mode === "login"
            ? "Welcome back"
            : mode === "forgot"
              ? "Reset your password"
              : mode === "invite"
                ? "Join your team"
                : "Choose a new password"}
        </h1>
        <p>
          {mode === "login"
            ? "Sign in to pick up where you left off."
            : "Use the email or token associated with your account."}
        </p>
        <form onSubmit={form.handleSubmit(submit)}>
          <fieldset disabled={busy}>
            {(mode === "login" || mode === "forgot") && (
              <label className="field">
                Email address
                <input
                  type="email"
                  autoComplete="username"
                  required
                  {...form.register("email")}
                />
              </label>
            )}
            {newPassword && (
              <label className="field">
                Secure token
                <input
                  autoComplete="off"
                  type="password"
                  required
                  {...form.register("token")}
                />
                <small>Filled automatically from your email link.</small>
              </label>
            )}
            {mode !== "forgot" && (
              <label className="field">
                Password
                <div className="password-input">
                  <input
                    type={show ? "text" : "password"}
                    minLength={newPassword ? 15 : undefined}
                    maxLength={128}
                    autoComplete={
                      newPassword ? "new-password" : "current-password"
                    }
                    required
                    {...form.register("password")}
                  />
                  <button
                    type="button"
                    aria-label={show ? "Hide password" : "Show password"}
                    onClick={() => setShow(!show)}
                  >
                    {show ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
                {newPassword && (
                  <small>15–128 characters. Spaces are preserved.</small>
                )}
              </label>
            )}
            {newPassword && (
              <label className="field">
                Confirm password
                <input
                  type={show ? "text" : "password"}
                  autoComplete="new-password"
                  {...form.register("confirm")}
                />
                {values.confirm && values.confirm !== values.password && (
                  <small className="field-error">Passwords do not match.</small>
                )}
              </label>
            )}
            {error && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
            {notice && (
              <p className="notice" role="status">
                {notice}
              </p>
            )}
            <button className="button primary full" disabled={busy || !valid}>
              {busy ? <Spinner /> : <ArrowRight size={17} />}{" "}
              {mode === "login"
                ? "Sign in"
                : mode === "forgot"
                  ? "Send reset link"
                  : "Save password"}
            </button>
          </fieldset>
        </form>
        <div className="auth-links">
          {mode !== "login" && (
            <button
              className="text-button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
            >
              Back to sign in
            </button>
          )}
          {mode === "login" && (
            <button
              className="text-button"
              onClick={() => {
                setMode("forgot");
                setError("");
              }}
            >
              Forgot password?
            </button>
          )}
        </div>
        <small>Need an account? Ask your manager for an invitation.</small>
      </section>
    </main>
  );
}

```

## src/pages/CalendarPage.tsx

```tsx
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { useApp } from "../lib/context";
import { all } from "../services/api";
import { today, dateLabel } from "../lib/utils";
import { Calendar } from "../components/Calendar";
import { EmptyState, ErrorState, Skeleton, StatusPill } from "../components/ui";
import { WorkflowMenu } from "../components/WorkflowMenu";
export default function CalendarPage() {
  const a = useApp();
  const [date, setDate] = useState(today());
  const manager = a.data.user.role === "admin_manager";
  const holidays = useQuery({
    queryKey: ["holidays"],
    queryFn: ({ signal }) => all("/holidays", signal),
  });
  const leave = useQuery({
    queryKey: ["leaves", a.data.user.id],
    queryFn: ({ signal }) => all("/leaves", signal),
  });
  const due = a.data.tasks.filter((t) => t.due_at.slice(0, 10) === date);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Leave room for what matters</span>
          <h1>Calendar & leave</h1>
          <p>Deadlines, time away, and coverage in one place.</p>
        </div>
        <div className="heading-actions">
          <WorkflowMenu area="Calendar" />
          <button
            className="button primary"
            onClick={() =>
              a.open(
                manager ? "create_email_leave_request" : "create_leave_request",
                {},
                { start_date: date, end_date: date, leave_type: "full_day" },
              )
            }
          >
            <Plus size={17} />
            {manager ? "Record leave" : "Request leave"}
          </button>
        </div>
      </div>
      <div className="calendar-layout">
        <section className="card">
          <Calendar
            selected={date}
            onSelect={setDate}
            dates={[
              ...a.data.tasks.map((t) => t.due_at.slice(0, 10)),
              ...(holidays.data ?? []).map((h) => h.holiday_date),
            ]}
          />
          {manager && (
            <button
              className="button secondary full"
              onClick={() =>
                a.open("create_holiday", {}, { holiday_date: date })
              }
            >
              Add office holiday
            </button>
          )}
        </section>
        <section className="card">
          <div className="section-heading">
            <h2>{dateLabel(date)}</h2>
            <span className="badge">Pakistan time</span>
          </div>
          {holidays.error ? (
            <ErrorState
              error={holidays.error}
              retry={() => holidays.refetch()}
            />
          ) : (
            holidays.data
              ?.filter((h) => h.holiday_date === date)
              .map((h) => (
                <div className="notice" key={h.id}>
                  {h.name} · Office holiday
                </div>
              ))
          )}
          {due.map((t) => (
            <Link
              className="project-task"
              to={`/tasks?task=${t.id}`}
              key={t.id}
            >
              <span>
                <strong>{t.title}</strong>
                <small>
                  {a.project(t.project_id)} · {a.person(t.assignee_id)}
                </small>
              </span>
              <StatusPill value={t.status} />
            </Link>
          ))}
          {!due.length && (
            <EmptyState
              title="No task deadlines"
              description="Select another day to see its schedule."
            />
          )}
        </section>
      </div>
      <section className="card">
        <div className="section-heading">
          <h2>{manager ? "Leave requests" : "My leave requests"}</h2>
          <button
            className="text-button"
            onClick={() => a.open("list_approved_leaves_on_date", {}, {})}
          >
            Who’s away?
          </button>
        </div>
        {leave.isPending ? (
          <Skeleton />
        ) : leave.error ? (
          <ErrorState error={leave.error} retry={() => leave.refetch()} />
        ) : leave.data?.length ? (
          leave.data.map((l) => (
            <article className="leave-row" key={l.id}>
              <div>
                <strong>{a.person(l.user_id)}</strong>
                <small>
                  {dateLabel(l.start_date)} — {dateLabel(l.end_date)} ·{" "}
                  {l.leave_type.replaceAll("_", " ")}
                </small>
                <p>{l.reason}</p>
              </div>
              <StatusPill value={l.status} />
              {manager && l.status === "pending" && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("decide_leave_request", { leave_id: l.id })
                  }
                >
                  Review request
                </button>
              )}
              {l.status === "pending" && (
                <button
                  className="text-button danger"
                  onClick={() =>
                    a.open("cancel_pending_leave_request", { leave_id: l.id })
                  }
                >
                  Cancel
                </button>
              )}
              {manager && l.status === "approved" && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("extend_leave_request", { leave_id: l.id })
                  }
                >
                  Extend
                </button>
              )}
            </article>
          ))
        ) : (
          <EmptyState
            title="No leave requests"
            description="New requests will appear here."
          />
        )}
      </section>
    </>
  );
}

```

## src/pages/Dashboard.tsx

```tsx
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

```

## src/pages/Inbox.tsx

```tsx
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Mail, ArrowUpRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useApp } from "../lib/context";
import { all, request } from "../services/api";
import type { Row } from "../services/types";
import { dateLabel, errorText, timeLabel } from "../lib/utils";
import { EmptyState, ErrorState, Skeleton, useToast } from "../components/ui";
export default function Inbox() {
  const a = useApp(),
    client = useQueryClient(),
    toast = useToast();
  const [unread, setUnread] = useState(false);
  const pending = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  const key = ["notifications", a.data.user.id];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => all("/notifications", signal),
  });
  const restore = (id: number) =>
    client.setQueryData<Row[]>(key, (old) =>
      old?.map((n) => (n.id === id ? { ...n, read_at: null } : n)),
    );
  useEffect(
    () => () => {
      for (const [id, timer] of pending.current) {
        clearTimeout(timer);
        restore(id);
      }
      pending.current.clear();
    },
    [],
  );
  function mark(id: number) {
    if (pending.current.has(id)) return;
    client.setQueryData<Row[]>(key, (old) =>
      old?.map((n) =>
        n.id === id ? { ...n, read_at: new Date().toISOString() } : n,
      ),
    );
    const timer = setTimeout(async () => {
      pending.current.delete(id);
      try {
        await request(`/notifications/${id}/read`, "PATCH");
        client.invalidateQueries({ queryKey: key });
      } catch (e) {
        restore(id);
        toast(errorText(e), "error");
      }
    }, 6000);
    pending.current.set(id, timer);
    toast("Marked as read. Saving in a few seconds.", "success", () => {
      const timer = pending.current.get(id);
      if (timer) {
        clearTimeout(timer);
        pending.current.delete(id);
        restore(id);
      }
    });
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">A quieter way to stay up to date</span>
          <h1>Inbox</h1>
          <p>Only the updates intended for you.</p>
        </div>
        <label className="check-row">
          <input
            type="checkbox"
            checked={unread}
            onChange={(e) => setUnread(e.target.checked)}
          />
          Unread only
        </label>
      </div>
      <section className="card">
        {query.isPending ? (
          <Skeleton />
        ) : query.error ? (
          <ErrorState error={query.error} retry={() => query.refetch()} />
        ) : query.data?.filter((n) => !unread || !n.read_at).length ? (
          query.data
            .filter((n) => !unread || !n.read_at)
            .map((n) => (
              <article
                className={`notification ${n.read_at ? "" : "unread"}`}
                key={n.id}
              >
                <span className="notification-icon">
                  <Mail size={19} />
                </span>
                <div>
                  <p>{n.message}</p>
                  <small>
                    {dateLabel(n.created_at)} · {timeLabel(n.created_at)} PKT
                  </small>
                </div>
                {n.task_id ? (
                  <Link
                    className="icon-button"
                    aria-label="Open related task"
                    to={`/tasks?task=${n.task_id}`}
                  >
                    <ArrowUpRight size={17} />
                  </Link>
                ) : n.project_id ? (
                  <Link
                    className="icon-button"
                    aria-label="Open related project"
                    to={`/projects/${n.project_id}`}
                  >
                    <ArrowUpRight size={17} />
                  </Link>
                ) : null}
                {!n.read_at && (
                  <button
                    className="button secondary small"
                    onClick={() => mark(n.id)}
                  >
                    <Check size={15} />
                    Mark read
                  </button>
                )}
              </article>
            ))
        ) : (
          <EmptyState
            title="You’re all caught up"
            description="We’ll show new notifications here."
          />
        )}
      </section>
    </>
  );
}

```

## src/pages/Projects.tsx

```tsx
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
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
  const { projectId } = useParams();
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
  const progress = (p: Project) => {
    const tasks = a.data.tasks.filter(
      (t) => t.project_id === p.id && !t.parent_task_id,
    );
    return tasks.length
      ? Math.round(
          tasks.reduce((n, t) => n + t.progress_percent, 0) / tasks.length,
        )
      : 0;
  };
  const comments = useQuery({
    queryKey: ["project-comments", project?.id],
    queryFn: ({ signal }) => all(`/projects/${project!.id}/comments`, signal),
    enabled: !!project,
  });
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
            <Link className="text-button" to="/projects">
              Projects /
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
          <div>
            <small>Task progress</small>
            <strong>{progress(project)}%</strong>
            <progress max={100} value={progress(project)} />
          </div>
        </div>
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
            {a.data.tasks
              .filter((t) => t.project_id === project.id)
              .map((t) => (
                <Link
                  className="project-task"
                  key={t.id}
                  to={`/tasks?task=${t.id}`}
                >
                  <span>
                    <strong>{t.title}</strong>
                    <small>
                      {a.person(t.assignee_id)} ·{" "}
                      {t.parent_task_id ? "Subtask" : "Main task"}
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
            <div className="section-heading section-space">
              <h2>Conversation</h2>
              <button
                className="button secondary small"
                onClick={() =>
                  a.open("create_project_comment", { project_id: project.id })
                }
              >
                Add comment
              </button>
            </div>
            {comments.isPending ? (
              <Skeleton count={2} />
            ) : comments.error ? (
              <ErrorState
                error={comments.error}
                retry={() => comments.refetch()}
              />
            ) : comments.data?.length ? (
              comments.data.map((c) => (
                <article className="comment" key={c.id}>
                  <strong>{a.person(c.author_id)}</strong>
                  <small>{dateLabel(c.created_at)}</small>
                  <p>{c.body}</p>
                  {c.author_id === a.data.user.id && (
                    <button
                      className="text-button"
                      onClick={() =>
                        a.open(
                          "edit_comment",
                          { comment_id: c.id },
                          { body: c.body },
                        )
                      }
                    >
                      Edit comment
                    </button>
                  )}
                </article>
              ))
            ) : (
              <p className="muted">
                Start a conversation with the project team.
              </p>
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
              onClick={() =>
                a.open("get_project_progress", { project_id: project.id })
              }
            >
              Progress & scope history
            </button>
            <button
              className="button secondary full"
              onClick={() =>
                a.open("list_project_blockers", { project_id: project.id })
              }
            >
              View project blockers
            </button>
          </aside>
        </div>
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
          <WorkflowMenu area="Projects" />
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
                    <div className="progress-line">
                      <small>Task progress</small>
                      <strong>{progress(p)}%</strong>
                    </div>
                    <progress max={100} value={progress(p)} />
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

```

## src/pages/Reports.tsx

```tsx
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, FileText, Plus, Send, ShieldCheck } from "lucide-react";
import { useApp } from "../lib/context";
import { all, request, ApiError } from "../services/api";
import { dateLabel, errorText, today, human } from "../lib/utils";
import {
  Combobox,
  Drawer,
  EmptyState,
  ErrorState,
  Modal,
  MultiSelect,
  Skeleton,
  StatCard,
  StatusPill,
  useToast,
} from "../components/ui";
import { DataTable } from "../components/DataTable";
import { WorkflowMenu } from "../components/WorkflowMenu";
import type { Row } from "../services/types";
export default function Reports() {
  const a = useApp(),
    toast = useToast();
  const manager = a.data.user.role === "admin_manager",
    senior = a.data.user.seniority === "senior";
  const [tab, setTab] = useState(manager ? "setup" : "mine"),
    [date, setDate] = useState(today()),
    [end, setEnd] = useState(today()),
    [employee, setEmployee] = useState(""),
    [selected, setSelected] = useState<Row | null>(null),
    [batch, setBatch] = useState<string[]>([]),
    [confirm, setConfirm] = useState(false),
    [busy, setBusy] = useState(false),
    [batchError, setBatchError] = useState("");
  const coverage = useQuery({
    queryKey: ["report-coverage", a.data.user.id],
    queryFn: ({ signal }) =>
      request("/report-requirements/coverage/today", "GET", undefined, signal),
    enabled: manager,
    refetchInterval: 60000,
  });
  const requirements = useQuery({
    queryKey: ["requirements", a.data.user.id, date],
    queryFn: ({ signal }) =>
      all(`/report-requirements?start_date=${date}&end_date=${date}`, signal),
    enabled: tab === "mine" || tab === "setup",
  });
  const requirement = requirements.data?.find(
    (r) => r.user_id === a.data.user.id,
  );
  const own = useQuery({
    queryKey: ["own-report", requirement?.id],
    queryFn: async ({ signal }) => {
      try {
        return await request(
          `/daily-reports/requirements/${requirement!.id}`,
          "GET",
          undefined,
          signal,
        );
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    enabled: !!requirement && !manager,
  });
  const submitted = useQuery({
    queryKey: ["submitted", date, end, employee, a.data.user.id],
    queryFn: ({ signal }) =>
      all(
        `/daily-reports/submitted?start_date=${date}&end_date=${end}${employee ? "&employee_id=" + employee : ""}`,
        signal,
      ),
    enabled: tab === "team",
  });
  const statuses = useQuery({
    queryKey: ["report-status", date, a.data.user.id],
    queryFn: ({ signal }) =>
      all(`/daily-reports/status?on_date=${date}`, signal),
    enabled: manager && tab === "status",
  });
  const queue = useQuery({
    queryKey: ["review-queue", a.data.user.id, manager],
    queryFn: ({ signal }) =>
      all(
        manager
          ? "/daily-reports/reviewer-assignments/pending"
          : "/daily-reports/reviews/pending",
        signal,
      ),
    enabled: tab === "review" && (manager || senior),
  });
  const detail = useQuery({
    queryKey: ["report-detail", selected?.revision_id],
    queryFn: ({ signal }) =>
      request(
        `/daily-reports/submitted/${selected!.revision_id}`,
        "GET",
        undefined,
        signal,
      ),
    enabled: !!selected,
  });
  const missing = coverage.data?.missing_employees ?? [];
  const validBatch = batch.filter((id) =>
    missing.some((p: Row) => String(p.employee_id) === id),
  );
  async function prepare() {
    setBusy(true);
    setBatchError("");
    let done = 0;
    try {
      for (const id of validBatch) {
        await request(`/report-requirements/users/${id}/today`, "POST");
        done++;
      }
      setConfirm(false);
      setBatch([]);
      a.refresh();
      toast(`${done} reporting requirements prepared.`);
    } catch (e) {
      setBatch((old) => old.slice(done));
      setBatchError(
        `${done} prepared. ${errorText(e)} Remaining employees were not changed.`,
      );
      a.refresh();
    } finally {
      setBusy(false);
    }
  }
  const tabs = [
    ...(manager
      ? [
          { id: "setup", name: "Today’s setup" },
          { id: "status", name: "Submission status" },
        ]
      : [{ id: "mine", name: "My daily report" }]),
    { id: "team", name: "Team reports" },
    ...(manager || senior
      ? [{ id: "review", name: manager ? "Assign reviewers" : "Review inbox" }]
      : []),
  ];
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">A clear picture of everyone’s day</span>
          <h1>Reports</h1>
          <p>Prepare the day, share your progress, and give useful feedback.</p>
        </div>
        <WorkflowMenu area="Reports" />
      </div>
      <div className="tabs" role="tablist" aria-label="Report views">
        {tabs.map((t) => (
          <button
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? "active" : ""}
            key={t.id}
            onClick={() => setTab(t.id)}
          >
            {t.name}
          </button>
        ))}
      </div>
      {tab === "setup" && (
        <>
          <section className="report-intro card">
            <span className="feature-symbol">
              <ShieldCheck size={26} />
            </span>
            <div>
              <h2>Is everyone ready to report?</h2>
              <p>
                Requirements say who needs to report today. Creating them does
                not submit anyone’s work.
              </p>
            </div>
            <span className="badge">{dateLabel(today())} · Pakistan</span>
          </section>
          {coverage.isPending ? (
            <Skeleton />
          ) : coverage.error ? (
            <ErrorState
              error={coverage.error}
              retry={() => coverage.refetch()}
            />
          ) : (
            <>
              <div className="stats-grid three">
                <StatCard
                  label="Active employees"
                  value={coverage.data?.expected_employee_count ?? 0}
                />
                <StatCard
                  label="Requirements found"
                  value={coverage.data?.existing_requirement_count ?? 0}
                  icon={<CheckCircle2 size={18} />}
                />
                <StatCard
                  label="Missing requirements"
                  value={coverage.data?.missing_employee_count ?? 0}
                />
              </div>
              <section className="card">
                <div className="section-heading">
                  <h2>
                    {missing.length
                      ? "Prepare missing reporting days"
                      : "Everyone is set for today"}
                  </h2>
                  <button
                    className="button secondary"
                    onClick={() => coverage.refetch()}
                  >
                    Refresh check
                  </button>
                </div>
                {missing.length ? (
                  <>
                    <p>
                      Select employees below. Their leave and holiday exemptions
                      are calculated by the backend.
                    </p>
                    <MultiSelect
                      label="Employees needing a requirement"
                      values={validBatch}
                      onChange={setBatch}
                      options={missing.map((p: Row) => ({
                        value: String(p.employee_id),
                        label: p.employee_name,
                      }))}
                    />
                    <div className="form-actions">
                      <button
                        className="button secondary"
                        onClick={() =>
                          setBatch(
                            missing.map((p: Row) => String(p.employee_id)),
                          )
                        }
                      >
                        Select all missing
                      </button>
                      <button
                        className="button primary"
                        disabled={!validBatch.length || coverage.isFetching}
                        onClick={() => setConfirm(true)}
                      >
                        <Plus size={16} />
                        Prepare {validBatch.length || ""} requirements
                      </button>
                    </div>
                  </>
                ) : (
                  <EmptyState
                    title="No missing requirements"
                    description="Today’s setup is complete. Check Submission status to see who has sent their report."
                    action={
                      <button
                        className="button secondary"
                        onClick={() => setTab("status")}
                      >
                        View submission status
                      </button>
                    }
                  />
                )}
              </section>
            </>
          )}
        </>
      )}
      {tab !== "setup" && (
        <div className="report-filters">
          <label className="field">
            {tab === "team" ? "From date" : "Reporting date"}
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              max={today()}
            />
          </label>
          {tab === "team" && (
            <>
              <label className="field">
                To date
                <input
                  type="date"
                  value={end}
                  min={date}
                  max={today()}
                  onChange={(e) => setEnd(e.target.value)}
                />
              </label>
              {a.data.directoryAvailable && (
                <Combobox
                  label="Employee"
                  value={employee}
                  onChange={setEmployee}
                  options={[
                    { value: "", label: "Everyone" },
                    ...a.data.people
                      .filter((p) => p.role === "employee")
                      .map((p) => ({
                        value: String(p.id),
                        label: p.full_name,
                      })),
                  ]}
                />
              )}
            </>
          )}
        </div>
      )}
      {tab === "mine" &&
        (requirements.isPending ? (
          <Skeleton />
        ) : requirements.error ? (
          <ErrorState
            error={requirements.error}
            retry={() => requirements.refetch()}
          />
        ) : !requirement ? (
          <EmptyState
            title="This reporting day isn’t ready yet"
            description="Ask your manager to prepare today’s requirement, or recover a missing historical day. You do not need to know a requirement number."
            action={
              <button
                className="button secondary"
                onClick={() => requirements.refetch()}
              >
                Check again
              </button>
            }
          />
        ) : requirement.requirement_state === "exempt" ? (
          <section className="card">
            <StatusPill value="exempt" />
            <h2>You don’t need to report for this day</h2>
            <p>{requirement.exemption_reason}</p>
          </section>
        ) : own.isPending ? (
          <Skeleton />
        ) : own.error ? (
          <ErrorState error={own.error} retry={() => own.refetch()} />
        ) : !own.data ? (
          <section className="card report-start">
            <FileText size={38} />
            <h2>What did you work on?</h2>
            <p>
              A reporting requirement exists for {dateLabel(date)}. You can
              create your draft now.
            </p>
            <p className="muted">
              Deadline: 4:30 PM Pakistan time. Late submissions remain marked as
              late.
            </p>
            <button
              className="button primary"
              onClick={() =>
                a.open(
                  "create_daily_report_draft",
                  { requirement_id: requirement.id },
                  { entries: [] },
                )
              }
            >
              <Plus size={16} />
              Write my report
            </button>
          </section>
        ) : (
          <section className="card">
            <div className="section-heading">
              <div>
                <h2>Your report · {dateLabel(date)}</h2>
                <StatusPill
                  value={own.data.revision.submitted_at ? "submitted" : "draft"}
                />
              </div>
              {!own.data.revision.submitted_at ? (
                <button
                  className="button primary"
                  disabled={!own.data.revision.entries.length}
                  onClick={() =>
                    a.open("submit_my_daily_report", {
                      revision_id: own.data!.revision.id,
                    })
                  }
                >
                  <Send size={16} />
                  Submit report
                </button>
              ) : (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("create_my_report_correction", {
                      revision_id: own.data!.revision.id,
                    })
                  }
                >
                  Start a correction
                </button>
              )}
            </div>
            {own.data.revision.entries.map((entry: Row, i: number) => (
              <article className="report-entry" key={entry.id}>
                <div className="section-heading">
                  <h3>
                    {entry.task_id
                      ? a.task(entry.task_id)
                      : entry.project_id
                        ? a.project(entry.project_id)
                        : `General update ${i + 1}`}
                  </h3>
                  {!own.data!.revision.submitted_at && (
                    <button
                      className="text-button"
                      onClick={() =>
                        a.open(
                          "update_my_draft_entry",
                          { entry_id: entry.id },
                          entry,
                        )
                      }
                    >
                      Edit
                    </button>
                  )}
                </div>
                <div className="report-entry-columns">
                  <div>
                    <small>Completed</small>
                    <p>{entry.completed_work}</p>
                  </div>
                  <div>
                    <small>Remaining</small>
                    <p>{entry.remaining_work}</p>
                  </div>
                </div>
                {entry.blocker_note && (
                  <p className="notice">Blocker: {entry.blocker_note}</p>
                )}
                {a.data.user.seniority === "junior" && (
                  <small>
                    {entry.reviewer_id
                      ? "A senior reviewer is assigned."
                      : "Needs a senior reviewer before submission."}
                  </small>
                )}
                {!own.data!.revision.submitted_at && (
                  <button
                    className="text-button danger"
                    onClick={() =>
                      a.open("remove_my_draft_entry", { entry_id: entry.id })
                    }
                  >
                    Remove entry
                  </button>
                )}
              </article>
            ))}
            {!own.data.revision.submitted_at && (
              <button
                className="button secondary dashed full"
                onClick={() =>
                  a.open("add_my_draft_entry", {
                    revision_id: own.data!.revision.id,
                  })
                }
              >
                <Plus size={16} />
                Add work update
              </button>
            )}
            <div className="form-actions">
              {own.data.revision.submitted_at && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("get_my_report_reviews", {
                      revision_id: own.data!.revision.id,
                    })
                  }
                >
                  Read feedback
                </button>
              )}
              {senior && !own.data.revision.submitted_at && (
                <button
                  className="button secondary"
                  onClick={() =>
                    a.open("add_my_report_contribution", {
                      revision_id: own.data!.revision.id,
                    })
                  }
                >
                  Include a junior’s approved entry
                </button>
              )}
            </div>
          </section>
        ))}
      {tab === "team" && (
        <section className="card">
          {submitted.isPending ? (
            <Skeleton />
          ) : submitted.error ? (
            <ErrorState
              error={submitted.error}
              retry={() => submitted.refetch()}
            />
          ) : (
            <DataTable
              name={`Team reports-${a.data.user.id}`}
              rows={submitted.data ?? []}
              columns={[
                { accessorKey: "employee_name", header: "Employee" },
                {
                  accessorKey: "work_date",
                  header: "Reporting day",
                  cell: ({ getValue }) => dateLabel(getValue()),
                },
                {
                  accessorKey: "report_type",
                  header: "Report type",
                  cell: ({ getValue }) => human(getValue()),
                },
                {
                  accessorKey: "is_late",
                  header: "Timing",
                  cell: ({ getValue }) => (
                    <StatusPill value={getValue() ? "late" : "on_time"} />
                  ),
                },
                {
                  id: "open",
                  header: "",
                  cell: ({ row }) => (
                    <button
                      className="button secondary small"
                      onClick={() => setSelected(row.original)}
                    >
                      Read report
                    </button>
                  ),
                },
              ]}
            />
          )}
        </section>
      )}
      {tab === "status" && (
        <section className="card">
          {statuses.isPending ? (
            <Skeleton />
          ) : statuses.error ? (
            <ErrorState
              error={statuses.error}
              retry={() => statuses.refetch()}
            />
          ) : (
            <>
              <p className="notice">
                This list reflects existing requirement records. Use Today’s
                setup to check for missing records.
              </p>
              <DataTable
                name="Reporting status"
                rows={statuses.data ?? []}
                columns={[
                  { accessorKey: "employee_name", header: "Employee" },
                  {
                    accessorKey: "status",
                    header: "Status",
                    cell: ({ getValue }) => <StatusPill value={getValue()} />,
                  },
                  {
                    accessorKey: "exemption_reason",
                    header: "Exemption",
                    cell: ({ getValue }) => getValue() ?? "—",
                  },
                  {
                    accessorKey: "has_draft",
                    header: "Draft started",
                    cell: ({ getValue }) => (getValue() ? "Yes" : "No"),
                  },
                  {
                    accessorKey: "is_late",
                    header: "Late submission",
                    cell: ({ getValue }) => (getValue() ? "Yes" : "No"),
                  },
                  {
                    id: "open",
                    header: "",
                    cell: ({ row }) =>
                      row.original.submitted_revision_id ? (
                        <button
                          className="button secondary small"
                          onClick={() =>
                            setSelected({
                              ...row.original,
                              revision_id: row.original.submitted_revision_id,
                            })
                          }
                        >
                          Read report
                        </button>
                      ) : null,
                  },
                ]}
              />
            </>
          )}
        </section>
      )}
      {tab === "review" && (
        <section className="card">
          <div className="section-heading">
            <h2>
              {manager ? "Entries waiting for a senior" : "Your review inbox"}
            </h2>
          </div>
          <p>
            {manager
              ? "General junior entries need an assigned senior before submission. Task-linked entries inherit their task reviewer."
              : "Read the submitted work, then approve it or explain the changes needed."}
          </p>
          {queue.isPending ? (
            <Skeleton />
          ) : queue.error ? (
            <ErrorState error={queue.error} retry={() => queue.refetch()} />
          ) : (
            <DataTable
              name={`Review inbox-${a.data.user.id}`}
              rows={(queue.data ?? []).filter(
                (r) => !date || r.work_date === date,
              )}
              columns={[
                { accessorKey: "employee_name", header: "Employee" },
                {
                  accessorKey: "work_date",
                  header: "Date",
                  cell: ({ getValue }) => dateLabel(getValue()),
                },
                {
                  accessorKey: manager ? "project_name" : "completed_work",
                  header: manager ? "Project" : "Work completed",
                  cell: ({ getValue }) => getValue() ?? "General update",
                },
                {
                  id: "review",
                  header: "",
                  cell: ({ row }) => (
                    <button
                      className="button primary small"
                      onClick={() =>
                        a.open(
                          manager
                            ? "assign_general_entry_reviewer"
                            : "review_report_entry",
                          {
                            entry_id: row.original.entry_id,
                            ...(!manager ? { __preview: row.original } : {}),
                          },
                        )
                      }
                    >
                      {manager ? "Choose reviewer" : "Review entry"}
                    </button>
                  ),
                },
              ]}
            />
          )}
        </section>
      )}
      <Modal
        open={confirm}
        onClose={() => setConfirm(false)}
        title={`Prepare ${validBatch.length} reporting requirements?`}
        description="The backend will check leave and holidays for each selected employee. Existing reports are not submitted or changed."
        busy={busy}
      >
        <ul>
          {validBatch.map((id) => (
            <li key={id}>
              {
                missing.find((p: Row) => String(p.employee_id) === id)
                  ?.employee_name
              }
            </li>
          ))}
        </ul>
        {batchError && (
          <p role="alert" className="field-error">
            {batchError}
          </p>
        )}
        <button
          className="button primary"
          disabled={busy || !validBatch.length}
          onClick={() => void prepare()}
        >
          {busy ? "Preparing…" : "Confirm preparation"}
        </button>
      </Modal>
      {selected && (
        <Drawer
          open
          onClose={() => setSelected(null)}
          title={`${selected.employee_name ?? "Employee"}’s report`}
          description={dateLabel(selected.work_date)}
        >
          {detail.isPending ? (
            <Skeleton />
          ) : detail.error ? (
            <ErrorState error={detail.error} retry={() => detail.refetch()} />
          ) : (
            <>
              <StatusPill value={detail.data?.is_late ? "late" : "on_time"} />
              {(detail.data?.entries ?? []).map((entry: Row) => (
                <article className="report-entry" key={entry.id}>
                  <h3>
                    {entry.task_id
                      ? a.task(entry.task_id)
                      : entry.project_id
                        ? a.project(entry.project_id)
                        : "General daily update"}
                  </h3>
                  <small>Completed work</small>
                  <p>{entry.completed_work}</p>
                  <small>Remaining work</small>
                  <p>{entry.remaining_work}</p>
                  {entry.blocker_note && (
                    <p className="notice">{entry.blocker_note}</p>
                  )}
                  {manager && detail.data?.report_type === "junior_update" && (
                    <button
                      className="text-button"
                      onClick={() =>
                        a.open("reassign_report_entry_reviewer", {
                          entry_id: entry.id,
                        })
                      }
                    >
                      Change assigned reviewer
                    </button>
                  )}
                </article>
              ))}
              {(detail.data?.contributions ?? []).length > 0 && (
                <>
                  <h3>Included junior contributions</h3>
                  {detail.data!.contributions.map((c: Row) => (
                    <article className="report-entry" key={c.contribution_id}>
                      <strong>{c.employee_name}</strong>
                      <p>{c.entry.completed_work}</p>
                    </article>
                  ))}
                </>
              )}
            </>
          )}
        </Drawer>
      )}
    </>
  );
}

```

## src/pages/Settings.tsx

```tsx
import { useQuery } from "@tanstack/react-query";
import { useApp } from "../lib/context";
import { all, previewMode } from "../services/api";
import { dateLabel, remember, storage } from "../lib/utils";
import {
  Avatar,
  EmptyState,
  ErrorState,
  Skeleton,
  StatusPill,
} from "../components/ui";
import { DataTable } from "../components/DataTable";
import { WorkflowMenu } from "../components/WorkflowMenu";
export default function Settings({
  theme,
  toggle,
}: {
  theme: string;
  toggle: () => void;
}) {
  const a = useApp();
  const manager = a.data.user.role === "admin_manager";
  const jobs = useQuery({
    queryKey: ["email-jobs", a.data.user.id],
    queryFn: ({ signal }) => all("/email-jobs", signal),
    enabled: manager,
  });
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Make yourself at home</span>
          <h1>Settings</h1>
          <p>Your preferences and workspace health.</p>
        </div>
        {manager && <WorkflowMenu area="Settings" />}
      </div>
      <section className="card">
        <h2>Appearance</h2>
        <div className="setting-row">
          <div>
            <strong>{theme === "dark" ? "Dark" : "Light"} theme</strong>
            <p>
              Saved on this device. Both themes use the same layouts and
              controls.
            </p>
          </div>
          <button className="button secondary" onClick={toggle}>
            Switch to {theme === "dark" ? "light" : "dark"}
          </button>
        </div>
      </section>
      <section className="card">
        <h2>Your account</h2>
        <div className="person">
          <Avatar name={a.data.user.full_name} />
          <div>
            <strong>{a.data.user.full_name}</strong>
            <p>{a.data.user.email}</p>
          </div>
        </div>
        <p className="notice">
          Profile and email editing are not exposed by the current API. Use your
          existing account recovery process to change a forgotten password.
        </p>
      </section>
      {previewMode && (
        <section className="card">
          <h2>Preview role</h2>
          <p>Sample data only. No preview actions reach your backend.</p>
          <div className="form-actions">
            {["manager", "senior", "junior"].map((role) => (
              <button
                className="button secondary"
                key={role}
                onClick={() => {
                  remember("orbit-preview-role", role);
                  location.assign("/");
                }}
              >
                {role}
              </button>
            ))}
          </div>
        </section>
      )}
      {manager && (
        <section className="card">
          <div className="section-heading">
            <h2>Email delivery monitoring</h2>
            <span className="badge">Manager only</span>
          </div>
          <p>
            SMTP acceptance does not prove delivery to an inbox. Closing an
            investigation never resends an email.
          </p>
          {jobs.isPending ? (
            <Skeleton />
          ) : jobs.error ? (
            <ErrorState error={jobs.error} retry={() => jobs.refetch()} />
          ) : (
            <DataTable
              name="Email jobs"
              rows={jobs.data ?? []}
              columns={[
                {
                  accessorKey: "employee_name",
                  header: "Employee",
                  cell: ({ getValue }) => getValue() ?? "Unavailable recipient",
                },
                {
                  accessorKey: "status",
                  header: "Status",
                  cell: ({ getValue }) => <StatusPill value={getValue()} />,
                },
                { accessorKey: "attempts", header: "Attempts" },
                {
                  accessorKey: "scheduled_at",
                  header: "Scheduled",
                  cell: ({ getValue }) => dateLabel(getValue()),
                },
                { accessorKey: "error_summary", header: "Details" },
                {
                  id: "resolve",
                  header: "",
                  cell: ({ row }) =>
                    row.original.recovery_needed ? (
                      <button
                        className="button secondary small"
                        onClick={() =>
                          a.open(
                            "resolve_email_job_endpoint",
                            { job_id: row.original.job_id },
                            {
                              expected_attempt_number: row.original.attempts,
                              worker_stopped_confirmed: false,
                            },
                          )
                        }
                      >
                        Investigate / close
                      </button>
                    ) : null,
                },
              ]}
            />
          )}
        </section>
      )}
      <section className="card">
        <h2>Help & shortcuts</h2>
        <dl className="help-list">
          <div>
            <dt>Ctrl / ⌘ + K or /</dt>
            <dd>Search projects, tasks, people, and quick actions.</dd>
          </div>
          <div>
            <dt>Escape</dt>
            <dd>
              Close the current drawer. Unsaved changes ask before closing.
            </dd>
          </div>
          <div>
            <dt>Enter</dt>
            <dd>Submit a valid form or choose a highlighted search result.</dd>
          </div>
        </dl>
        <p>
          Times are displayed in Pakistan time. Date-time form inputs use your
          device timezone and send an explicit timestamp.
        </p>
      </section>
    </>
  );
}

```

## src/pages/Tasks.tsx

```tsx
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

```

## src/pages/Team.tsx

```tsx
import { useState } from "react";
import { Mail, Plus, Users, UserCheck } from "lucide-react";
import { useApp } from "../lib/context";
import {
  Avatar,
  Combobox,
  Drawer,
  StatCard,
  StatusPill,
} from "../components/ui";
import { DataTable } from "../components/DataTable";
import { WorkflowMenu } from "../components/WorkflowMenu";
import type { User } from "../services/types";
import { human } from "../lib/utils";
export default function Team() {
  const a = useApp();
  const [person, setPerson] = useState<User | null>(null),
    [specialty, setSpecialty] = useState("");
  const manager = a.data.user.role === "admin_manager";
  const members = a.data.people.filter(
    (p) => !specialty || String(p.specialty_id) === specialty,
  );
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Good work is a team effort</span>
          <h1>People & specialties</h1>
          <p>A familiar face for every responsibility.</p>
        </div>
        <div className="heading-actions">
          <WorkflowMenu area="Team" />
          {manager && (
            <button
              className="button primary"
              onClick={() =>
                a.open("create_account_invitation", {}, { role: "employee" })
              }
            >
              <Plus size={17} />
              Invite teammate
            </button>
          )}
        </div>
      </div>
      {!a.data.directoryAvailable && (
        <p className="notice">
          Your account can view its own profile. A named employee directory for
          other employees is not exposed by the current API. Managers can see
          and manage the full team.
        </p>
      )}
      <div className="stats-grid three">
        <StatCard
          label="Visible people"
          value={a.data.people.length}
          icon={<Users size={18} />}
          detail={
            a.data.directoryAvailable
              ? "Workspace directory"
              : "Your profile only"
          }
        />
        <StatCard
          label="Active accounts"
          value={a.data.people.filter((p) => p.is_active).length}
          icon={<UserCheck size={18} />}
          detail="In the visible directory"
        />
        <StatCard
          label="Specialties"
          value={a.data.specialties.filter((s) => s.is_active).length}
          detail="Active disciplines"
        />
      </div>
      <section className="card">
        <div className="filter-row">
          <Combobox
            label="Specialty"
            value={specialty}
            onChange={setSpecialty}
            options={[
              { value: "", label: "All specialties" },
              ...a.data.specialties.map((s) => ({
                value: String(s.id),
                label: s.name,
              })),
            ]}
            onCreate={manager ? () => a.open("create_specialty") : undefined}
            createLabel="Create specialty"
          />
        </div>
        <DataTable
          name={`Team-${a.data.user.id}`}
          rows={members.map((p) => ({
            ...p,
            specialtyName:
              a.data.specialties.find((s) => s.id === p.specialty_id)?.name ??
              "Management",
          }))}
          columns={[
            {
              accessorKey: "full_name",
              header: "Teammate",
              cell: ({ row }) => (
                <button
                  className="person row-link"
                  onClick={() => setPerson(row.original as User)}
                >
                  <Avatar name={row.original.full_name} />
                  <span>
                    <strong>{row.original.full_name}</strong>
                    <small>{row.original.email}</small>
                  </span>
                </button>
              ),
            },
            {
              accessorKey: "role",
              header: "Role",
              cell: ({ getValue }) => human(getValue()),
            },
            {
              accessorKey: "seniority",
              header: "Level",
              cell: ({ getValue }) => (getValue() ? human(getValue()) : "—"),
            },
            { accessorKey: "specialtyName", header: "Specialty" },
            {
              accessorKey: "is_active",
              header: "Account",
              cell: ({ getValue }) => (
                <StatusPill value={getValue() ? "active" : "inactive"} />
              ),
            },
          ]}
        />
      </section>
      <section className="card">
        <div className="section-heading">
          <h2>Specialties</h2>
          {manager && (
            <button
              className="button secondary"
              onClick={() => a.open("create_specialty")}
            >
              <Plus size={15} />
              New specialty
            </button>
          )}
        </div>
        <div className="specialty-grid">
          {a.data.specialties.map((s) => (
            <div className="specialty-card" key={s.id}>
              <strong>{s.name}</strong>
              <StatusPill value={s.is_active ? "active" : "inactive"} />
              {manager && (
                <div>
                  <button
                    className="text-button"
                    onClick={() =>
                      a.open(
                        "rename_specialty",
                        { specialty_id: s.id },
                        { name: s.name },
                      )
                    }
                  >
                    Rename
                  </button>
                  <button
                    className="text-button"
                    onClick={() =>
                      a.open(
                        "change_specialty_status",
                        { specialty_id: s.id },
                        { is_active: !s.is_active },
                      )
                    }
                  >
                    {s.is_active ? "Deactivate" : "Activate"}
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
      {person && (
        <Drawer
          open
          onClose={() => setPerson(null)}
          title={person.full_name}
          description={person.email}
        >
          <div className="profile-summary">
            <Avatar name={person.full_name} />
            <StatusPill value={person.is_active ? "active" : "inactive"} />
          </div>
          <p>
            {human(person.role)}
            {person.seniority ? ` · ${human(person.seniority)}` : ""}
          </p>
          <h3>Assigned work</h3>
          {a.data.tasks
            .filter((t) => t.assignee_id === person.id)
            .map((t) => (
              <div className="team-row" key={t.id}>
                <span>{t.title}</span>
                <StatusPill value={t.status} />
              </div>
            ))}
          {manager && (
            <div className="action-grid">
              <button
                className="button secondary"
                onClick={() =>
                  a.open("list_account_invitations_endpoint", {
                    user_id: person.id,
                  })
                }
              >
                <Mail size={16} />
                Invitation history
              </button>
              <button
                className="button secondary"
                onClick={() =>
                  a.open("reissue_invitation_endpoint", { user_id: person.id })
                }
              >
                Reissue invitation
              </button>
              {person.role === "employee" && (
                <button
                  className={`button secondary ${person.is_active ? "danger" : ""}`}
                  onClick={() =>
                    a.open(
                      person.is_active
                        ? "deactivate_employee"
                        : "reactivate_employee",
                      { user_id: person.id },
                    )
                  }
                >
                  {person.is_active
                    ? "Deactivate account"
                    : "Reactivate account"}
                </button>
              )}
            </div>
          )}
        </Drawer>
      )}
    </>
  );
}

```

## src/services/api.ts

```typescript
import type { Row, User, Project, Task, Workspace, Spec } from "./types";
export const previewMode = import.meta.env.VITE_PREVIEW_MODE === "true";
export class ApiError extends Error {
  status: number;
  fields: Record<string, string>;
  constructor(
    status: number,
    message: string,
    fields: Record<string, string> = {},
  ) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}
export async function request<T = Row>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  if (previewMode) {
    const { previewRequest } = await import("./preview");
    return previewRequest(path, method, body) as Promise<T>;
  }
  let res: Response;
  try {
    res = await fetch("/api" + path, {
      method,
      credentials: "include",
      cache: "no-store",
      signal,
      headers: {
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(method === "GET" ? {} : { "X-Requested-With": "office-pms" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new ApiError(
      0,
      method === "GET"
        ? "Cannot reach the server. Check your connection."
        : "Connection lost. The change may have saved. Refresh before retrying.",
    );
  }
  const text = await res.text();
  let data: Row | null = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* Report non-JSON responses safely. */
  }
  if (!res.ok) {
    const fields: Record<string, string> = {};
    if (Array.isArray(data?.detail))
      for (const issue of data.detail)
        fields[(issue.loc ?? []).slice(1).join(".")] = issue.msg;
    const message =
      typeof data?.detail === "string"
        ? data.detail
        : Object.values(fields).join("\n") ||
          "The server could not complete this request.";
    if (res.status === 401 && path !== "/auth/login" && path !== "/auth/me")
      window.dispatchEvent(new Event("pms-session-expired"));
    throw new ApiError(
      res.status,
      message +
        (res.headers.get("Retry-After")
          ? ` Try again in ${res.headers.get("Retry-After")} seconds.`
          : ""),
      fields,
    );
  }
  if (text && !data && text !== "null")
    throw new ApiError(502, "Unexpected response. Check the API proxy.");
  return data as T;
}
export async function all<T = Row>(
  path: string,
  signal?: AbortSignal,
): Promise<T[]> {
  const result: T[] = [];
  for (let offset = 0; offset < 100000; offset += 100) {
    const page = await request<T[]>(
      path + (path.includes("?") ? "&" : "?") + `limit=100&offset=${offset}`,
      "GET",
      undefined,
      signal,
    );
    if (!Array.isArray(page)) throw new Error("Expected a list response.");
    result.push(...page);
    if (page.length < 100) return result;
  }
  throw new Error(
    "This list exceeds the supported size. Narrow the date range.",
  );
}
export async function pooled<T, R>(
  items: T[],
  fn: (item: T) => Promise<R>,
): Promise<R[]> {
  const result: R[] = [];
  let next = 0;
  await Promise.all(
    Array.from({ length: Math.min(4, items.length) }, async () => {
      while (next < items.length) {
        const i = next++;
        result[i] = await fn(items[i]);
      }
    }),
  );
  return result;
}
export const getSpec = (signal?: AbortSignal) =>
  request<Spec>("/openapi.json", "GET", undefined, signal);
export async function workspace(
  user: User,
  signal?: AbortSignal,
): Promise<Workspace> {
  const [projects, people, specialties] = await Promise.all([
    all<Project>("/projects?include_archived=true", signal),
    user.role === "admin_manager" || previewMode
      ? all<User>("/users", signal)
      : Promise.resolve([user]),
    all("/specialties", signal),
  ]);
  const visible = projects.filter((p) => p.status !== "archived");
  const [main, membershipGroups] = await Promise.all([
    pooled(visible, (p) => all<Task>(`/projects/${p.id}/tasks`, signal)),
    pooled(visible, (p) => all(`/projects/${p.id}/members`, signal)),
  ]);
  const mains = main.flat();
  const children = (
    await pooled(mains, (t) => all<Task>(`/tasks/${t.id}/subtasks`, signal))
  ).flat();
  return {
    user,
    projects,
    people,
    specialties,
    tasks: [...mains, ...children],
    memberships: membershipGroups.flat(),
    directoryAvailable: user.role === "admin_manager" || previewMode,
  };
}
export const perform = (method: string, path: string, body?: unknown) =>
  request(path, method, body);

```

## src/services/catalog.ts

```typescript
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

```

## src/services/choices.ts

```typescript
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
    const mains = (
      await pooled(w.projects, (p) =>
        all(`/projects/${p.id}/tasks?include_archived=true`, signal),
      )
    ).flat();
    const children = (
      await pooled(mains, (t) =>
        all(`/tasks/${t.id}/subtasks?include_archived=true`, signal),
      )
    ).flat();
    return [...mains, ...children].map((t) =>
      option(t, t.title, w.projects.find((p) => p.id === t.project_id)?.name),
    );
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
      people = people.filter((p) => p.is_active && p.role === "employee");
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
      summaries = summaries.filter((r) => r.report_type === "junior_update");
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

```

## src/services/preview.ts

```typescript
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
  else if (p === "/users") result = samplePeople;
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
  else if (p === "/daily-reports/submitted") result = summaries;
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

```

## src/services/sample-meetings.ts

```typescript
// Explicitly labeled design-preview data. No live meeting service exists.
export const previewMeetings = [
  {
    title: "Design review",
    time: "10:00",
    duration: "30 min",
    people: "Ahmad · Sara",
    color: "purple",
  },
  {
    title: "Project check-in",
    time: "14:30",
    duration: "20 min",
    people: "Team workspace",
    color: "blue",
  },
];

```

## src/services/types.ts

```typescript
export type Row = Record<string, any>;
export interface User extends Row {
  id: number;
  full_name: string;
  email: string;
  role: "admin_manager" | "employee";
  seniority: "senior" | "junior" | null;
  specialty_id: number | null;
  is_active: boolean;
}
export interface Project extends Row {
  id: number;
  name: string;
  status: string;
  start_date: string;
  target_end_date: string;
  description: string | null;
}
export interface Task extends Row {
  id: number;
  title: string;
  project_id: number;
  parent_task_id?: number;
  assignee_id: number;
  reviewer_id?: number;
  status: string;
  priority: string;
  due_at: string;
  progress_percent: number;
}
export interface Workspace {
  user: User;
  projects: Project[];
  tasks: Task[];
  people: User[];
  specialties: Row[];
  memberships: Row[];
  directoryAvailable: boolean;
}
export interface Schema extends Row {
  $ref?: string;
  type?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  items?: Schema;
  anyOf?: Schema[];
  allOf?: Schema[];
  enum?: any[];
}
export interface Spec {
  paths: Record<string, Row>;
  components: { schemas: Record<string, Schema> };
}
export interface Operation {
  key: string;
  method: string;
  path: string;
  name: string;
  label: string;
  area: string;
  role: "all" | "employee" | "senior" | "manager";
  parameters: Row[];
  body?: Schema;
}
export interface Choice {
  value: string;
  label: string;
  detail?: string;
  disabled?: boolean;
}

```

## src/styles.css

```css
:root {
  font-family:
    Inter,
    system-ui,
    -apple-system,
    "Segoe UI",
    sans-serif;
  font-synthesis: none;
  font-weight: 400;
  color-scheme: dark;
  --bg: #111116;
  --sidebar: #141419;
  --panel: #1b1b23;
  --panel-2: #22222d;
  --hover: #282833;
  --text: #f0eff7;
  --muted: #aaaab9;
  --border: #30303c;
  --accent: #b9a1ff;
  --primary: #7450d8;
  --blue: #79a7ff;
  --green: #62d8b1;
  --orange: #ffc284;
  --red: #ff9eaa;
  --track: #39394a;
  --shadow: 0 8px 28px #00000018;
  --radius: 16px;
  --focus: #c4adff;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
:root[data-theme="light"] {
  color-scheme: light;
  --bg: #f5f6fa;
  --sidebar: #fff;
  --panel: #fff;
  --panel-2: #f4f3fa;
  --hover: #efedf8;
  --text: #242333;
  --muted: #626476;
  --border: #e4e4ec;
  --accent: #6440c4;
  --primary: #6942cf;
  --blue: #2866c9;
  --green: #14775e;
  --orange: #97520c;
  --red: #b02e49;
  --track: #e3e5f0;
  --shadow: 0 8px 28px #2b255a05;
  --focus: #7450d8;
}
* {
  box-sizing: border-box;
}
body {
  margin: 0;
}
button,
input,
textarea,
select {
  font: inherit;
}
button,
a,
input,
textarea,
select {
  -webkit-tap-highlight-color: transparent;
}
button {
  cursor: pointer;
}
button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
a {
  color: inherit;
  text-decoration: none;
}
button {
  color: inherit;
}
button:focus-visible,
a:focus-visible,
input:focus-visible,
textarea:focus-visible,
select:focus-visible,
summary:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 3px;
}
button svg {
  flex-shrink: 0;
}
h1,
h2,
h3,
p {
  margin: 0;
}
h1 {
  font-size: 32px;
  font-weight: 650;
  letter-spacing: -1.25px;
  line-height: 1.2;
}
h2 {
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.3px;
}
h3 {
  font-size: 14px;
  font-weight: 600;
}
p {
  color: var(--muted);
  font-size: 13px;
  line-height: 1.75;
}
small {
  font-size: 12px;
  color: var(--muted);
  display: block;
  line-height: 1.5;
}
hr {
  border: 0;
  border-top: 1px solid var(--border);
  margin: 24px 0;
}
fieldset {
  padding: 0;
  margin: 0;
  border: 0;
  min-width: 0;
}
label {
  font-size: 12px;
  color: var(--text);
}
input:not([type="checkbox"]),
select,
textarea {
  width: 100%;
  padding: 11px 12px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 9px;
  color: var(--text);
  font-size: 13px;
}
input[type="checkbox"] {
  accent-color: var(--primary);
  width: 15px;
  height: 15px;
  cursor: pointer;
}
textarea {
  resize: vertical;
  min-height: 96px;
}
kbd {
  font-family: inherit;
  font-size: 12px;
  color: var(--muted);
  border: 1px solid var(--border);
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--panel-2);
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
.skip-link {
  position: fixed;
  left: 10px;
  top: -80px;
  z-index: 500;
  background: var(--primary);
  color: white;
  padding: 12px;
}
.skip-link:focus {
  top: 10px;
}
.accent {
  color: var(--accent);
}
.green {
  color: var(--green);
}
.danger {
  color: var(--red) !important;
}
.muted {
  color: var(--muted);
}
.eyebrow {
  display: block;
  font-size: 12px;
  letter-spacing: 1.6px;
  font-weight: 600;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 12px;
}
.button {
  border: 1px solid transparent;
  border-radius: 9px;
  display: inline-flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
  padding: 10px 16px;
  font-size: 12px;
  font-weight: 550;
  white-space: nowrap;
  background: var(--panel-2);
  color: var(--text);
  transition:
    background 0.15s,
    transform 0.15s;
}
.button:hover {
  background: var(--hover);
}
.button.primary {
  background: var(--primary);
  color: #fff;
  box-shadow: 0 3px 9px #7043d324;
}
.button.primary:hover {
  filter: brightness(1.12);
}
.button.secondary {
  border-color: var(--border);
  background: var(--panel);
}
.button.secondary:hover {
  background: var(--hover);
}
.button.ghost {
  background: transparent;
  padding: 6px 10px;
}
.button.small {
  padding: 7px 10px;
  font-size: 12px;
}
.button.solid.danger {
  background: #a82d48;
  color: #fff !important;
}
.full {
  width: 100%;
  margin-top: 12px;
}
.icon-button {
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
  padding: 7px;
  color: var(--muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.icon-button:hover {
  background: var(--hover);
  color: var(--text);
}
.text-button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--accent);
  background: none;
  border: 0;
  padding: 4px 0;
  font-size: 12px;
  font-weight: 550;
}
.unstyled {
  padding: 0;
  background: none;
  border: 0;
}
.dashed {
  border-style: dashed !important;
}
.wordmark {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 27px;
  font-weight: 700;
  letter-spacing: -1px;
}
.wordmark > span,
.logo-mark {
  width: 36px;
  height: 36px;
  border-radius: 11px;
  display: grid;
  place-items: center;
  background: var(--primary);
  color: white;
  flex-shrink: 0;
}
.wordmark small {
  margin-left: 10px;
  font-size: 12px;
  letter-spacing: 1.5px;
}
/* Layout and navigation */
.app-layout {
  display: grid;
  grid-template-columns: 236px minmax(0, 1fr);
  min-height: 100vh;
}
.app-layout.rail {
  grid-template-columns: 76px minmax(0, 1fr);
}
.sidebar {
  height: 100vh;
  position: sticky;
  top: 0;
  background: var(--sidebar);
  border-right: 1px solid var(--border);
  padding: 25px 16px 16px;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  overflow-x: hidden;
}
.workspace-switcher {
  display: flex;
  align-items: center;
  width: 100%;
  gap: 11px;
  border: 0;
  background: none;
  padding: 0 4px;
  text-align: left;
}
.workspace-switcher > span:nth-child(2) {
  flex: 1;
}
.workspace-switcher strong {
  font-size: 22px;
  letter-spacing: -1px;
}
.workspace-switcher small {
  font-size: 12px;
}
.sidebar-search {
  display: flex;
  align-items: center;
  gap: 9px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 8px;
  color: var(--muted);
  padding: 9px 10px;
  margin: 27px 0 25px;
  font-size: 12px;
  width: 100%;
}
.sidebar-search span {
  display: flex;
  align-items: center;
  flex: 1;
  justify-content: space-between;
}
.nav-heading {
  font-size: 12px;
  letter-spacing: 1.4px;
  color: var(--muted);
  font-weight: 600;
  padding: 0 11px;
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.sidebar nav {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 11px 12px;
  border-radius: 8px;
  font-size: 12px;
  color: var(--muted);
  min-height: 40px;
}
.nav-item:hover {
  background: var(--hover);
  color: var(--text);
}
.nav-item.active {
  background: color-mix(in srgb, var(--primary) 18%, transparent);
  color: var(--accent);
  font-weight: 600;
}
.nav-count {
  margin-left: auto;
  background: var(--panel-2);
  padding: 0 6px;
  border-radius: 5px;
  font-size: 12px;
}
.sidebar-projects {
  margin-top: 28px;
}
.sidebar-projects details {
  font-size: 12px;
  color: var(--muted);
  margin: 5px 0;
}
.sidebar-projects summary {
  cursor: pointer;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 10px;
}
.sidebar-projects summary span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sidebar-projects details[open] summary {
  color: var(--text);
}
.sidebar-projects details a {
  display: block;
  margin-left: 29px;
  padding: 5px 10px;
  border-left: 1px solid var(--border);
}
.project-dot {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
  background: var(--accent);
}
.color-0 {
  color: var(--accent);
  --project-color: var(--accent);
}
.color-1 {
  color: var(--blue);
  --project-color: var(--blue);
}
.color-2 {
  color: var(--green);
  --project-color: var(--green);
}
.color-3 {
  color: var(--orange);
  --project-color: var(--orange);
}
.project-dot[class*="color"] {
  background: var(--project-color);
}
.sidebar-bottom {
  margin-top: auto;
  padding-top: 25px;
}
.sidebar-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--border);
  margin: 10px 0 16px;
  padding-bottom: 13px;
}
.sidebar-profile {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  background: none;
  border: 0;
  padding: 0 5px;
  text-align: left;
}
.sidebar-profile strong {
  font-size: 12px;
  display: block;
  max-width: 145px;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
}
.sidebar-profile small {
  font-size: 12px;
}
.rail .sidebar-label {
  display: none;
}
.rail .sidebar {
  padding-left: 12px;
  padding-right: 12px;
}
.rail .nav-item {
  justify-content: center;
  padding: 11px;
}
.rail .workspace-switcher {
  padding: 0 7px;
}
.rail .sidebar-search {
  justify-content: center;
  padding: 10px;
}
.rail .sidebar-controls {
  flex-direction: column;
  gap: 9px;
}
.rail .sidebar-profile {
  justify-content: center;
}
.rail .collapse-control {
  transform: rotate(180deg);
}
.main-column {
  min-width: 0;
}
.topbar {
  height: 77px;
  border-bottom: 1px solid var(--border);
  padding: 0 32px;
  display: flex;
  align-items: center;
  gap: 24px;
  background: var(--bg);
}
.breadcrumbs {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  color: var(--muted);
}
.breadcrumbs strong {
  font-weight: 500;
  color: var(--text);
}
.global-search {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-left: auto;
  width: 260px;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--muted);
  padding: 9px 12px;
  border-radius: 8px;
  font-size: 12px;
}
.global-search kbd {
  margin-left: auto;
}
.topbar-actions {
  display: flex;
  gap: 12px;
  align-items: center;
}
.bell {
  position: relative;
}
.bell i {
  position: absolute;
  right: 6px;
  top: 5px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
}
.main-content {
  max-width: 1570px;
  margin: auto;
  padding: 32px;
}
.app-footer {
  display: flex;
  justify-content: space-between;
  padding: 22px 32px;
  color: var(--muted);
  font-size: 12px;
}
.mobile-menu {
  display: none;
}
.preview-banner {
  background: #372b11;
  color: #ffdb8d;
  text-align: center;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.5px;
  padding: 7px;
}
.page-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 28px;
}
.page-heading p {
  margin-top: 10px;
  font-size: 12px;
}
.heading-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}
.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;
}
.section-heading p {
  font-size: 12px;
  margin-top: 5px;
}
.section-space {
  margin-top: 32px;
}
.card {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 22px;
  box-shadow: var(--shadow);
  min-width: 0;
  margin-bottom: 24px;
}
.card-footnote {
  font-size: 12px;
  margin-top: 15px;
  color: var(--muted);
}
.badge,
.subtle-label {
  font-size: 12px;
  color: var(--muted);
  background: var(--panel-2);
  padding: 4px 8px;
  border-radius: 6px;
  white-space: nowrap;
}
/* Dashboard */
.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.stats-grid.three {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.stat {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 13px;
  padding: 18px 20px;
  min-width: 0;
}
.stat-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--muted);
  gap: 10px;
}
.stat-icon {
  color: var(--accent);
  display: grid;
  place-items: center;
}
.stat > strong {
  font-size: 29px;
  font-weight: 600;
  letter-spacing: -1px;
  display: block;
  margin: 10px 0 4px;
  line-height: 1.2;
}
.stat > small {
  font-size: 12px;
}
.dashboard-grid {
  display: grid;
  grid-template-columns: 1fr 1.2fr 1fr;
  gap: 20px;
  margin-bottom: 24px;
}
.dashboard-grid > .card {
  margin-bottom: 0;
}
.donut-graphic {
  position: relative;
}
.donut-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}
.donut-center strong {
  font-size: 33px;
  letter-spacing: -1px;
  font-weight: 600;
}
.donut-center strong span {
  font-size: 19px;
  color: var(--muted);
  margin-left: 3px;
}
.donut-center small {
  font-size: 12px;
}
.chart-legend {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}
.chart-legend > div {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
}
.chart-legend i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.chart-legend strong {
  margin-left: auto;
  font-size: 12px;
  color: var(--text);
}
.quick-add {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  padding: 9px;
  border: 1px dashed color-mix(in srgb, var(--accent) 50%, var(--border));
  border-radius: 8px;
  background: color-mix(in srgb, var(--accent) 5%, transparent);
  color: var(--accent);
  font-size: 12px;
  margin-bottom: 12px;
}
.task-checklist {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.task-check {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 8px 4px;
  border-bottom: 1px solid var(--border);
}
.task-check:last-child {
  border-bottom: 0;
}
.task-name {
  border: 0;
  background: transparent;
  text-align: left;
  flex: 1;
  min-width: 0;
  font-size: 12px;
  padding: 0;
  color: var(--text);
}
.task-name small {
  font-size: 12px;
  margin-top: 3px;
}
.calendar-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.calendar-heading strong {
  font-size: 12px;
  font-weight: 550;
}
.calendar-heading > div {
  display: flex;
  gap: 2px;
}
.calendar-heading .icon-button {
  padding: 4px;
}
.calendar-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}
.calendar-grid > span,
.calendar-grid > button {
  display: grid;
  place-items: center;
  min-width: 0;
  height: 30px;
  font-size: 12px;
}
.calendar-grid .weekday {
  color: var(--muted);
  height: 24px;
  font-size: 12px;
}
.calendar-grid button {
  background: transparent;
  border: 1px solid transparent;
  border-radius: 9px;
  position: relative;
}
.calendar-grid button:hover {
  background: var(--hover);
}
.calendar-grid button.today {
  border-color: var(--border);
  color: var(--accent);
}
.calendar-grid button.selected {
  color: #fff;
  background: var(--primary);
}
.calendar-grid button.has-event::after {
  content: "";
  position: absolute;
  bottom: 2px;
  left: calc(50% - 2px);
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: var(--blue);
}
.calendar-grid button.selected::after {
  background: white;
}
.bar-chart {
  width: 100%;
  margin-top: 28px;
}
.chart-values {
  font-size: 12px;
  color: var(--muted);
  margin-top: 4px;
}
.chart-values summary {
  cursor: pointer;
}
.chart-values p {
  font-size: 12px;
}
.meeting {
  position: relative;
  padding: 16px;
  border-radius: 10px;
  margin-bottom: 10px;
  background: color-mix(in srgb, var(--primary) 25%, var(--panel-2));
  border: 1px solid color-mix(in srgb, var(--accent) 25%, var(--border));
}
.meeting.blue {
  background: color-mix(in srgb, var(--blue) 12%, var(--panel-2));
  border-color: color-mix(in srgb, var(--blue) 25%, var(--border));
}
.meeting > span {
  font-size: 16px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.meeting small {
  font-size: 12px;
}
.meeting strong {
  font-size: 12px;
  display: block;
  margin: 9px 0 4px;
}
.meeting p {
  font-size: 12px;
}
.meeting > svg {
  position: absolute;
  right: 16px;
  top: 18px;
  color: var(--accent);
}
.timeline {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 24px;
}
.timeline-row {
  background: transparent;
  border: 0;
  padding: 0;
  text-align: left;
  color: var(--text);
}
.timeline-row > span {
  font-size: 12px;
  display: block;
  margin-bottom: 6px;
}
.timeline-row > small {
  font-size: 8px;
  margin-top: 6px;
}
.timeline-track {
  height: 9px;
  background: var(--panel-2);
  border-radius: 5px;
  overflow: hidden;
  position: relative;
}
.timeline-track::after {
  content: "";
  position: absolute;
  inset: 0;
  background: repeating-linear-gradient(
    to right,
    transparent 0,
    transparent 24%,
    var(--border) 25%
  );
  opacity: 0.45;
}
.timeline-track > div {
  height: 100%;
  border-radius: 5px;
}
.activity-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 32px;
}
.activity {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  border-top: 1px solid var(--border);
  padding: 17px 0;
}
.activity p {
  font-size: 12px;
  color: var(--text);
  margin-bottom: 4px;
}
.activity small {
  font-size: 12px;
}
.activity-dot {
  height: 8px;
  width: 8px;
  border-radius: 50%;
  background: var(--accent);
  margin-top: 5px;
  flex-shrink: 0;
}
.new-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  margin-left: auto;
  margin-top: 5px;
}
/* Forms, pickers, overlays */
.field {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 0 0 18px;
  font-size: 12px;
  font-weight: 500;
}
.field input,
.field textarea {
  font-weight: 400;
}
.field small {
  font-weight: 400;
}
.field-error {
  color: var(--red);
  font-size: 12px;
  white-space: pre-wrap;
  margin: 8px 0;
  display: block;
}
.check-row {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 12px;
  margin: 12px 0;
}
.check-row small {
  font-size: 12px;
  margin-top: 4px;
}
.form-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 20px;
  flex-wrap: wrap;
}
.form-section {
  display: flex;
  flex-direction: column;
}
.combo-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 12px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 9px;
  text-align: left;
  font-size: 12px;
  min-height: 42px;
  color: var(--text);
  width: 100%;
}
.combo-trigger > span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.combo-popover {
  z-index: 160;
  width: var(--radix-popover-trigger-width);
  min-width: 230px;
  max-width: calc(100vw - 32px);
  padding: 6px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  box-shadow: 0 12px 45px #0005;
}
.combo-popover [cmdk-input] {
  margin-bottom: 5px;
  border-radius: 7px;
  padding: 10px;
  font-size: 12px;
  background: var(--panel-2);
}
[cmdk-list] {
  max-height: 300px;
  overflow: auto;
  overscroll-behavior: contain;
}
[cmdk-item] {
  display: flex;
  gap: 10px;
  align-items: center;
  border-radius: 7px;
  padding: 10px;
  cursor: pointer;
  font-size: 12px;
}
[cmdk-item][data-selected="true"] {
  background: var(--hover);
}
[cmdk-item][data-disabled="true"] {
  opacity: 0.4;
  cursor: not-allowed;
}
[cmdk-item] > span {
  flex: 1;
  min-width: 0;
}
[cmdk-item] strong {
  font-weight: 500;
  font-size: 12px;
}
[cmdk-item] small {
  font-size: 12px;
  font-weight: 400;
}
[cmdk-empty] {
  padding: 22px;
  font-size: 12px;
  color: var(--muted);
  text-align: center;
}
[cmdk-group-heading] {
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 1px;
  padding: 15px 10px 7px;
}
.combo-create {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--accent);
  font-size: 12px;
  background: none;
  border: 0;
  border-top: 1px solid var(--border);
  width: 100%;
  padding: 12px 10px;
  margin-top: 5px;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 20px;
}
.chip {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--hover);
  border-radius: 7px;
  padding: 6px 9px;
  font-size: 12px;
}
.chip button {
  background: none;
  border: 0;
  display: grid;
  place-items: center;
  padding: 0;
}
.overlay {
  position: fixed;
  inset: 0;
  background: #06060bb3;
  backdrop-filter: blur(3px);
  z-index: 100;
  animation: fade-in 0.15s;
}
.dialog {
  position: fixed;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 18px;
  width: min(600px, calc(100vw - 32px));
  max-height: 90dvh;
  box-shadow: 0 24px 100px #0006;
  z-index: 101;
  display: flex;
  flex-direction: column;
  animation: fade-in 0.15s;
}
.dialog.drawer {
  left: auto;
  right: 0;
  top: 0;
  transform: none;
  border-radius: 18px 0 0 18px;
  width: min(590px, 100vw);
  height: 100dvh;
  max-height: 100dvh;
  animation: slide-in 0.2s;
}
.dialog-header {
  padding: 24px;
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
}
.dialog-header h2 {
  font-size: 20px;
  margin-bottom: 8px;
  line-height: 1.4;
}
.dialog-header p {
  font-size: 12px;
  max-width: 460px;
}
.dialog-body {
  overflow-y: auto;
  padding: 24px;
  min-height: 0;
}
.drawer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  border-top: 1px solid var(--border);
  padding-top: 20px;
  margin-top: 24px;
}
.context-note {
  border-left: 2px solid var(--accent);
  padding-left: 12px;
  font-size: 12px;
  margin: 10px 0 20px;
}
.entry-form {
  border: 1px solid var(--border);
  padding: 18px;
  border-radius: 12px;
  background: var(--panel-2);
  margin-bottom: 16px;
}
.entries {
  margin: 12px 0;
}
.result-section {
  margin-top: 30px;
  border-top: 1px solid var(--border);
  padding-top: 24px;
}
.record-detail {
  margin-top: 15px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.record-detail dl {
  margin: 0;
}
.record-detail dl > div {
  padding: 8px 0;
  border-bottom: 1px solid var(--border);
}
.record-detail dl > div:last-child {
  border: 0;
}
.record-detail dt {
  font-size: 12px;
  color: var(--muted);
  margin-bottom: 4px;
}
.record-detail dd {
  margin: 0;
  font-size: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.record-detail .record-detail {
  padding: 10px;
}
.record-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.notice {
  padding: 14px 16px;
  background: color-mix(in srgb, var(--accent) 8%, var(--panel));
  border: 1px solid color-mix(in srgb, var(--accent) 22%, var(--border));
  border-radius: 9px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
  margin: 16px 0;
}
.workflow-list {
  display: grid;
  gap: 5px;
  margin-top: 16px;
}
.workflow-list button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: none;
  border: 0;
  padding: 14px;
  border-radius: 8px;
  text-align: left;
  font-size: 12px;
}
.workflow-list button:hover {
  background: var(--hover);
}
.command-input {
  display: flex;
  align-items: center;
  gap: 10px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 12px;
}
.command-input input {
  border: 0 !important;
  background: transparent !important;
  padding: 8px;
}
.command-palette [cmdk-list] {
  max-height: 390px;
}
.command-palette [cmdk-item] > small {
  margin-left: auto;
}
.command-footer {
  display: flex;
  gap: 20px;
  font-size: 12px;
  color: var(--muted);
  border-top: 1px solid var(--border);
  padding-top: 14px;
  margin-top: 14px;
}
/* Tables and badges */
.table-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 20px;
}
.search-input {
  display: flex;
  align-items: center;
  gap: 9px;
  max-width: 320px;
  flex: 1;
  color: var(--muted);
}
.search-input input {
  border: 0;
  background: transparent;
  padding: 9px 0;
  font-size: 12px;
}
.toolbar-actions {
  display: flex;
  gap: 8px;
}
.column-picker {
  position: relative;
}
.column-picker summary {
  list-style: none;
  cursor: pointer;
}
.column-picker > div {
  position: absolute;
  right: 0;
  top: 45px;
  background: var(--panel);
  border: 1px solid var(--border);
  padding: 14px;
  border-radius: 10px;
  z-index: 20;
  box-shadow: var(--shadow);
  min-width: 160px;
}
.column-picker label {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px;
  font-size: 12px;
}
.table-scroll {
  overflow-x: auto;
  max-width: 100%;
}
table {
  border-collapse: collapse;
  width: 100%;
  font-size: 12px;
}
th {
  background: var(--panel-2);
  text-align: left;
  padding: 13px 12px;
  color: var(--muted);
  font-weight: 500;
  white-space: nowrap;
  font-size: 12px;
}
th:first-child {
  border-radius: 8px 0 0 8px;
}
th:last-child {
  border-radius: 0 8px 8px 0;
}
th > button {
  display: flex;
  align-items: center;
  gap: 7px;
  border: 0;
  background: none;
  color: var(--muted);
  font-size: 12px;
  padding: 0;
}
td {
  padding: 17px 12px;
  border-bottom: 1px solid var(--border);
  min-width: 100px;
  max-width: 340px;
  overflow-wrap: anywhere;
}
td:first-child {
  min-width: 32px;
  width: 32px;
}
tr:last-child td {
  border-bottom: 0;
}
tbody tr:hover {
  background: color-mix(in srgb, var(--hover) 40%, transparent);
}
tr[data-selected="true"] {
  background: color-mix(in srgb, var(--accent) 8%, transparent);
}
.row-link {
  border: 0;
  background: none;
  text-align: left;
  color: var(--text);
  padding: 0;
  font-size: 12px;
  min-width: 160px;
}
.row-link strong {
  display: block;
  font-weight: 550;
}
.row-link small {
  font-size: 12px;
  margin-top: 4px;
}
.person {
  display: flex;
  align-items: center;
  gap: 9px;
  white-space: nowrap;
}
.avatar {
  background: hsl(var(--avatar-hue) 35% 27%);
  color: #f4f0ff;
  border: 2px solid var(--panel);
  width: 34px;
  height: 34px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
  letter-spacing: -0.5px;
}
.avatar.small {
  width: 28px;
  height: 28px;
  font-size: 12px;
}
.avatar-stack {
  display: flex;
  align-items: center;
  padding-left: 5px;
}
.avatar-stack > .avatar {
  margin-left: -5px;
}
.pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 500;
  padding: 4px 8px;
  border-radius: 6px;
  background: var(--panel-2);
  color: var(--muted);
  white-space: nowrap;
}
.pill i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: currentColor;
}
.status-active,
.status-in_progress {
  color: var(--blue);
  background: color-mix(in srgb, var(--blue) 12%, transparent);
}
.status-done,
.status-completed,
.status-approved,
.status-on_time,
.status-sent {
  color: var(--green);
  background: color-mix(in srgb, var(--green) 12%, transparent);
}
.status-in_review,
.status-submitted {
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 12%, transparent);
}
.status-overdue,
.status-failed,
.status-late,
.status-changes_requested {
  color: var(--red);
  background: color-mix(in srgb, var(--red) 12%, transparent);
}
.status-pending,
.status-planned,
.status-draft {
  color: var(--orange);
  background: color-mix(in srgb, var(--orange) 12%, transparent);
}
.priority {
  font-size: 12px;
  white-space: nowrap;
}
.priority span {
  font-size: 12px;
  margin-right: 3px;
}
.priority-high,
.priority-urgent {
  color: var(--red);
}
.priority-medium {
  color: var(--orange);
}
.priority-low {
  color: var(--green);
}
.table-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 15px;
  padding-top: 18px;
  font-size: 12px;
  color: var(--muted);
  border-top: 1px solid var(--border);
  margin-top: 8px;
}
.table-footer > div {
  display: flex;
  align-items: center;
  gap: 10px;
}
.table-footer select {
  width: auto;
  padding: 6px;
  font-size: 12px;
}
.bulk-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--hover);
  padding: 10px 14px;
  border-radius: 8px;
  margin-bottom: 15px;
  font-size: 12px;
}
.filter-row {
  display: flex;
  align-items: flex-end;
  gap: 16px;
  margin-bottom: 20px;
}
.filter-row > .field {
  min-width: 180px;
  max-width: 260px;
  flex: 1;
  margin-bottom: 0;
}
.filter-row .check-row {
  margin-bottom: 12px;
}
.progress-line {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  margin: 20px 0 8px;
}
.progress-line strong {
  font-size: 12px;
}
progress {
  appearance: none;
  width: 100%;
  height: 5px;
  border: 0;
  border-radius: 3px;
  overflow: hidden;
  background: var(--track);
  display: block;
}
progress::-webkit-progress-bar {
  background: var(--track);
}
progress::-webkit-progress-value {
  background: var(--accent);
  border-radius: 3px;
}
progress::-moz-progress-bar {
  background: var(--accent);
}
.detail-meta {
  display: flex;
  gap: 14px;
  align-items: center;
  margin-bottom: 24px;
  font-size: 12px;
  color: var(--muted);
}
.assignee-card {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 24px 0;
  padding: 16px;
  background: var(--panel-2);
  border-radius: 10px;
}
.assignee-card strong {
  font-size: 12px;
}
.action-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 24px;
}
.action-grid .button {
  white-space: normal;
  font-size: 12px;
}
/* Projects, people and reporting */
.project-toolbar {
  display: flex;
  gap: 24px;
  align-items: center;
  margin-bottom: 24px;
}
.project-toolbar > .field {
  width: 200px;
  margin-bottom: 0;
}
.project-toolbar > .search-input {
  max-width: none;
}
.segmented {
  display: flex;
  gap: 2px;
  padding: 4px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel);
}
.segmented button {
  background: none;
  border: 0;
  display: flex;
  gap: 5px;
  align-items: center;
  color: var(--muted);
  font-size: 12px;
  padding: 7px 9px;
  border-radius: 5px;
}
.segmented button.selected {
  background: var(--hover);
  color: var(--accent);
}
.project-cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
}
.project-card {
  margin: 0;
  display: flex;
  flex-direction: column;
}
.project-icon {
  width: 40px;
  height: 40px;
  border-radius: 11px;
  display: grid;
  place-items: center;
  background: color-mix(in srgb, var(--project-color) 12%, transparent);
}
.project-title {
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.3px;
  margin: 2px 0 9px;
  display: block;
}
.project-card > p {
  font-size: 12px;
  flex: 1;
  min-height: 40px;
}
.project-card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 22px;
  font-size: 12px;
  color: var(--muted);
  gap: 8px;
}
.project-board {
  display: grid;
  grid-template-columns: repeat(4, minmax(210px, 1fr));
  gap: 18px;
  overflow: auto;
  padding-bottom: 8px;
}
.board-column {
  background: var(--panel-2);
  border-radius: 12px;
  padding: 12px;
  min-width: 0;
}
.board-column > h3 {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin: 2px 0 15px;
  font-size: 12px;
}
.board-column .project-card {
  margin-bottom: 12px;
  padding: 16px;
}
.board-column .project-card .section-heading {
  gap: 5px;
}
.board-column .project-card .project-title {
  font-size: 13px;
}
.project-overview {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 25px;
}
.project-overview small {
  margin-bottom: 9px;
  font-size: 12px;
}
.project-overview strong {
  font-size: 13px;
}
.project-overview progress {
  margin-top: 8px;
}
.detail-columns {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(240px, 1fr);
  gap: 24px;
}
.project-task {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 17px 0;
  border-bottom: 1px solid var(--border);
  font-size: 12px;
}
.project-task > span:first-child {
  flex: 1;
}
.project-task strong {
  font-weight: 500;
  display: block;
}
.project-task small {
  font-size: 12px;
  margin-top: 5px;
}
.team-row {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 14px 0;
  border-bottom: 1px solid var(--border);
  font-size: 12px;
}
.team-row > span {
  flex: 1;
}
.team-row svg {
  color: var(--muted);
}
.comment {
  padding: 18px 0;
  border-bottom: 1px solid var(--border);
}
.comment strong {
  font-size: 12px;
}
.comment small {
  font-size: 12px;
  margin: 4px 0;
}
.comment p {
  font-size: 12px;
  margin: 8px 0;
}
.specialty-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 15px;
}
.specialty-card {
  background: var(--panel-2);
  padding: 17px;
  border: 1px solid var(--border);
  border-radius: 10px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.specialty-card strong {
  font-size: 12px;
}
.specialty-card > div {
  width: 100%;
  display: flex;
  gap: 15px;
}
.profile-summary {
  display: flex;
  align-items: center;
  gap: 15px;
  margin-bottom: 20px;
}
.tabs {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
  overflow: auto;
}
.tabs button {
  padding: 0 0 15px;
  background: none;
  border: 0;
  border-bottom: 2px solid transparent;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}
.tabs button.active {
  border-color: var(--accent);
  color: var(--accent);
}
.report-intro {
  display: flex;
  align-items: center;
  gap: 20px;
}
.report-intro p {
  margin-top: 6px;
  font-size: 12px;
}
.report-intro > .badge {
  margin-left: auto;
}
.feature-symbol {
  display: grid;
  place-items: center;
  width: 55px;
  height: 55px;
  background: color-mix(in srgb, var(--accent) 12%, transparent);
  border-radius: 14px;
  color: var(--accent);
  flex-shrink: 0;
}
.report-filters {
  display: flex;
  gap: 18px;
  margin-bottom: 8px;
}
.report-filters .field {
  width: 220px;
}
.report-start {
  text-align: center;
  padding: 50px;
}
.report-start > svg {
  color: var(--accent);
  margin-bottom: 20px;
}
.report-start h2 {
  font-size: 22px;
  margin-bottom: 12px;
}
.report-start p {
  margin: 10px auto;
  max-width: 500px;
}
.report-start button {
  margin-top: 20px;
}
.report-entry {
  padding: 20px;
  background: var(--panel-2);
  border: 1px solid var(--border);
  border-radius: 10px;
  margin: 18px 0;
}
.report-entry h3 {
  font-size: 13px;
}
.report-entry p {
  font-size: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 8px 0 14px;
}
.report-entry small {
  font-size: 12px;
}
.report-entry-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
}
.calendar-layout {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  gap: 24px;
}
.calendar-layout .calendar-grid button {
  height: 38px;
  font-size: 12px;
}
.leave-row {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 18px 0;
  border-top: 1px solid var(--border);
}
.leave-row > div {
  flex: 1;
}
.leave-row strong {
  font-size: 12px;
}
.leave-row small {
  font-size: 12px;
  margin-top: 4px;
}
.leave-row p {
  font-size: 12px;
  margin-top: 8px;
}
.notification {
  display: flex;
  align-items: center;
  gap: 15px;
  padding: 22px 12px;
  border-bottom: 1px solid var(--border);
}
.notification.unread {
  background: color-mix(in srgb, var(--accent) 4%, transparent);
}
.notification > div {
  flex: 1;
}
.notification p {
  color: var(--text);
  font-size: 12px;
}
.notification small {
  font-size: 12px;
  margin-top: 5px;
}
.notification-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--panel-2);
  color: var(--accent);
  display: grid;
  place-items: center;
}
.setting-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  margin-top: 22px;
}
.setting-row strong {
  font-size: 13px;
}
.setting-row p {
  font-size: 12px;
  margin-top: 6px;
}
.help-list > div {
  display: flex;
  gap: 25px;
  margin: 15px 0;
  font-size: 12px;
}
.help-list dt {
  min-width: 150px;
}
.help-list dd {
  margin: 0;
  color: var(--muted);
}
/* Feedback and authentication */
.empty {
  padding: 35px 18px;
  text-align: center;
}
.empty-icon {
  display: grid;
  place-items: center;
  width: 45px;
  height: 45px;
  background: var(--panel-2);
  border-radius: 13px;
  color: var(--accent);
  margin: 0 auto 14px;
}
.empty h3 {
  font-size: 13px;
  margin-bottom: 8px;
}
.empty p {
  font-size: 12px;
  max-width: 390px;
  margin: 0 auto 16px;
}
.error-state {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  background: color-mix(in srgb, var(--red) 8%, var(--panel));
  border: 1px solid color-mix(in srgb, var(--red) 20%, var(--border));
  border-radius: 12px;
  padding: 20px;
  color: var(--red);
  margin: 15px 0;
}
.error-state strong {
  font-size: 13px;
}
.error-state p {
  margin: 7px 0 12px;
  white-space: pre-wrap;
  font-size: 12px;
}
.toast-stack {
  position: fixed;
  bottom: 24px;
  right: 24px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  z-index: 250;
  max-width: min(450px, calc(100vw - 32px));
}
.toast {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--panel);
  border: 1px solid var(--border);
  box-shadow: 0 6px 40px #0004;
  padding: 16px;
  border-radius: 12px;
  font-size: 12px;
  animation: fade-in 0.2s;
}
.toast > svg {
  color: var(--green);
  flex-shrink: 0;
}
.toast.error > svg {
  color: var(--red);
}
.toast > span {
  flex: 1;
}
.toast > button {
  background: none;
  border: 0;
  color: var(--accent);
  font-size: 12px;
  padding: 3px;
}
.skeletons {
  display: grid;
  gap: 15px;
}
.skeleton {
  height: 72px;
  border-radius: 12px;
  background: linear-gradient(
    90deg,
    var(--panel-2),
    var(--hover),
    var(--panel-2)
  );
  background-size: 200% 100%;
  animation: shimmer 1.6s infinite;
}
.spin {
  animation: spin 1s linear infinite;
}
.boot {
  max-width: 700px;
  margin: 15vh auto;
  padding: 32px;
}
.boot h1 {
  margin-bottom: 20px;
}
.boot p {
  margin-bottom: 24px;
}
.auth-page {
  min-height: 100dvh;
  display: grid;
  grid-template-columns: 1.1fr 1fr;
  background: var(--bg);
}
.auth-story {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 48px 64px;
  background:
    radial-gradient(ellipse at 30% 75%, #6844b92b, transparent 60%),
    var(--sidebar);
  border-right: 1px solid var(--border);
  min-height: 100dvh;
}
.auth-story > div:nth-child(2) {
  margin: 60px 0;
}
.auth-story h1 {
  font-size: clamp(35px, 4vw, 56px);
  letter-spacing: -2.5px;
  line-height: 1.16;
}
.auth-story h1 em {
  font-style: normal;
  color: var(--accent);
}
.auth-story p {
  margin-top: 24px;
  font-size: 14px;
  max-width: 380px;
}
.auth-story > small {
  font-size: 12px;
}
.auth-art {
  height: 210px;
  position: relative;
  margin-top: 35px;
  max-width: 360px;
}
.art-card {
  position: absolute;
  top: 25px;
  left: 20px;
  right: 20px;
  transform: rotate(-5deg);
  padding: 25px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 15px;
  box-shadow: var(--shadow);
}
.art-card strong {
  display: block;
  margin: 12px 0 20px;
  font-size: 20px;
}
.art-card > span {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--muted);
  margin-top: 14px;
}
.art-card b {
  color: var(--green);
}
.art-chip {
  position: absolute;
  bottom: 0;
  right: -15px;
  background: var(--panel-2);
  border: 1px solid var(--border);
  padding: 12px 17px;
  border-radius: 10px;
  font-size: 12px;
  transform: rotate(3deg);
  box-shadow: var(--shadow);
  color: var(--green);
}
.auth-panel {
  width: 100%;
  max-width: 500px;
  margin: auto;
  padding: 48px;
}
.auth-panel h1 {
  font-size: 30px;
}
.auth-panel > p {
  margin: 14px 0 32px;
}
.auth-panel > small {
  margin-top: 30px;
  font-size: 12px;
  text-align: center;
}
.password-input {
  position: relative;
}
.password-input input {
  padding-right: 45px;
}
.password-input button {
  position: absolute;
  right: 9px;
  top: 10px;
  background: none;
  border: 0;
  color: var(--muted);
}
.auth-links {
  display: flex;
  justify-content: center;
  margin-top: 20px;
}
.auth-links .text-button {
  font-size: 12px;
}
@keyframes fade-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@keyframes slide-in {
  from {
    transform: translateX(40px);
    opacity: 0.5;
  }
  to {
    transform: translateX(0);
    opacity: 1;
  }
}
@keyframes shimmer {
  to {
    background-position: -200% 0;
  }
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
@media (min-width: 1600px) {
  .main-content {
    padding-top: 40px;
  }
  .dashboard-grid {
    gap: 24px;
  }
  .card {
    padding: 26px;
  }
}
@media (max-width: 1200px) {
  .app-layout {
    grid-template-columns: 210px minmax(0, 1fr);
  }
  .main-content {
    padding: 24px;
  }
  .topbar {
    padding: 0 24px;
  }
  .dashboard-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .project-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .project-board {
    grid-template-columns: repeat(4, minmax(235px, 1fr));
  }
  .stats-grid {
    gap: 12px;
  }
  .stat {
    padding: 16px;
  }
  .calendar-layout {
    grid-template-columns: 290px minmax(0, 1fr);
  }
  .toolbar-actions .button {
    padding: 8px;
  }
  .project-task {
    flex-wrap: wrap;
  }
  .project-task > .pill {
    margin-left: auto;
  }
}
@media (max-width: 900px) {
  .app-layout {
    grid-template-columns: 76px minmax(0, 1fr);
  }
  .sidebar-label {
    display: none;
  }
  .sidebar {
    padding-left: 12px;
    padding-right: 12px;
  }
  .nav-item {
    justify-content: center;
    padding: 11px;
  }
  .workspace-switcher {
    padding: 0 7px;
  }
  .sidebar-search {
    justify-content: center;
    padding: 10px;
  }
  .sidebar-controls {
    flex-direction: column;
    gap: 9px;
  }
  .sidebar-profile {
    justify-content: center;
  }
  .collapse-control {
    display: none;
  }
  .topbar {
    gap: 16px;
  }
  .global-search {
    width: 220px;
  }
  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .detail-columns {
    grid-template-columns: 1fr;
  }
  .project-overview {
    grid-template-columns: repeat(2, 1fr);
  }
  .calendar-layout {
    grid-template-columns: 1fr;
  }
  .calendar-layout > .card:first-child {
    max-width: 420px;
    width: 100%;
  }
  .page-heading {
    align-items: flex-start;
  }
  .page-heading h1 {
    font-size: 27px;
  }
  .heading-actions {
    flex-wrap: wrap;
    justify-content: flex-end;
  }
  .report-intro {
    flex-wrap: wrap;
  }
  .report-intro > .badge {
    margin-left: 75px;
  }
  .auth-story {
    padding: 40px 32px;
  }
  .auth-panel {
    padding: 35px;
  }
  .help-list > div {
    display: block;
  }
  .help-list dt {
    margin-bottom: 6px;
  }
}
@media (max-width: 650px) {
  .app-layout,
  .app-layout.rail {
    display: block;
  }
  .sidebar {
    display: none;
  }
  .mobile-menu {
    display: inline-flex;
  }
  .topbar {
    height: 65px;
    padding: 0 16px;
    gap: 10px;
  }
  .global-search {
    width: auto;
    margin-left: auto;
    padding: 8px;
  }
  .global-search > span,
  .global-search > kbd {
    display: none;
  }
  .topbar-actions {
    gap: 5px;
  }
  .topbar-actions > .icon-button:first-child {
    display: none;
  }
  .breadcrumbs {
    gap: 7px;
    font-size: 12px;
  }
  .main-content {
    padding: 22px 16px;
  }
  .page-heading {
    flex-direction: column;
    gap: 20px;
    margin-bottom: 24px;
  }
  .heading-actions {
    justify-content: flex-start;
    width: 100%;
  }
  .page-heading h1 {
    font-size: 28px;
  }
  .page-heading p {
    font-size: 12px;
  }
  .eyebrow {
    font-size: 12px;
  }
  .dashboard-grid {
    grid-template-columns: 1fr;
  }
  .stats-grid.three {
    grid-template-columns: 1fr;
  }
  .stat > strong {
    font-size: 25px;
  }
  .stat-label {
    font-size: 12px;
  }
  .stat > small {
    font-size: 8px;
  }
  .card {
    padding: 18px;
  }
  .activity-list {
    grid-template-columns: 1fr;
  }
  .filter-row {
    flex-wrap: wrap;
    gap: 10px;
  }
  .filter-row > .field {
    min-width: 135px;
    max-width: none;
  }
  .filter-row .check-row {
    width: 100%;
    margin: 7px 0;
  }
  .table-toolbar {
    flex-wrap: wrap;
    gap: 8px;
  }
  .table-toolbar > .search-input {
    min-width: 100%;
    max-width: none;
  }
  .table-footer {
    flex-wrap: wrap;
  }
  .table-footer > div {
    gap: 6px;
  }
  .table-footer > div > span {
    font-size: 12px;
  }
  .project-toolbar {
    flex-wrap: wrap;
    gap: 16px;
  }
  .project-toolbar > .search-input {
    min-width: 100%;
  }
  .project-toolbar > .field {
    flex: 1;
    width: 150px;
  }
  .segmented button span {
    display: none;
  }
  .project-cards {
    grid-template-columns: 1fr;
  }
  .tabs {
    gap: 22px;
  }
  .report-filters {
    flex-wrap: wrap;
    gap: 12px;
  }
  .report-filters .field {
    width: calc(50% - 6px);
  }
  .report-intro {
    gap: 12px;
  }
  .report-intro > div {
    flex: 1;
  }
  .report-intro > .badge {
    margin: 0;
  }
  .report-entry-columns {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .report-start {
    padding: 30px 20px;
  }
  .leave-row {
    flex-wrap: wrap;
  }
  .leave-row > div {
    min-width: 70%;
  }
  .dialog {
    width: calc(100vw - 20px);
  }
  .dialog.drawer {
    width: 100%;
    border-radius: 0;
  }
  .dialog-header,
  .dialog-body {
    padding: 20px;
  }
  .action-grid {
    grid-template-columns: 1fr;
  }
  .setting-row {
    align-items: flex-start;
    flex-direction: column;
  }
  .notification {
    padding: 18px 0;
    gap: 10px;
    flex-wrap: wrap;
  }
  .notification > div {
    min-width: 60%;
  }
  .notification .button {
    margin-left: 46px;
  }
  .app-footer {
    padding: 20px 16px;
    font-size: 8px;
  }
  .mobile-sidebar .sidebar-label {
    display: initial;
  }
  .mobile-sidebar .sidebar-projects {
    display: block;
  }
  .mobile-sidebar .sidebar-search span {
    display: flex;
  }
  .mobile-sidebar .nav-item {
    justify-content: flex-start;
  }
  .mobile-sidebar .sidebar-profile {
    justify-content: flex-start;
  }
  .mobile-sidebar .workspace-switcher {
    padding: 0;
  }
  .mobile-sidebar .sidebar-controls {
    flex-direction: row;
  }
  .mobile-sidebar .sidebar-bottom {
    padding-top: 15px;
  }
  .mobile-sidebar .sidebar-search {
    justify-content: flex-start;
  }
  .auth-page {
    display: block;
  }
  .auth-story {
    min-height: 0;
    padding: 25px;
  }
  .auth-story > div:nth-child(2),
  .auth-story > small {
    display: none;
  }
  .auth-panel {
    padding: 35px 25px;
    max-width: 450px;
  }
  .auth-panel h1 {
    font-size: 27px;
  }
  .auth-panel > p {
    font-size: 12px;
  }
}
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation: none !important;
    transition: none !important;
    scroll-behavior: auto !important;
  }
}

```

## tests/api.test.ts

```typescript
import { describe, it, expect, vi, afterEach } from "vitest";
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.resetModules();
});
async function live() {
  vi.resetModules();
  vi.stubEnv("VITE_PREVIEW_MODE", "false");
  return import("../src/services/api");
}
describe("Live transport contract (mock HTTP; no backend writes)", () => {
  it("keeps session cookies and the existing write header", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ id: 4 }), { status: 201 }),
      );
    vi.stubGlobal("fetch", fetch);
    const { request } = await live();
    await request("/projects", "POST", { name: "Website" });
    expect(fetch).toHaveBeenCalledWith(
      "/api/projects",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        headers: expect.objectContaining({ "X-Requested-With": "office-pms" }),
        body: '{"name":"Website"}',
      }),
    );
  });
  it("fetches every list page instead of hiding records after 100", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(Array.from({ length: 100 }, (_, id) => ({ id }))),
        ),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify([{ id: 100 }])));
    vi.stubGlobal("fetch", fetch);
    const { all } = await live();
    expect(await all("/users")).toHaveLength(101);
    expect(fetch.mock.calls[1][0]).toBe("/api/users?limit=100&offset=100");
  });
  it("preserves field validation messages and retry delay", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [{ loc: ["body", "title"], msg: "Title is required" }],
          }),
          { status: 422, headers: { "Retry-After": "60" } },
        ),
      ),
    );
    const { request } = await live();
    await expect(request("/projects", "POST", {})).rejects.toMatchObject({
      status: 422,
      fields: { title: "Title is required" },
      message: "Title is required Try again in 60 seconds.",
    });
  });
  it("does not retry an ambiguous write failure", async () => {
    const fetch = vi.fn().mockRejectedValue(new TypeError("offline"));
    vi.stubGlobal("fetch", fetch);
    const { request } = await live();
    await expect(request("/projects", "POST", {})).rejects.toThrow(
      "may have saved",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("signals expired sessions without inventing an authentication flow", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response('{"detail":"Please log in again"}', { status: 401 }),
        ),
    );
    const handler = vi.fn();
    window.addEventListener("pms-session-expired", handler);
    const { request } = await live();
    await expect(request("/projects")).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledTimes(1);
    window.removeEventListener("pms-session-expired", handler);
  });
});

```

## tests/app.test.tsx

```tsx
import { describe, it, expect, vi } from "vitest";
import {
  render,
  screen,
  within,
  waitFor,
  fireEvent,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";
import { ToastProvider } from "../src/components/ui";
function mount(path = "/") {
  window.history.replaceState({}, "", path);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <App />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return client;
}
describe("Actual app screens with sample API data", () => {
  for (const [path, title] of [
    ["/", "Your work, in focus."],
    ["/tasks", "Tasks"],
    ["/projects", "Projects"],
    ["/team", "People & specialties"],
    ["/calendar", "Calendar & leave"],
    ["/reports", "Reports"],
    ["/inbox", "Inbox"],
    ["/settings", "Settings"],
  ]) {
    it(`renders ${path} without a runtime error`, async () => {
      mount(path);
      await screen.findByRole(
        "heading",
        { name: title, exact: true },
        { timeout: 10000 },
      );
      expect(screen.getByText(/DESIGN PREVIEW/)).toBeInTheDocument();
    });
  }
  it("opens project details by its named record", async () => {
    mount("/projects/1");
    await screen.findByRole("heading", {
      name: "Website experience",
      exact: true,
    });
    expect(
      screen.getByRole("heading", { name: "Project team" }),
    ).toBeInTheDocument();
  });
  it("uses searchable named selections and resets incompatible assignee", async () => {
    mount("/tasks");
    const u = userEvent.setup();
    await u.click(
      await screen.findByRole("button", { name: "Add task", exact: true }),
    );
    const d = await screen.findByRole("dialog");
    expect(
      within(d).getByRole("button", { name: "Preview action" }),
    ).toBeDisabled();
    const picker = await within(d).findByRole("combobox", {
      name: "Project *",
    });
    await waitFor(() => expect(picker).toBeEnabled());
    await u.click(picker);
    await u.type(
      screen.getByRole("combobox", { name: "Search Project *" }),
      "Website",
    );
    await u.click(
      await screen.findByRole("option", { name: /Website experience/ }),
    );
    await waitFor(() =>
      expect(
        within(d).getByRole("combobox", { name: "Project *" }),
      ).toHaveTextContent("Website experience"),
    );
    expect(within(d).queryByLabelText("Project id")).toBeNull();
  });
  it("disables prepare when existence check finds no missing requirements", async () => {
    mount("/reports");
    expect(
      await screen.findByRole("heading", { name: "Everyone is set for today" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Prepare .*requirements/ }),
    ).not.toBeInTheDocument();
  });
  it("switches and remembers theme", async () => {
    mount();
    const u = userEvent.setup();
    const buttons = await screen.findAllByRole("button", {
      name: "Switch to light theme",
    });
    await u.click(buttons[0]);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("orbit-theme")).toBe('"light"');
  });
  it("opens command palette from Ctrl K and navigates by name", async () => {
    mount();
    await screen.findByRole("heading", {
      name: "Your work, in focus.",
      exact: true,
    });
    const u = userEvent.setup();
    await u.keyboard("{Control>}k{/Control}");
    const input = await screen.findByRole("combobox", {
      name: "Global search",
    });
    await u.type(input, "Employee portal");
    await u.click(screen.getByRole("option", { name: /^Employee portal/ }));
    expect(
      await screen.findByRole("heading", {
        name: "Employee portal",
        exact: true,
      }),
    ).toBeInTheDocument();
  });
  it("warns before discarding an edited project", async () => {
    mount("/projects");
    const u = userEvent.setup();
    await u.click(
      await screen.findByRole("button", { name: "New project", exact: true }),
    );
    const dialog = await screen.findByRole("dialog");
    await u.type(
      within(dialog).getByRole("textbox", { name: "Name *" }),
      "Test project",
    );
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await u.keyboard("{Escape}");
    expect(confirm).toHaveBeenCalled();
    expect(dialog).toBeInTheDocument();
    confirm.mockReturnValue(true);
    await u.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });
  it("shows junior report workflow without manager actions", async () => {
    localStorage.setItem("orbit-preview-role", '"junior"');
    mount("/reports");
    expect(
      await screen.findByRole("heading", { name: /Your report/ }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: "Today’s setup" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Submit report" }),
    ).toBeDisabled();
  });
  it("keeps unsafe preview writes from reaching the backend", async () => {
    const fetch = vi.spyOn(globalThis, "fetch");
    mount("/projects");
    const u = userEvent.setup();
    await u.click(
      await screen.findByRole("button", { name: "New project", exact: true }),
    );
    const d = await screen.findByRole("dialog");
    await u.type(
      within(d).getByRole("textbox", { name: "Name *" }),
      "Preview project",
    );
    const dates = d.querySelectorAll("input[type=date]");
    fireEvent.change(dates[1], { target: { value: "2027-12-31" } });
    await u.click(within(d).getByRole("button", { name: "Preview action" }));
    expect(
      await screen.findByText(/Preview only: this action is not saved/),
    ).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });
});

```

## tests/browser/workspace.spec.ts

```typescript
import { test, expect } from "@playwright/test";
test("screens render without overflow and theme persists", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  for (const [path, title] of [
    ["/", "Your work, in focus."],
    ["/tasks", "Tasks"],
    ["/projects", "Projects"],
    ["/team", "People & specialties"],
    ["/reports", "Reports"],
    ["/calendar", "Calendar & leave"],
    ["/inbox", "Inbox"],
    ["/settings", "Settings"],
  ]) {
    await page.goto(path);
    await expect(
      page.getByRole("heading", { name: title, exact: true }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page
    .getByRole("button", { name: "Switch to light", exact: true })
    .click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  expect(errors).toEqual([]);
});
test("task creation uses names and keyboard search", async ({ page }) => {
  await page.goto("/tasks");
  await page.getByRole("button", { name: "Add task", exact: true }).click();
  const d = page.getByRole("dialog");
  await expect(
    d.getByRole("button", { name: "Preview action" }),
  ).toBeDisabled();
  await d.getByRole("combobox", { name: "Project *" }).click();
  await page
    .getByRole("combobox", { name: "Search Project *" })
    .fill("Website");
  await page.getByRole("option", { name: /Website experience/ }).click();
  await expect(d.getByRole("combobox", { name: "Project *" })).toContainText(
    "Website experience",
  );
  await page.screenshot({
    path: `test-results/task-picker-${test.info().project.name}.png`,
    fullPage: true,
  });
});
test("reports check existence before offering generation", async ({ page }) => {
  await page.goto("/reports");
  await expect(
    page.getByRole("heading", { name: "Everyone is set for today" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /Prepare .*requirements/ }),
  ).toHaveCount(0);
});

```

## tests/contracts.test.ts

```typescript
import { describe, it, expect } from "vitest";
import spec from "../src/services/preview-contract.json";
import routes from "../src/services/routes.json";
import { catalog, serialize, canUse } from "../src/services/catalog";
import { choicesFor } from "../src/services/choices";
import type { Spec, User, Workspace } from "../src/services/types";
const api = spec as Spec;
describe("Backend contracts and form serialization", () => {
  it("maps every feature action to an actual uploaded OpenAPI method/path", () => {
    expect(catalog(api)).toHaveLength(89);
    expect(new Set(routes.map((r) => r.key)).size).toBe(routes.length);
  });
  it("never sends display properties as API fields", () => {
    const schema = api.components.schemas.MainTaskCreate;
    const body = serialize(
      schema,
      {
        title: "A valid task",
        description: null,
        priority: "medium",
        due_at: "2026-12-02T10:30",
        assignee_id: "2",
        assigneeName: "Ahmad",
        projectName: "Website",
      },
      api,
      true,
      "Task",
    );
    expect(body.assignee_id).toBe(2);
    expect(body).not.toHaveProperty("assigneeName");
    expect(body.due_at).toMatch(/Z$/);
  });
  it("requires all replacement fields while permitting blocker null", () => {
    expect(() =>
      serialize(
        api.components.schemas.ReportEntryContentUpdate,
        { completed_work: "Done", remaining_work: "Next" },
        api,
        true,
        "Update",
      ),
    ).toThrow();
    expect(
      serialize(
        api.components.schemas.ReportEntryContentUpdate,
        { completed_work: "Done", remaining_work: "Next", blocker_note: null },
        api,
        true,
        "Update",
      ).blocker_note,
    ).toBeNull();
  });
  it("rejects a simultaneous task and project target", () => {
    expect(() =>
      serialize(
        api.components.schemas.ReportEntryInput,
        {
          task_id: 1,
          project_id: 2,
          completed_work: "Done",
          remaining_work: "Next",
        },
        api,
        true,
        "Entry",
      ),
    ).toThrow(/Choose a task or a project/);
  });
  it("rejects invalid dates, empty text and enum values", () => {
    expect(() =>
      serialize(
        { type: "string", format: "date" },
        "2026-02-31",
        api,
        true,
        "Date",
      ),
    ).toThrow();
    expect(() =>
      serialize({ type: "string", minLength: 2 }, "   ", api, true, "Title"),
    ).toThrow();
    expect(() =>
      serialize(
        { type: "string", enum: ["low", "high"] },
        "invented",
        api,
        true,
        "Priority",
      ),
    ).toThrow();
  });
  it("keeps manager mutations unavailable to employee menus", () => {
    const employee = { role: "employee", seniority: "junior" } as User;
    expect(
      catalog(api)
        .filter((o) => canUse(o, employee))
        .some((o) => o.name === "create_project"),
    ).toBe(false);
  });
  it("does not fall back to manual IDs when a role lacks directory access", async () => {
    const op = catalog(api).find((o) => o.name === "create_subtask")!;
    const w = {
      user: { id: 2, role: "employee" },
      people: [],
      projects: [],
      tasks: [],
      memberships: [],
      specialties: [],
      directoryAvailable: false,
    } as unknown as Workspace;
    expect(await choicesFor("assignee_id", {}, w, op)).toEqual([]);
  });
});

```

## tests/setup.ts

```typescript
import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  window.history.replaceState({}, "", "/");
});
class Observer {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", Observer);
HTMLElement.prototype.scrollIntoView = vi.fn();
HTMLElement.prototype.hasPointerCapture = () => false;
HTMLElement.prototype.setPointerCapture = () => {};
HTMLElement.prototype.releasePointerCapture = () => {};
window.matchMedia = vi.fn().mockImplementation((query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent() {
    return false;
  },
}));

```

## vite.config.ts

```typescript
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  server: {
    host: "localhost",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          charts: ["recharts"],
          forms: ["react-hook-form", "zod"],
          tables: ["@tanstack/react-table"],
        },
      },
    },
  },
});

```

## vitest.config.ts

```typescript
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    pool: "threads",
    maxWorkers: 1,
    fileParallelism: false,
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
    testTimeout: 15000,
    env: { VITE_PREVIEW_MODE: "true" },
  },
});

```

## package.json

```
{
  "name": "office-pms-frontend",
  "version": "1.0.0",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "vite --host localhost",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "test": "vitest run",
    "test:browser": "playwright test",
    "format": "prettier --write src tests *.ts *.json *.html"
  },
  "dependencies": {
    "@fontsource/inter": "^5.2.5",
    "@radix-ui/react-dialog": "^1.1.15",
    "@radix-ui/react-popover": "^1.1.15",
    "@tanstack/react-query": "^5.90.0",
    "@tanstack/react-table": "^8.21.3",
    "cmdk": "^1.1.1",
    "lucide-react": "^0.468.0",
    "react": "^19.2.0",
    "react-dom": "^19.2.0",
    "react-hook-form": "^7.62.0",
    "react-router-dom": "^7.9.0",
    "recharts": "^3.3.0",
    "zod": "^4.1.0"
  },
  "devDependencies": {
    "@playwright/test": "^1.56.0",
    "@testing-library/jest-dom": "^8.0.0",
    "@testing-library/react": "^16.3.3",
    "@testing-library/user-event": "^14.6.13",
    "@types/node": "^22.19.0",
    "@types/react": "^19.2.0",
    "@types/react-dom": "^19.2.0",
    "@vitejs/plugin-react": "^5.1.0",
    "jsdom": "^31.0.1",
    "prettier": "^3.10.1",
    "typescript": "^5.9.3",
    "vite": "^7.2.0",
    "vitest": "^5.1.1"
  }
}

```

## tsconfig.json

```
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["ES2023", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "moduleResolution": "bundler",
    "jsx": "react-jsx",
    "strict": true,
    "noEmit": true,
    "skipLibCheck": true,
    "esModuleInterop": true,
    "allowSyntheticDefaultImports": true,
    "types": ["vite/client"]
  },
  "include": ["src"]
}

```

## .env.example

```
# false = connect to the existing FastAPI backend through /api.
# true = isolated, clearly labeled sample-data preview; no real API writes.
VITE_PREVIEW_MODE=false

```
