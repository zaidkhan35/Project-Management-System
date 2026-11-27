import { beforeEach, describe, it, expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppContext, type AppContextValue } from "../src/lib/context";
import { ActionDrawer } from "../src/components/ActionDrawer";
import { CommentSection } from "../src/components/CommentSection";
import { TaskDetails } from "../src/components/TaskDetails";
import { catalog } from "../src/services/catalog";
import contract from "../src/services/preview-contract.json";
import { all, request, ApiError } from "../src/services/api";
import type { ReactNode } from "react";
vi.mock("../src/services/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/services/api")>()),
  all: vi.fn(),
  request: vi.fn(),
}));
const user = {
  id: 2,
  full_name: "Abdul Wahab",
  role: "employee",
  seniority: "junior",
  specialty_id: 1,
  is_active: true,
} as const;
const task = {
  id: 10,
  title: "Figma design",
  project_id: 1,
  assignee_id: 2,
  status: "in_progress",
  priority: "medium",
  due_at: "2026-11-30T10:00:00Z",
  progress_percent: 50,
};
const context = {
  data: {
    user,
    people: [user],
    projects: [
      {
        id: 1,
        name: "School",
        status: "active",
        start_date: "2026-11-01",
        target_end_date: "2026-11-30",
        description: null,
      },
    ],
    tasks: [task],
    memberships: [],
    specialties: [],
    directoryAvailable: true,
  },
  spec: contract,
  operations: catalog(contract),
  open: vi.fn(),
  refresh: vi.fn(),
  person: () => "Abdul Wahab",
  project: () => "School",
  task: () => "Figma design",
} as AppContextValue;
function mount(child: ReactNode) {
  return render(
    <MemoryRouter>
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <AppContext.Provider value={context}>{child}</AppContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
beforeEach(() => {
  vi.mocked(all).mockResolvedValue([]);
  vi.mocked(request).mockReset();
});
describe("Existing-report recovery", () => {
  const op = catalog(contract).find(
    (o) => o.name === "create_daily_report_draft",
  )!;
  const existing = {
    id: 5,
    revision: { id: 9, submitted_at: null, entries: [] },
  };
  it("checks existence before enabling a create operation", async () => {
    vi.mocked(request).mockResolvedValue(existing);
    mount(
      <ActionDrawer
        operation={op}
        context={{ requirement_id: 4, __work_date: "2026-11-26" }}
        close={() => {}}
      />,
    );
    expect(
      await screen.findByRole("button", { name: "Continue draft" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Preview action" })).toBeNull();
    expect(vi.mocked(request).mock.calls.every((c) => c[1] === "GET")).toBe(
      true,
    );
  });
  it("recovers a concurrent create conflict with an existing-report action", async () => {
    let gets = 0;
    vi.mocked(request).mockImplementation(async (_path, method) => {
      if (method === "POST")
        throw new ApiError(409, "A report already exists for this date.");
      gets++;
      if (gets <= 2) throw new ApiError(404, "No report");
      return existing;
    });
    mount(
      <ActionDrawer
        operation={op}
        context={{ requirement_id: 4, __work_date: "2026-11-26" }}
        close={() => {}}
      />,
    );
    const button = await screen.findByRole("button", {
      name: "Preview action",
    });
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.click(button);
    expect(
      await screen.findByRole("button", { name: "Continue draft" }),
    ).toBeInTheDocument();
    expect(
      vi.mocked(request).mock.calls.filter((c) => c[1] === "POST"),
    ).toHaveLength(1);
  });
});
describe("Contextual work", () => {
  it("shows five task sections without a catch-all or project actions", async () => {
    mount(<TaskDetails task={task} close={() => {}} />);
    for (const name of [
      "Overview",
      "Subtasks 0/0",
      "Discussion",
      "Blockers",
      "History",
    ])
      expect(
        screen.getByRole("tab", { name, exact: true }),
      ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "More actions" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reassign task" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit project" })).toBeNull();
  });
  it("rolls back a failed optimistic comment and preserves typed text", async () => {
    vi.mocked(request).mockRejectedValue(
      new ApiError(503, "Temporarily unavailable"),
    );
    mount(<CommentSection kind="tasks" id={10} />);
    const input = await screen.findByRole("textbox", { name: "Add a comment" });
    await userEvent.type(input, "Please check the design.");
    await userEvent.click(screen.getByRole("button", { name: "Post comment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your text is kept",
    );
    expect(input).toHaveValue("Please check the design.");
    expect(screen.queryByText("Saving…")).toBeNull();
  });
});
