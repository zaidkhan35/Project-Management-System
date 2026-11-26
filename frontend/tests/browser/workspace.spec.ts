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
