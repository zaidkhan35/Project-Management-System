import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import "./App.css";

type Row = Record<string, unknown>;

type Schema = {
  $ref?: string;
  type?: string;
  title?: string;
  description?: string;
  format?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  items?: Schema;
  anyOf?: Schema[];
  allOf?: Schema[];
  enum?: unknown[];
  const?: unknown;
  default?: unknown;
  nullable?: boolean;
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  exclusiveMaximum?: number;
  minLength?: number;
  maxLength?: number;
  minItems?: number;
  maxItems?: number;
};

type Parameter = {
  name: string;
  in: string;
  required?: boolean;
  schema?: Schema;
};

type Operation = {
  summary?: string;
  operationId?: string;
  parameters?: Parameter[];
  requestBody?: {
    required?: boolean;
    content?: Record<string, { schema?: Schema }>;
  };
};

type Specification = {
  paths: Record<string, Record<string, Operation | Parameter[]>>;
  components?: {
    schemas?: Record<string, Schema>;
  };
};

type Action = Operation & {
  key: string;
  path: string;
  method: string;
  group: string;
  manager: boolean;
};

type User = {
  id: number;
  full_name: string;
  email: string;
  role: string;
  seniority?: string | null;
};

type Mode = "login" | "forgot" | "reset" | "invite";

const isRow = (value: unknown): value is Row =>
  typeof value === "object" &&
  value !== null &&
  !Array.isArray(value);

const words = (value: string) =>
  value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());

const message = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong.";

// ============================================================
// API CLIENT
// Session cookies remain managed by the browser.
// No passwords or session tokens are stored in localStorage.
// ============================================================

