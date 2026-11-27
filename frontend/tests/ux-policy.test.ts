import { describe, it, expect } from "vitest";
import {
  ownerAt,
  reportingCheckpoint,
} from "../src/services/reportEligibility";
import { reportState, reportTabs } from "../src/services/reportState";
import type { User } from "../src/services/types";
const junior = { role: "employee", seniority: "junior" } as User,
  senior = { role: "employee", seniority: "senior" } as User,
  manager = { role: "admin_manager", seniority: null } as User;
describe("Role and reporting state policy", () => {
  it("keeps manager, senior and junior controls separate", () => {
    expect(reportTabs(junior).map((t) => t.id)).toEqual(["mine", "team"]);
    expect(reportTabs(senior).map((t) => t.id)).toEqual([
      "mine",
      "team",
      "review",
    ]);
    expect(reportTabs(manager).map((t) => t.id)).toEqual([
      "setup",
      "status",
      "team",
      "review",
    ]);
  });
  it("offers corrections only for junior submitted entries with changes requested", () => {
    const report = { revision: { submitted_at: "2026-11-26T12:00:00Z" } };
    expect(reportState(null)).toBe("missing");
    expect(reportState({ revision: { submitted_at: null } })).toBe("draft");
    expect(reportState(report, [], junior)).toBe("submitted");
    expect(
      reportState(report, [{ decision: "changes_requested" }], junior),
    ).toBe("changes_requested");
    expect(
      reportState(report, [{ decision: "changes_requested" }], senior),
    ).toBe("submitted");
  });
});
describe("Historical reporting eligibility", () => {
  const now = new Date("2026-11-27T07:00:00Z");
  const history = [
    { sequence_number: 1, changed_at: "2026-11-24T04:00:00Z", new_assignee: 1 },
    { sequence_number: 2, changed_at: "2026-11-26T06:00:00Z", new_assignee: 2 },
    { sequence_number: 3, changed_at: "2026-11-28T06:00:00Z", new_assignee: 1 },
  ];
  it("uses the Pakistan end of past day, not current ownership", () => {
    expect(new Date(reportingCheckpoint("2026-11-25", now)).toISOString()).toBe(
      "2026-11-25T18:59:59.999Z",
    );
    expect(
      ownerAt(history, reportingCheckpoint("2026-11-25", now)).new_assignee,
    ).toBe(1);
    expect(
      ownerAt(history, reportingCheckpoint("2026-11-26", now)).new_assignee,
    ).toBe(2);
  });
  it("uses now today and excludes planned future coverage", () => {
    expect(reportingCheckpoint("2026-11-27", now)).toBe(now.getTime());
    expect(
      ownerAt(history, reportingCheckpoint("2026-11-27", now)).new_assignee,
    ).toBe(2);
    expect(
      ownerAt(history, reportingCheckpoint("2026-11-23", now)),
    ).toBeUndefined();
    expect(() => reportingCheckpoint("2026-11-28", now)).toThrow();
  });
});
