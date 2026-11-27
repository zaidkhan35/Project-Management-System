import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { TabBar } from "../src/components/TabBar";
import { aggregateProgress } from "../src/services/progress";
import { notificationLink } from "../src/services/notifications";
describe("Round 2 contracts", () => {
  it("separates completed work from partial progress and weights projects", () => {
    const p = aggregateProgress([
      {
        main_task_count: 5,
        completed_main_task_count: 1,
        progress_percent: 26,
        status_counts: { done: 1, in_progress: 1, blocked: 1, todo: 2 },
        blocked_task_ids: [7],
      },
    ]);
    expect(p.completion).toBe(20);
    expect(p.average).toBe(26);
    expect(p.blockedIds).toEqual([7]);
    expect(
      aggregateProgress([
        {
          main_task_count: 1,
          completed_main_task_count: 1,
          progress_percent: 100,
        },
        {
          main_task_count: 4,
          completed_main_task_count: 0,
          progress_percent: 0,
        },
      ]).average,
    ).toBe(20);
  });
  it("links notifications to the exact blocker within its project", () => {
    expect(
      notificationLink({ task_id: 2, blocker_id: 7 }, [
        { id: 2, project_id: 3 },
      ] as any),
    ).toBe("/projects/3/tasks/2?tab=blockers&blocker=7");
    expect(notificationLink({ project_id: 3, blocker_id: 9 }, [])).toBe(
      "/projects/3?section=blockers&blocker=9",
    );
  });
  it("supports keyboard selection and connects the panel to its active tab", async () => {
    function Harness() {
      const [value, set] = useState("overview");
      return (
        <TabBar
          label="Task"
          tabs={[
            { id: "overview", label: "Overview" },
            { id: "blockers", label: "Blockers", count: 2, urgent: true },
          ]}
          value={value}
          onChange={set}
        >
          Content
        </TabBar>
      );
    }
    render(<Harness />);
    const user = userEvent.setup();
    screen.getByRole("tab", { name: "Overview" }).focus();
    await user.keyboard("{ArrowRight}");
    const active = screen.getByRole("tab", { name: "Blockers 2" });
    expect(active).toHaveFocus();
    expect(active).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveAttribute(
      "aria-labelledby",
      active.id,
    );
    await user.keyboard("{Home}");
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveFocus();
  });
});