class ApiError extends Error {
  status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

async function api(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<unknown> {
  let response: Response;

  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      credentials: "include",
      cache: "no-store",
      headers: {
        Accept: "application/json",
        ...(body === undefined
          ? {}
          : { "Content-Type": "application/json" }),
        ...(method === "GET"
          ? {}
          : { "X-Requested-With": "office-pms" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (signal?.aborted) throw error;

    throw new ApiError(
      0,
      method === "GET"
        ? "Cannot reach the server. Check your backend and connection."
        : "Connection lost. The action may have completed. Check the relevant list before trying again.",
    );
  }

  const text = await response.text();
  let data: unknown = null;

  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    // Non-JSON responses are handled below.
  }

  if (!response.ok) {
    let detail = isRow(data) ? data.detail : undefined;

    if (Array.isArray(detail)) {
      detail = detail
        .map((item) => {
          if (!isRow(item)) return "Invalid value";

          const location = Array.isArray(item.loc)
            ? item.loc.slice(1).join(" → ")
            : "Input";

          return `${location}: ${String(item.msg ?? "Invalid value")}`;
        })
        .join("\n");
    }

    const retry = response.headers.get("Retry-After");

    throw new ApiError(
      response.status,
      (typeof detail === "string"
        ? detail
        : response.status >= 500
          ? "The server could not complete this request."
          : `Request failed (${response.status}).`) +
        (retry ? ` Try again after ${retry} seconds.` : ""),
    );
  }

  if (text && data === null && text !== "null") {
    throw new ApiError(
      0,
      "Unexpected server response. Check the backend and proxy configuration.",
    );
  }

  return data;
}

// ============================================================
// BACKEND SCHEMA HELPERS
// ============================================================

function resolve(input: Schema, spec: Specification): Schema {
  let schema = input;

  if (schema.$ref) {
    schema = {
      ...spec.components?.schemas?.[schema.$ref.split("/").pop()!],
      ...schema,
      $ref: undefined,
    };
  }

  if (schema.allOf) {
    schema = schema.allOf.reduce(
      (previous, next) => ({
        ...previous,
        ...resolve(next, spec),
      }),
      { ...schema, allOf: undefined },
    );
  }

  if (schema.anyOf) {
    const options = schema.anyOf.map((option) =>
      resolve(option, spec),
    );

    schema = {
      ...schema,
      ...options.find((option) => option.type !== "null"),
      anyOf: undefined,
      nullable: options.some((option) => option.type === "null"),
    };
  }

  return schema;
}

function initial(
  input: Schema,
  spec: Specification,
  required = true,
): unknown {
  const schema = resolve(input, spec);

  if (schema.default !== undefined) return schema.default;
  if (schema.const !== undefined) return schema.const;
  if (!required) return undefined;

  if (schema.type === "object" || schema.properties) {
    return Object.fromEntries(
      Object.entries(schema.properties ?? {}).map(([key, value]) => [
        key,
        initial(value, spec, schema.required?.includes(key)),
      ]),
    );
  }

  if (schema.type === "array") return [];
  if (schema.nullable) return null;

  return "";
}

function clean(
  input: Schema,
  value: unknown,
  spec: Specification,
  required: boolean,
  label: string,
): unknown {
  const schema = resolve(input, spec);

  if (value === null && schema.nullable) return null;

  if (value === undefined || value === "") {
    if (!required) return undefined;
    throw new Error(`${label} is required.`);
  }

  if (schema.type === "object" || schema.properties) {
    const source = isRow(value) ? value : {};

    return Object.fromEntries(
      Object.entries(schema.properties ?? {})
        .map(([key, child]) => [
          key,
          clean(
            child,
            source[key],
            spec,
            Boolean(schema.required?.includes(key)),
            words(key),
          ),
        ])
        .filter(([, child]) => child !== undefined),
    );
  }

  if (schema.type === "array") {
    if (!Array.isArray(value)) {
      throw new Error(`${label} must be a list.`);
    }

    if (
      value.length < (schema.minItems ?? 0) ||
      value.length > (schema.maxItems ?? Infinity)
    ) {
      throw new Error(`${label} has an invalid number of entries.`);
    }

    return value.map((child) =>
      clean(schema.items ?? {}, child, spec, true, label),
    );
  }

  if (schema.type === "integer" || schema.type === "number") {
    const number = Number(value);

    if (
      !Number.isFinite(number) ||
      (schema.type === "integer" && !Number.isSafeInteger(number))
    ) {
      throw new Error(`${label} must be a valid number.`);
    }

    if (
      number < (schema.minimum ?? -Infinity) ||
      number > (schema.maximum ?? Infinity) ||
      number <= (schema.exclusiveMinimum ?? -Infinity) ||
      number >= (schema.exclusiveMaximum ?? Infinity)
    ) {
      throw new Error(`${label} is outside the allowed range.`);
    }

    return number;
  }

  if (schema.type === "boolean") {
    if (value !== true && value !== false) {
      throw new Error(`Choose Yes or No for ${label}.`);
    }

    return value;
  }

  if (schema.format === "date-time") {
    const date = new Date(String(value));

    if (!Number.isFinite(date.getTime())) {
      throw new Error(`${label} must be a valid date and time.`);
    }

    return date.toISOString();
  }

  const result = String(value);

  if (
    schema.minLength !== undefined &&
    result.length < schema.minLength
  ) {
    throw new Error(
      `${label} needs at least ${schema.minLength} characters.`,
    );
  }

  if (
    schema.maxLength !== undefined &&
    result.length > schema.maxLength
  ) {
    throw new Error(
      `${label} allows at most ${schema.maxLength} characters.`,
    );
  }

  return result;
}

// ============================================================
// FORM FIELDS
// Supports nested report entries, enums, dates and nullable fields.
// ============================================================

function Field({
  name,
  schema: input,
  spec,
  value,
  change,
  required = false,
}: {
  name: string;
  schema: Schema;
  spec: Specification;
  value: unknown;
  change: (value: unknown) => void;
  required?: boolean;
}) {
  const id = useId();
  const schema = resolve(input, spec);
  const label = words(name);
  const optional = !required || schema.nullable;

  if (schema.properties || schema.type === "object") {
    const row = isRow(value) ? value : {};

    return (
      <fieldset className="nested">
        <legend>{label}</legend>

        {Object.entries(schema.properties ?? {}).map(([key, child]) => (
          <Field
            key={key}
            name={key}
            schema={child}
            spec={spec}
            required={schema.required?.includes(key)}
            value={row[key]}
            change={(next) => change({ ...row, [key]: next })}
          />
        ))}
      </fieldset>
    );
  }

  if (schema.type === "array") {
    const items = Array.isArray(value) ? value : [];

    return (
      <fieldset className="nested">
        <legend>{label}</legend>

        {items.map((item, index) => (
          <div className="array-entry" key={index}>
            <Field
              name={`Entry ${index + 1}`}
              schema={schema.items ?? {}}
              spec={spec}
              required
              value={item}
              change={(next) =>
                change(
                  items.map((old, position) =>
                    position === index ? next : old,
                  ),
                )
              }
            />

            <button
              type="button"
              className="danger subtle"
              onClick={() =>
                change(items.filter((_, position) => position !== index))
              }
            >
              Remove entry
            </button>
          </div>
        ))}

        <button
          type="button"
          className="secondary"
          disabled={items.length >= (schema.maxItems ?? Infinity)}
          onClick={() =>
            change([
              ...items,
              initial(schema.items ?? {}, spec),
            ])
          }
        >
          + Add entry
        </button>

        <small>
          {items.length} entries
          {schema.maxItems ? ` · Maximum ${schema.maxItems}` : ""}
        </small>
      </fieldset>
    );
  }

  const empty = () =>
    schema.nullable && required ? null : undefined;

  const isNumber =
    schema.type === "integer" || schema.type === "number";

  const long =
    /description|reason|note|feedback|body|completed_work|remaining_work/.test(
      name,
    );

  return (
    <div className="field">
      <label htmlFor={id}>
        {label}
        {required && !schema.nullable ? " *" : ""}
      </label>

      {schema.type === "boolean" ? (
        <select
          id={id}
          value={
            value === true ? "true" : value === false ? "false" : ""
          }
          required={required && !schema.nullable}
          onChange={(event) =>
            change(
              event.target.value === ""
                ? empty()
                : event.target.value === "true",
            )
          }
        >
          <option value="">
            {optional ? "Not specified" : "Choose…"}
          </option>
          <option value="true">Yes</option>
          <option value="false">No</option>
        </select>
      ) : schema.enum ? (
        <select
          id={id}
          value={value == null ? "" : String(value)}
          required={required && !schema.nullable}
          onChange={(event) =>
            change(
              event.target.value === ""
                ? empty()
                : schema.enum!.find(
                    (option) => String(option) === event.target.value,
                  ),
            )
          }
        >
          <option value="">
            {optional ? "Not specified" : "Choose…"}
          </option>

          {schema.enum.map((option) => (
            <option key={String(option)} value={String(option)}>
              {words(String(option))}
            </option>
          ))}
        </select>
      ) : long ? (
        <textarea
          id={id}
          rows={3}
          value={value == null ? "" : String(value)}
          minLength={schema.minLength}
          maxLength={schema.maxLength}
          required={required && !schema.nullable}
          onChange={(event) =>
            change(
              event.target.value === "" && optional
                ? empty()
                : event.target.value,
            )
          }
        />
      ) : (
        <input
          id={id}
          value={value == null ? "" : String(value)}
          required={required && !schema.nullable}
          type={
            isNumber
              ? "number"
              : schema.format === "date"
                ? "date"
                : schema.format === "date-time"
                  ? "datetime-local"
                  : schema.format === "email"
                    ? "email"
                    : "text"
          }
          step={
            isNumber
              ? schema.type === "integer"
                ? 1
                : "any"
              : schema.format === "date-time"
                ? 1
                : undefined
          }
          min={
            schema.minimum ??
            (schema.exclusiveMinimum !== undefined
              ? schema.exclusiveMinimum +
                (schema.type === "integer" ? 1 : 0.001)
              : undefined)
          }
          max={schema.maximum}
          minLength={schema.minLength}
          maxLength={schema.maxLength}
          onChange={(event) =>
            change(
              event.target.value === "" && optional
                ? empty()
                : event.target.value,
            )
          }
        />
      )}

      {schema.format === "date-time" && (
        <small>
          Time in your computer’s timezone; sent with a timezone to
          the server.
        </small>
      )}

      {schema.nullable && required && (
        <small>Leave blank to clear this value.</small>
      )}

      {name === "worker_stopped_confirmed" && (
        <small>
          Choose Yes only after verifying that the original email
          worker has stopped.
        </small>
      )}

      {schema.minLength && long && (
        <small>
          {schema.minLength}–{schema.maxLength ?? "unlimited"} characters
        </small>
      )}
    </div>
  );
}

// ============================================================
// FEATURE VISIBILITY
// Backend authorization remains authoritative.
// ============================================================

const managerOnly = new Set(
  `
POST /projects
PUT /projects/{project_id}
PATCH /projects/{project_id}/status
POST /projects/{project_id}/members
DELETE /projects/{project_id}/members/{user_id}
POST /projects/{project_id}/tasks
PUT /tasks/{task_id}/details
POST /tasks/{task_id}/archive
POST /tasks/{task_id}/reassign
PATCH /tasks/{task_id}/reviewer
PATCH /blockers/{blocker_id}/responsible
POST /projects/{project_id}/blockers
POST /specialties
PUT /specialties/{specialty_id}
PATCH /specialties/{specialty_id}/status
GET /users
POST /users/invitations
POST /users/{user_id}/deactivate
POST /users/{user_id}/reactivate
GET /users/{user_id}/invitations
POST /users/{user_id}/invitations/reissue
POST /holidays
PATCH /holidays/{holiday_id}
POST /leaves/email
PATCH /leaves/{leave_id}/decision
PATCH /leaves/{leave_id}/extend
GET /email-jobs
POST /email-jobs/{job_id}/resolution
GET /report-requirements/coverage/today
POST /report-requirements/users/{user_id}/today
POST /report-requirements/users/{user_id}/recover
PUT /daily-reports/entries/{entry_id}/reviewer
POST /daily-reports/entries/{entry_id}/reviewer/reassign
GET /daily-reports/reviewer-assignments/pending
GET /daily-reports/status
POST /tasks/{task_id}/coverage
POST /task-coverages/{coverage_id}/cancel
POST /task-coverages/{coverage_id}/activate
POST /task-coverages/{coverage_id}/return
PATCH /task-coverages/{coverage_id}/replacement
`
    .trim()
    .split("\n"),
);

const seniorOnly = new Set(
  `
POST /tasks/{parent_task_id}/subtasks
POST /task-submissions/{submission_id}/review
GET /daily-reports/reviews/pending
POST /daily-reports/entries/{entry_id}/review
POST /daily-reports/revisions/{revision_id}/contributions
GET /daily-reports/revisions/{revision_id}/contributions
DELETE /daily-reports/contributions/{contribution_id}
`
    .trim()
    .split("\n"),
);

const employeeOnly = new Set(
  `
POST /leaves
POST /tasks/{task_id}/progress
POST /tasks/{task_id}/submit
POST /daily-reports/requirements/{requirement_id}/draft
GET /daily-reports/requirements/{requirement_id}
PUT /daily-reports/entries/{entry_id}/content
POST /daily-reports/revisions/{revision_id}/entries
DELETE /daily-reports/entries/{entry_id}
POST /daily-reports/revisions/{revision_id}/correction
POST /daily-reports/revisions/{revision_id}/submit
GET /daily-reports/revisions/{revision_id}/reviews
`
    .trim()
    .split("\n"),
);

function allowed(action: Action, user: User | null) {
  if (!user) return false;

  if (action.manager) {
    return user.role === "admin_manager";
  }

  if (seniorOnly.has(action.key)) {
    return (
      user.role === "employee" &&
      user.seniority === "senior"
    );
  }

  if (employeeOnly.has(action.key)) {
    return user.role === "employee";
  }

  return true;
}

function groupFor(path: string) {
  if (path.includes("invitations")) return "Invitations";
  if (path.startsWith("/users")) return "People";
  if (path.includes("specialties")) return "Specialties";

  if (path.startsWith("/report-requirements")) {
    return "Report requirements";
  }

  if (
    path.includes("reviewer-assignments") ||
    (path.startsWith("/daily-reports") && /review/.test(path))
  ) {
    return "Report reviews";
  }

  if (path.startsWith("/daily-reports")) return "Daily reports";

  if (
    path.includes("coverage") ||
    path.includes("task-coverages")
  ) {
    return "Task coverage";
  }

  if (path.includes("comments")) return "Comments";
  if (path.includes("blockers")) return "Blockers";
  if (path.startsWith("/leaves")) return "Leave";
  if (path.startsWith("/holidays")) return "Holidays";
  if (path.startsWith("/notifications")) return "Notifications";
  if (path.startsWith("/email-jobs")) return "Email monitoring";

  if (
    path.includes("tasks") ||
    path.includes("task-submissions")
  ) {
    return "Tasks";
  }

  return "Projects";
}

function actionsFor(spec: Specification): Action[] {
  return Object.entries(spec.paths).flatMap(([path, item]) =>
    Object.entries(item)
      .filter(([method]) =>
        ["get", "post", "put", "patch", "delete"].includes(method),
      )
      .filter(
        () =>
          path !== "/" &&
          path !== "/health" &&
          !path.startsWith("/auth/"),
      )
      .map(([method, raw]) => {
        const operation = raw as Operation;
        const key = `${method.toUpperCase()} ${path}`;

        return {
          ...operation,
          key,
          method: method.toUpperCase(),
          path,
          group: groupFor(path),
          manager: managerOnly.has(key),
          parameters: [
            ...(Array.isArray(item.parameters)
              ? item.parameters
              : []),
            ...(operation.parameters ?? []),
          ],
        };
      }),
  );
}

function title(action: Action) {
  return (
    action.summary ??
    words(action.operationId ?? action.key)
  ).replace(/ Endpoint$/, "");
}

function recordKind(path: string) {
  if (/\/members/.test(path)) return "membership";
  if (/\/invitations/.test(path)) return "invitation";

  if (
    /\/submissions/.test(path) ||
    path.startsWith("/task-submissions")
  ) {
    return "submission";
  }

  if (/\/contributions/.test(path)) return "contribution";

  if (
    /\/entries/.test(path) ||
    /reviews\/pending/.test(path)
  ) {
    return "entry";
  }

  if (/\/submitted/.test(path)) return "revision";
  if (path.startsWith("/report-requirements")) return "requirement";
  if (path.startsWith("/daily-reports")) return "report";
  if (/coverage/.test(path)) return "coverage";
  if (/comments/.test(path)) return "comment";
  if (/blockers/.test(path)) return "blocker";
  if (/tasks|task-submissions/.test(path)) return "task";
  if (/projects/.test(path)) return "project";
  if (/specialties/.test(path)) return "specialty";
  if (/users/.test(path)) return "user";
  if (/leaves/.test(path)) return "leave";
  if (/holidays/.test(path)) return "holiday";
  if (/notifications/.test(path)) return "notification";

  return "job";
}

// ============================================================
// RESULT TABLES AND NESTED RECORDS
// ============================================================

function Display({
  value,
  kind,
  select,
}: {
  value: unknown;
  kind: string;
  select: (row: Row, kind: string) => void;
}) {
  if (value == null) {
    return <span className="muted">—</span>;
  }

  if (typeof value === "boolean") {
    return <span className="badge">{value ? "Yes" : "No"}</span>;
  }

  if (Array.isArray(value)) {
    if (!value.length) {
      return <p className="empty">No records found.</p>;
    }

    if (!value.every(isRow)) {
      return (
        <ul>
          {value.map((child, index) => (
            <li key={index}>
              <Display value={child} kind={kind} select={select} />
            </li>
          ))}
        </ul>
      );
    }

    const keys = [
      ...new Set(value.flatMap((row) => Object.keys(row))),
    ];

    return (
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Select</th>
              {keys.map((key) => (
                <th key={key}>{words(key)}</th>
              ))}
            </tr>
          </thead>

          <tbody>
            {value.map((row, index) => (
              <tr key={index}>
                <td>
                  <button
                    type="button"
                    className="secondary small"
                    onClick={() => select(row, kind)}
                  >
                    Use IDs
                  </button>
                </td>

                {keys.map((key) => (
                  <td key={key}>
                    <Display
                      value={row[key]}
                      kind={
                        key === "entries"
                          ? "entry"
                          : key === "revision"
                            ? "revision"
                            : key === "contributions"
                              ? "contribution"
                              : kind
                      }
                      select={select}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (isRow(value)) {
    return (
      <div className="record">
        {("id" in value ||
          Object.keys(value).some((key) => key.endsWith("_id"))) && (
          <button
            type="button"
            className="secondary small"
            onClick={() => select(value, kind)}
          >
            Use these IDs
          </button>
        )}

        <dl>
          {Object.entries(value).map(([key, child]) => (
            <div key={key}>
              <dt>{words(key)}</dt>
              <dd>
                <Display
                  value={child}
                  kind={
                    key === "revision"
                      ? "revision"
                      : key === "entries"
                        ? "entry"
                        : key === "contributions"
                          ? "contribution"
                          : kind
                  }
                  select={select}
                />
              </dd>
            </div>
          ))}
        </dl>
      </div>
    );
  }

  if (
    typeof value === "string" &&
    /^\d{4}-\d\d-\d\dT/.test(value)
  ) {
    const date = new Date(value);

    if (!Number.isNaN(date.getTime())) {
      return (
        <time title={value}>
          {date.toLocaleString("en-GB", {
            timeZone: "Asia/Karachi",
          })}{" "}
          PKT
        </time>
      );
    }
  }

  return <span className="text-value">{String(value)}</span>;
}

// ============================================================
// FEATURE ACTION SCREEN
// ============================================================

function ActionPanel({
  action,
  spec,
  context,
  useRecord,
  expired,
  lock,
}: {
  action: Action;
  spec: Specification;
  context: Row;
  useRecord: (row: Row, kind: string) => void;
  expired: () => void;
  lock: (busy: boolean) => void;
}) {
  const parameters = (action.parameters ?? []).filter(
    (parameter) =>
      parameter.in === "path" || parameter.in === "query",
  );

  const bodySchema =
    action.requestBody?.content?.["application/json"]?.schema;

  const [params, setParams] = useState<Row>(() =>
    Object.fromEntries(
      parameters.map((parameter) => [
        parameter.name,
        parameter.in === "path" &&
        context[parameter.name] !== undefined
          ? context[parameter.name]
          : initial(
              parameter.schema ?? {},
              spec,
              parameter.required,
            ),
      ]),
    ),
  );

  const [body, setBody] = useState<unknown>(() =>
    bodySchema ? initial(bodySchema, spec) : undefined,
  );

  const [result, setResult] = useState<unknown>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const running = useRef(false);
  const read = action.method === "GET";

  async function run(overrides?: Row) {
    if (running.current) return;

    setError("");
    setNotice("");

    try {
      const values = { ...params, ...overrides };
      let path = action.path;
      const query = new URLSearchParams();

      for (const parameter of parameters) {
        const value = clean(
          parameter.schema ?? {},
          values[parameter.name],
          spec,
          Boolean(parameter.required),
          words(parameter.name),
        );

        if (parameter.in === "path") {
          path = path.replace(
            `{${parameter.name}}`,
            encodeURIComponent(String(value)),
          );
        } else if (value !== undefined && value !== null) {
          query.set(parameter.name, String(value));
        }
      }

      const payload = bodySchema
        ? clean(bodySchema, body, spec, true, "Details")
        : undefined;

      if (
        !read &&
        !window.confirm(
          `${title(action)}?\n\nThis saves changes to your office database. Check the selected IDs and values before continuing.`,
        )
      ) {
        return;
      }

      running.current = true;
      setBusy(true);
      lock(true);
      setResult(undefined);

      const data = await api(
        path + (query.size ? `?${query}` : ""),
        action.method,
        payload,
      );

      setParams(values);
      setResult(data);

      setNotice(
        read
          ? "Loaded successfully."
          : "Saved successfully. Reload the relevant list to see the latest records.",
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        expired();
      } else {
        setError(message(error));
      }
    } finally {
      running.current = false;
      setBusy(false);
      lock(false);
    }
  }

  const offset = Number(params.offset ?? 0);
  const limit = Number(params.limit ?? 20);

  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">
            {read ? "Browse records" : "Update workspace"}
          </span>
          <h2>{title(action)}</h2>
        </div>

        {action.manager && (
          <span className="badge">Manager</span>
        )}
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void run();
        }}
      >
        <fieldset disabled={busy} className="form-fields">
          {parameters.length > 0 && (
            <div className="form-grid">
              {parameters.map((parameter) => (
                <Field
                  key={`${parameter.in}-${parameter.name}`}
                  name={parameter.name}
                  schema={parameter.schema ?? {}}
                  required={parameter.required}
                  spec={spec}
                  value={params[parameter.name]}
                  change={(value) =>
                    setParams((previous) => ({
                      ...previous,
                      [parameter.name]: value,
                    }))
                  }
                />
              ))}
            </div>
          )}

          {bodySchema && (
            <Field
              name="Details"
              schema={bodySchema}
              spec={spec}
              value={body}
              change={setBody}
              required
            />
          )}

          <div className="form-actions">
            <button disabled={busy}>
              {busy
                ? "Working…"
                : read
                  ? "Load records"
                  : "Save changes"}
            </button>

            <span className="muted">
              {read
                ? "Filters apply when you load records."
                : "The backend checks permissions and workflow rules."}
            </span>
          </div>
        </fieldset>
      </form>

      {error && (
        <div className="alert error" role="alert">
          {error}
        </div>
      )}

      {notice && (
        <div className="alert success" role="status">
          {notice}
        </div>
      )}

      {result !== undefined && (
        <div className="results">
          <h3>Results</h3>

          <Display
            value={result}
            kind={recordKind(action.path)}
            select={useRecord}
          />

          {read &&
            parameters.some(
              (parameter) => parameter.name === "offset",
            ) && (
              <div className="pagination">
                <button
                  type="button"
                  className="secondary"
                  disabled={busy || offset <= 0}
                  onClick={() =>
                    void run({
                      offset: Math.max(0, offset - limit),
                    })
                  }
                >
                  Previous
                </button>

                <span>
                  Offset {offset} · Page size {limit}
                </span>

                <button
                  type="button"
                  className="secondary"
                  disabled={
                    busy ||
                    !Array.isArray(result) ||
                    result.length < limit
                  }
                  onClick={() =>
                    void run({ offset: offset + limit })
                  }
                >
                  Next
                </button>
              </div>
            )}
        </div>
      )}
    </section>
  );
}

// ============================================================
// AUTHENTICATION
// ============================================================

function Auth({
  mode: initialMode,
  initialToken,
  signedIn,
}: {
  mode: Mode;
  initialToken: string;
  signedIn: (user: User) => void;
}) {
  const [mode, setMode] = useState<Mode>(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [token, setToken] = useState(initialToken);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const running = useRef(false);
  const newPassword = mode === "reset" || mode === "invite";

  function switchMode(next: Mode) {
    setMode(next);
    setError("");
    setSuccess("");
    setPassword("");
    setConfirm("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();

    if (running.current) return;

    setError("");
    setSuccess("");

    if (newPassword && password !== confirm) {
      setError("Passwords do not match.");
      return;
    }

    running.current = true;
    setBusy(true);

    try {
      if (mode === "login") {
        await api("/auth/login", "POST", {
          email: email.trim(),
          password,
        });

        const user = await api("/auth/me");
        signedIn(user as User);
      } else {
        const path =
          mode === "forgot"
            ? "/auth/password-reset/request"
            : mode === "reset"
              ? "/auth/password-reset/confirm"
              : "/auth/accept-invitation";

        const payload =
          mode === "forgot"
            ? { email: email.trim() }
            : mode === "reset"
              ? {
                  token: token.trim(),
                  new_password: password,
                }
              : {
                  token: token.trim(),
                  password,
                };

        const data = await api(path, "POST", payload);

        setSuccess(
          isRow(data) && typeof data.message === "string"
            ? data.message
            : "Completed successfully. You can now sign in.",
        );

        if (newPassword) {
          setPassword("");
          setConfirm("");
          setToken("");
          setMode("login");
        }
      }
    } catch (error) {
      setError(message(error));
      setPassword("");
      setConfirm("");
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  return (
    <main className="auth-layout">
      <section className="auth-brand">
        <div className="brand">
          O <span>Office PMS</span>
        </div>

        <span className="eyebrow">
          One place for your team
        </span>

        <h1>
          Clear priorities.
          <br />
          Connected teamwork.
        </h1>

        <p>
          Projects, tasks, daily reports and team coordination.
        </p>

        <small>Office Project Management System</small>
      </section>

      <section className="auth-form">
        <span className="eyebrow">
          Welcome to your workspace
        </span>

        <h1>
          {
            {
              login: "Sign in",
              forgot: "Forgot password",
              reset: "Set a new password",
              invite: "Accept your invitation",
            }[mode]
          }
        </h1>

        {error && (
          <div className="alert error" role="alert">
            {error}
          </div>
        )}

        {success && (
          <div className="alert success" role="status">
            {success}
          </div>
        )}

        <form onSubmit={submit}>
          <fieldset disabled={busy} className="form-fields">
            {(mode === "login" || mode === "forgot") && (
              <label>
                Email address
                <input
                  type="email"
                  required
                  maxLength={254}
                  autoComplete="username"
                  value={email}
                  onChange={(event) =>
                    setEmail(event.target.value)
                  }
                />
              </label>
            )}

            {newPassword && (
              <label>
                Invitation or reset token
                <input
                  required
                  value={token}
                  autoComplete="off"
                  onChange={(event) =>
                    setToken(event.target.value)
                  }
                />
                <small>
                  The link in your email fills this automatically.
                </small>
              </label>
            )}

            {mode !== "forgot" && (
              <>
                <label>
                  {newPassword ? "New password" : "Password"}
                  <input
                    type={show ? "text" : "password"}
                    required
                    minLength={newPassword ? 15 : undefined}
                    maxLength={128}
                    autoComplete={
                      newPassword
                        ? "new-password"
                        : "current-password"
                    }
                    value={password}
                    onChange={(event) =>
                      setPassword(event.target.value)
                    }
                  />
                </label>

                <label className="check">
                  <input
                    type="checkbox"
                    checked={show}
                    onChange={(event) =>
                      setShow(event.target.checked)
                    }
                  />
                  Show password
                </label>
              </>
            )}

            {newPassword && (
              <label>
                Confirm password
                <input
                  type={show ? "text" : "password"}
                  required
                  minLength={15}
                  maxLength={128}
                  autoComplete="new-password"
                  value={confirm}
                  onChange={(event) =>
                    setConfirm(event.target.value)
                  }
                />
              </label>
            )}

            <button disabled={busy}>
              {busy
                ? "Please wait…"
                : mode === "login"
                  ? "Sign in"
                  : mode === "forgot"
                    ? "Send reset link"
                    : "Save password"}
            </button>
          </fieldset>
        </form>

        <div className="auth-links">
          {(["login", "forgot", "invite", "reset"] as Mode[])
            .filter((item) => item !== mode)
            .map((item) => (
              <button
                type="button"
                disabled={busy}
                className="subtle"
                key={item}
                onClick={() => switchMode(item)}
              >
                {
                  {
                    login: "Back to sign in",
                    forgot: "Forgot password?",
                    invite: "Accept invitation",
                    reset: "Use reset token",
                  }[item]
                }
              </button>
            ))}
        </div>
      </section>
    </main>
  );
}

// ============================================================
// APPLICATION
// ============================================================

const groups = [
  "Projects",
  "Tasks",
  "Daily reports",
  "Report reviews",
  "Report requirements",
  "People",
  "Specialties",
  "Invitations",
  "Leave",
  "Holidays",
  "Task coverage",
  "Comments",
  "Blockers",
  "Notifications",
  "Email monitoring",
];

const startup = (() => {
  const url = new URL(window.location.href);

  const token =
    new URLSearchParams(url.hash.slice(1)).get("token") ??
    url.searchParams.get("token") ??
    "";

  const mode: Mode = url.pathname.includes("accept-invitation")
    ? "invite"
    : url.pathname.includes("reset-password") ||
        url.pathname.includes("password-reset")
      ? "reset"
      : "login";

  if (token) {
    url.hash = "";
    url.searchParams.delete("token");

    window.history.replaceState(
      {},
      "",
      url.pathname + url.search,
    );
  }

  return { token, mode };
})();

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [spec, setSpec] = useState<Specification | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [section, setSection] = useState("Overview");
  const [selected, setSelected] = useState("");
  const [search, setSearch] = useState("");
  const [context, setContext] = useState<Row>({});
  const [contextVersion, setContextVersion] = useState(0);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [linkMode, setLinkMode] = useState<Mode>(startup.mode);
  const [linkToken, setLinkToken] = useState(startup.token);

  useEffect(() => {
    const controller = new AbortController();

    setLoading(true);
    setError("");

    async function load() {
      try {
        const [definition, account] = await Promise.all([
          api(
            "/openapi.json",
            "GET",
            undefined,
            controller.signal,
          ),
          api(
            "/auth/me",
            "GET",
            undefined,
            controller.signal,
          ).catch((error) => {
            if (
              error instanceof ApiError &&
              error.status === 401
            ) {
              return null;
            }

            throw error;
          }),
        ]);

        if (!controller.signal.aborted) {
          if (
            !isRow(definition) ||
            !isRow(definition.paths)
          ) {
            throw new Error(
              "The backend API definition is unavailable.",
            );
          }

          setSpec(
            definition as unknown as Specification,
          );

          setUser(account as User | null);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setError(message(error));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void load();

    return () => controller.abort();
  }, [attempt]);

  const all = useMemo(
    () => (spec ? actionsFor(spec) : []),
    [spec],
  );

  const available = all.filter((action) =>
    allowed(action, user),
  );

  const actions = available.filter(
    (action) =>
      action.group === section &&
      title(action)
        .toLowerCase()
        .includes(search.toLowerCase()),
  );

  const action =
    actions.find((item) => item.key === selected) ??
    actions[0];

  function navigate(group: string, key = "") {
    setSection(group);
    setSelected(key);
    setSearch("");
    setNotice("");
  }

  function clearSession() {
    setUser(null);
    setContext({});
    setSection("Overview");
    setSelected("");
    setLinkMode("login");
    setLinkToken("");
  }

  function useRecord(row: Row, kind: string) {
    const next: Row = {};

    for (const [key, value] of Object.entries(row)) {
      if (
        key.endsWith("_id") &&
        typeof value === "number"
      ) {
        next[key] = value;
      }
    }

    if (
      "submitted_by" in row &&
      "attempt_number" in row
    ) {
      kind = "submission";
    } else if (
      "decision" in row &&
      ("entry_id" in row || "submission_id" in row)
    ) {
      kind = "review";
    } else if ("new_assignee" in row) {
      kind = "assignment";
    } else if (
      "sequence_number" in row &&
      "progress_percent" in row
    ) {
      kind = "progress_update";
    } else if (
      "event_type" in row &&
      "changed_by" in row
    ) {
      kind = "scope_event";
    }

    if (typeof row.id === "number") {
      next[`${kind}_id`] = row.id;
    }

    if (kind === "task" && typeof row.id === "number") {
      next.parent_task_id = row.id;
    }

    if (typeof next.employee_id === "number") {
      next.user_id = next.employee_id;
    }

    setContext(next);

    setNotice(
      "Selected IDs are ready. Choose another action; its matching ID fields will be filled in.",
    );
  }

  async function logout() {
    if (busy) return;

    setBusy(true);
    setError("");

    try {
      await api("/auth/logout", "POST");
      clearSession();
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 401
      ) {
        clearSession();
      } else {
        setError(message(error));
      }
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <main className="center">
        <div className="panel">
          <h1>Office PMS</h1>
          <p>Connecting to your workspace…</p>
        </div>
      </main>
    );
  }

  if (!spec || (!user && error)) {
    return (
      <main className="center">
        <div className="panel">
          <h1>Connection needed</h1>
          <p role="alert">{error}</p>

          <button
            onClick={() =>
              setAttempt((previous) => previous + 1)
            }
          >
            Try again
          </button>
        </div>
      </main>
    );
  }

  if (!user || linkMode !== "login") {
    return (
      <Auth
        mode={linkMode}
        initialToken={linkToken}
        signedIn={(account) => {
          setUser(account);
          setLinkMode("login");
          setLinkToken("");
          setError("");

          window.history.replaceState({}, "", "/");
        }}
      />
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          O <span>Office PMS</span>
        </div>

        <nav aria-label="Workspace">
          <button
            disabled={busy}
            className={
              section === "Overview" ? "active" : ""
            }
            onClick={() => navigate("Overview")}
          >
            Overview
          </button>

          {groups
            .filter((group) =>
              available.some(
                (item) => item.group === group,
              ),
            )
            .map((group) => (
              <button
                disabled={busy}
                key={group}
                className={
                  section === group ? "active" : ""
                }
                onClick={() => navigate(group)}
              >
                {group}
              </button>
            ))}
        </nav>

        <div className="sidebar-user">
          <strong>{user.full_name}</strong>

          <small>
            {words(user.role)}
            {user.seniority
              ? ` · ${words(user.seniority)}`
              : ""}
          </small>

          <button
            disabled={busy}
            className="secondary"
            onClick={() => void logout()}
          >
            Sign out
          </button>
        </div>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <div>
            <span className="eyebrow">
              Your office workspace
            </span>
            <h1>{section}</h1>
          </div>

          <span>
            {new Intl.DateTimeFormat("en-GB", {
              dateStyle: "full",
              timeZone: "Asia/Karachi",
            }).format(new Date())}
          </span>
        </header>

        {error && (
          <div className="alert error" role="alert">
            {error}
          </div>
        )}

        {notice && (
          <div className="alert success" role="status">
            {notice}
          </div>
        )}

        {Object.keys(context).length > 0 && (
          <div className="context">
            <strong>Selected record</strong>

            {Object.entries(context).map(([key, value]) => (
              <span key={key}>
                {words(key)}: {String(value)}
              </span>
            ))}

            <button
              disabled={busy}
              className="subtle"
              onClick={() => {
                setContext({});
                setContextVersion(
                  (previous) => previous + 1,
                );
              }}
            >
              Clear selection
            </button>
          </div>
        )}

        {section === "Overview" ? (
          <>
            <section className="welcome">
              <span className="eyebrow">
                Good work starts here
              </span>

              <h2>
                Welcome, {user.full_name.split(" ")[0]}.
              </h2>

              <p>
                Choose an area below to view records or
                complete an action. Daily reporting closes
                at 4:30 PM Pakistan time.
              </p>
            </section>

            <div className="feature-grid">
              {groups
                .filter((group) =>
                  available.some(
                    (item) => item.group === group,
                  ),
                )
                .map((group) => (
                  <button
                    key={group}
                    className="feature-card"
                    onClick={() => navigate(group)}
                  >
                    <strong>{group}</strong>

                    <span>
                      {
                        available.filter(
                          (item) => item.group === group,
                        ).length
                      }{" "}
                      available actions
                    </span>

                    <span>Open workspace →</span>
                  </button>
                ))}
            </div>

            <section className="panel">
              <h2>How to work with records</h2>

              <p>
                Open a section, choose a list action and
                select <strong>Load records</strong>.
                Use <strong>Use IDs</strong> on a result
                to fill matching ID fields in the next
                action. Select that action, check the
                details, then save.
              </p>

              <p>
                Record IDs remain visible for history and
                related workflows. A manager can invite
                users; seniors and juniors use their own
                accounts for reports and reviews.
              </p>
            </section>
          </>
        ) : (
          <>
            <div className="toolbar">
              <label>
                Find an action
                <input
                  type="search"
                  disabled={busy}
                  placeholder={`Search ${section.toLowerCase()}…`}
                  value={search}
                  onChange={(event) =>
                    setSearch(event.target.value)
                  }
                />
              </label>

              <label>
                Action
                <select
                  disabled={busy}
                  value={action?.key ?? ""}
                  onChange={(event) =>
                    setSelected(event.target.value)
                  }
                >
                  {actions.map((item) => (
                    <option
                      key={item.key}
                      value={item.key}
                    >
                      {title(item)}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {action ? (
              <ActionPanel
                key={`${action.key}:${contextVersion}`}
                action={action}
                spec={spec}
                context={context}
                useRecord={useRecord}
                expired={clearSession}
                lock={setBusy}
              />
            ) : (
              <p>No matching actions.</p>
            )}
          </>
        )}
      </main>
    </div>
  );
}