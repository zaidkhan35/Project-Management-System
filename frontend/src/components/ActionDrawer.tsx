import { useNavigate } from "react-router-dom";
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
      values.requirement_id,
      values.work_date,
      values.__work_date,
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
      {query.error && (
        <button
          type="button"
          className="text-button"
          onClick={() => query.refetch()}
        >
          Retry loading choices
        </button>
      )}
      {!query.isPending && !query.data?.length && !query.error && (
        <small className="notice">
          No available {human(name.replace(/_id$/, "")).toLowerCase()} options.
          {name === "task_id" && /report|draft_entry/.test(operation.name)
            ? " No eligible active tasks were found at this reporting date’s ownership checkpoint. Check the date or ask your manager to verify assignment history. Archived historical work needs a backend eligibility source."
            : ""}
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
  const navigate = useNavigate();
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
  const creatingReport = operation.name === "create_daily_report_draft";
  const requirementId = values.params?.requirement_id ?? context.requirement_id;
  const existing = useQuery({
    queryKey: ["existing-report-check", a.data.user.id, requirementId],
    enabled: creatingReport && !!requirementId,
    retry: false,
    queryFn: async ({ signal }) => {
      try {
        return await request(
          `/daily-reports/requirements/${requirementId}`,
          "GET",
          undefined,
          signal,
        );
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
  const openExisting = () => {
    close();
    a.refresh();
    navigate(
      `/reports${context.__work_date ? `?date=${context.__work_date}` : ""}`,
    );
  };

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
      if (creatingReport) {
        const check = await existing.refetch();
        if (check.error) throw check.error;
        if (check.data) return;
      }
      if (creatingReport || operation.name === "add_my_draft_entry") {
        const entries = creatingReport ? (p.body?.entries ?? []) : [p.body];
        const selectedTasks = entries.filter((e: Row) => e.task_id);
        if (selectedTasks.length) {
          const eligible = await choicesFor(
            "task_id",
            { ...context, ...v.params, ...v.body },
            a.data,
            operation,
          );
          if (
            selectedTasks.some(
              (e: Row) => !eligible.some((o) => o.value === String(e.task_id)),
            )
          )
            throw new Error(
              "An assignment changed or is unavailable for this reporting day. Reopen the task picker and choose eligible work.",
            );
        }
      }
      if (
        operation.method === "DELETE" &&
        !window.confirm("Remove this record? This cannot be undone here.")
      )
        return;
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
      if (creatingReport && e instanceof ApiError && e.status === 409) {
        const check = await existing.refetch();
        if (check.data) {
          setError("");
          return;
        }
      }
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
      {creatingReport && existing.data && (
        <section className="notice">
          <h3>You already have a report for this day</h3>
          <p>
            One daily report contains all your work updates. Continue the
            existing draft or view its submitted version.
          </p>
          <button className="button primary" onClick={openExisting}>
            {existing.data.revision?.submitted_at
              ? "View submitted report"
              : "Continue draft"}
          </button>
        </section>
      )}
      {creatingReport && existing.error && (
        <ErrorState error={existing.error} retry={() => existing.refetch()} />
      )}
      <form
        hidden={creatingReport && !!existing.data}
        onSubmit={form.handleSubmit(execute)}
      >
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
          {error && (
            <p role="alert" className="field-error">
              {error} Your input is preserved. Review it and try again, or
              cancel to return.
            </p>
          )}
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
              disabled={
                busy ||
                !validation.success ||
                (creatingReport &&
                  (!requirementId ||
                    existing.isPending ||
                    existing.isFetching ||
                    !!existing.error ||
                    !!existing.data))
              }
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
      {creatingReport && result && (
        <button className="button primary" onClick={openExisting}>
          Continue draft in My reports
        </button>
      )}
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
