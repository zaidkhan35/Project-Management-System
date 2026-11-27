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
test("task details keep discussion and history in context", async ({
  page,
}) => {
  await page.goto("/tasks?task=1&tab=discussion");
  const drawer = page.getByRole("dialog");
  await expect(
    drawer.getByRole("heading", { name: "Discussion", exact: true }),
  ).toBeVisible();
  await expect(
    drawer.getByRole("textbox", { name: "Add a comment" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "More actions" })).toHaveCount(
    0,
  );
  await drawer.getByRole("tab", { name: "History", exact: true }).click();
  await expect(page).toHaveURL(/tab=history/);
  await expect(
    drawer.getByRole("button", { name: "Assignments" }),
  ).toBeVisible();
});
test("employees see directory names without account controls", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("orbit-preview-role", '"junior"'),
  );
  await page.goto("/team");
  await expect(
    page.getByRole("heading", { name: "Team directory" }),
  ).toBeVisible();
  await expect(page.getByText("Team members", { exact: true })).toBeVisible();
  await expect(page.getByText("Active accounts", { exact: true })).toHaveCount(
    0,
  );
  const search = page.getByPlaceholder("Search name or specialty…");
  await search.fill("Product design");
  await expect(page.getByText("matching team members")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Deactivate account" }),
  ).toHaveCount(0);
});
test("junior report page has no senior or manager controls", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("orbit-preview-role", '"junior"'),
  );
  await page.goto("/reports");
  await expect(
    page.getByRole("tab", { name: "My report", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("tab", { name: /Reviews assigned to me/ }),
  ).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Reporting setup" })).toHaveCount(
    0,
  );
  await expect(page.getByRole("button", { name: "More actions" })).toHaveCount(
    0,
  );
});

test("project task routes preserve context and keyboard tabs", async ({
  page,
}) => {
  await page.goto("/projects/1");
  await page.locator(".project-task").first().click();
  await expect(page).toHaveURL(/\/projects\/1\/tasks\//);
  const drawer = page.getByRole("dialog");
  await expect(
    drawer.getByRole("navigation", { name: "Breadcrumb" }),
  ).toContainText("Projects");
  await drawer.getByRole("tab", { name: "History", exact: true }).click();
  await expect(page).toHaveURL(/tab=history/);
  await page.reload();
  await expect(
    drawer.getByRole("tab", { name: "History", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    drawer.getByText("Sequence Number", { exact: true }),
  ).toHaveCount(0);
  await page.screenshot({
    path: `test-results/round2-history-${test.info().project.name}.png`,
    fullPage: true,
  });
  await drawer.getByRole("button", { name: /Back to/ }).click();
  await expect(page).toHaveURL(/\/projects\/1\?section=tasks$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
test("notification bell opens an actionable center", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Notifications, \d+ unread/ }).click();
  const drawer = page.getByRole("dialog");
  await expect(
    drawer.getByRole("button", { name: "Mark all as read" }),
  ).toBeVisible();
  await drawer.getByRole("link", { name: "Open full inbox →" }).click();
  await expect(page).toHaveURL(/\/inbox$/);
  await expect(
    page.getByRole("checkbox", { name: "Unread only" }),
  ).toBeVisible();
});
