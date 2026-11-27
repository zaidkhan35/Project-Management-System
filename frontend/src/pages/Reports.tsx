import { TabBar } from "../components/TabBar";
import { ReportContributions } from "../components/ReportContributions";
import {
  reportTabs,
  reportState,
  reportStateActions,
} from "../services/reportState";
import { useSearchParams } from "react-router-dom";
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
  const [searchParams, setSearchParams] = useSearchParams();
  const a = useApp(),
    toast = useToast();
  const manager = a.data.user.role === "admin_manager",
    senior = a.data.user.seniority === "senior";
  const allowedTabs = reportTabs(a.data.user);
  const tab = allowedTabs.some((t) => t.id === searchParams.get("tab"))
    ? searchParams.get("tab")!
    : manager
      ? "setup"
      : "mine";
  const setTab = (value: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("tab", value);
    setSearchParams(next);
  };
  const [date, setDate] = useState(searchParams.get("date") ?? today()),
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
        `/daily-reports/submitted?start_date=${date}&end_date=${end}${!manager ? "&employee_id=" + a.data.user.id : employee ? "&employee_id=" + employee : ""}`,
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
    enabled: manager || senior,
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
  const reviews = useQuery({
    queryKey: ["my-report-feedback", a.data.user.id, own.data?.revision?.id],
    queryFn: ({ signal }) =>
      all(`/daily-reports/revisions/${own.data!.revision.id}/reviews`, signal),
    enabled: !manager && !!own.data?.revision?.submitted_at,
  });
  const state = reportState(own.data, reviews.data ?? [], a.data.user);
  const tabs = reportTabs(a.data.user);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">A clear picture of everyone’s day</span>
          <h1>Reports</h1>
          <p>Prepare the day, share your progress, and give useful feedback.</p>
        </div>
      </div>
      <p className="notice">
        {manager
          ? "Manager reporting controls: prepare reporting days, track submissions, and assign reviewers."
          : senior
            ? "My reports are your own work. Reviews assigned to me contains junior entries awaiting your decision."
            : "Your reports, history, and feedback. Review and manager controls are kept separate."}
      </p>
      <TabBar
        label="Report views"
        tabs={tabs.map((t) => ({ id: t.id, label: t.name }))}
        value={tab}
        onChange={setTab}
      >
        {tab === "setup" && (
          <>
            <div className="heading-actions section-space">
              <button
                className="button secondary"
                onClick={() => a.open("list_report_requirements")}
              >
                View requirements
              </button>
              <button
                className="button secondary"
                onClick={() => a.open("recover_historical_report_requirement")}
              >
                Recover missing reporting day
              </button>
            </div>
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
                        Select employees below. Their leave and holiday
                        exemptions are calculated by the backend.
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
        {tab !== "setup" && tab !== "review" && (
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
                {manager && a.data.directoryAvailable && (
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
                Deadline: 4:30 PM Pakistan time. Late submissions remain marked
                as late.
              </p>
              <button
                className="button primary"
                onClick={() =>
                  a.open(
                    "create_daily_report_draft",
                    { requirement_id: requirement.id, __work_date: date },
                    { entries: [] },
                  )
                }
              >
                <Plus size={16} />
                Write report
              </button>
            </section>
          ) : (
            <section className="card">
              <div className="section-heading">
                <div>
                  <h2>
                    {reportStateActions[state]} · {dateLabel(date)}
                  </h2>
                  <StatusPill
                    value={
                      own.data.revision.submitted_at ? "submitted" : "draft"
                    }
                  />
                </div>
                {!own.data.revision.submitted_at ? (
                  <button
                    className="button primary"
                    disabled={!own.data.revision.entries.length}
                    onClick={() =>
                      a.open("submit_my_daily_report", {
                        revision_id: own.data!.revision.id,
                        __work_date: date,
                      })
                    }
                  >
                    <Send size={16} />
                    Submit report
                  </button>
                ) : state === "changes_requested" ? (
                  <button
                    className="button primary"
                    onClick={() =>
                      a.open("create_my_report_correction", {
                        revision_id: own.data!.revision.id,
                        __work_date: date,
                      })
                    }
                  >
                    Revise report
                  </button>
                ) : null}
              </div>
              {own.data.revision.submitted_at && reviews.isPending && (
                <Skeleton count={1} />
              )}
              {reviews.error && (
                <ErrorState
                  error={reviews.error}
                  retry={() => reviews.refetch()}
                />
              )}
              {reviews.data?.map((review) => (
                <article className="report-entry" key={review.id}>
                  <StatusPill value={review.decision} />
                  <p>{review.feedback ?? "No additional feedback."}</p>
                  <small>Reviewed by {a.person(review.reviewer_id)}</small>
                </article>
              ))}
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
                    {!own.data!.revision.submitted_at && (
                      <button
                        className="text-button danger"
                        onClick={() =>
                          a.open("remove_my_draft_entry", {
                            entry_id: entry.id,
                          })
                        }
                      >
                        Remove entry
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
                      __work_date: date,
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
                        __work_date: date,
                      })
                    }
                  >
                    Read feedback
                  </button>
                )}
              </div>
              {senior && (
                <ReportContributions
                  revisionId={own.data.revision.id}
                  day={date}
                  submitted={!!own.data.revision.submitted_at}
                />
              )}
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
                : "All pending entries assigned to you, including earlier reporting days. Read the work, then approve it or explain the changes needed."}
            </p>
            {queue.isPending ? (
              <Skeleton />
            ) : queue.error ? (
              <ErrorState error={queue.error} retry={() => queue.refetch()} />
            ) : (
              <DataTable
                name={`Review inbox-${a.data.user.id}`}
                rows={queue.data ?? []}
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
                    {manager &&
                      detail.data?.report_type === "junior_update" && (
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
      </TabBar>
    </>
  );
}
