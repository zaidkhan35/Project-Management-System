import { useQuery } from "@tanstack/react-query";
import { all, pooled, request } from "../services/api";
import { useApp } from "../lib/context";
import { EmptyState, ErrorState, Skeleton } from "./ui";
export function ReportContributions({
  revisionId,
  day,
  submitted,
}: {
  revisionId: number;
  day: string;
  submitted: boolean;
}) {
  const a = useApp();
  const q = useQuery({
    queryKey: ["own-contributions", a.data.user.id, revisionId],
    queryFn: async ({ signal }) => {
      const links = await all(
        `/daily-reports/revisions/${revisionId}/contributions`,
        signal,
      );
      if (!links.length) return [];
      const reports = await all(
        `/daily-reports/submitted?start_date=${day}&end_date=${day}`,
        signal,
      );
      const details = await pooled(
        reports.filter((r) => r.report_type === "junior_update"),
        (r) =>
          request(
            `/daily-reports/submitted/${r.revision_id}`,
            "GET",
            undefined,
            signal,
          ),
      );
      return links.map((link) => {
        const report = details.find((r) =>
          r.entries.some((e: { id: number }) => e.id === link.junior_entry_id),
        );
        return {
          ...link,
          id: link.id,
          author: report?.employee_name,
          entry: report?.entries.find(
            (e: { id: number }) => e.id === link.junior_entry_id,
          ),
        };
      });
    },
  });
  return (
    <section className="section-space">
      <h3>Junior contributions in this report</h3>
      <p>
        Original authors keep credit. The server requires an approved entry
        reviewed by you for the same reporting day.
      </p>
      {q.isPending ? (
        <Skeleton count={1} />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !q.data.length ? (
        <EmptyState title="No junior contributions included" />
      ) : (
        q.data.map((c) => (
          <article className="report-entry" key={c.id}>
            <strong>{c.author ?? "Historical contribution"}</strong>
            <p>
              {c.entry?.completed_work ??
                "This linked entry is no longer in the latest shared report feed. The original reference is preserved."}
            </p>
            {!submitted && (
              <button
                className="text-button danger"
                onClick={() =>
                  a.open("delete_my_report_contribution", {
                    contribution_id: c.id,
                    revision_id: revisionId,
                  })
                }
              >
                Remove contribution
              </button>
            )}
          </article>
        ))
      )}
      {!submitted && (
        <>
          <p className="muted">
            The picker shows submitted candidates. Approval eligibility is
            checked when you save; the current API does not provide a list of
            your approved candidates.
          </p>
          <button
            className="button secondary"
            onClick={() =>
              a.open("add_my_report_contribution", {
                revision_id: revisionId,
                __work_date: day,
              })
            }
          >
            Select junior contribution
          </button>
        </>
      )}
    </section>
  );
}
