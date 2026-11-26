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
