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
