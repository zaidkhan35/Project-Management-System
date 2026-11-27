import { describe, it, expect, vi } from "vitest";
import {
  render,
  screen,
  within,
  waitFor,
  fireEvent,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "../src/App";
import { ToastProvider } from "../src/components/ui";
function mount(path = "/") {
  window.history.replaceState({}, "", path);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <App />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return client;
}
describe("Actual app screens with sample API data", () => {
  for (const [path, title] of [
    ["/", "Your work, in focus."],
    ["/tasks", "Tasks"],
    ["/projects", "Projects"],
    ["/team", "People & specialties"],
    ["/calendar", "Calendar & leave"],
    ["/reports", "Reports"],
    ["/inbox", "Inbox"],
    ["/settings", "Settings"],
  ]) {
    it(`renders ${path} without a runtime error`, async () => {
      mount(path);
      await screen.findByRole(
        "heading",
        { name: title, exact: true },
        { timeout: 10000 },
      );
      expect(screen.getByText(/DESIGN PREVIEW/)).toBeInTheDocument();
    });
  }
  it("opens project details by its named record", async () => {
    mount("/projects/1");
    await screen.findByRole("heading", {
      name: "Website experience",
      exact: true,
    });
    expect(
      screen.getByRole("heading", { name: "Project team" }),
    ).toBeInTheDocument();
  });
  it("uses searchable named selections and resets incompatible assignee", async () => {
    mount("/tasks");
    const u = userEvent.setup();
    await u.click(
      await screen.findByRole("button", { name: "Add task", exact: true }),
    );
    const d = await screen.findByRole("dialog");
    expect(
      within(d).getByRole("button", { name: "Preview action" }),
    ).toBeDisabled();
    const picker = await within(d).findByRole("combobox", {
      name: "Project *",
    });
    await waitFor(() => expect(picker).toBeEnabled());
    await u.click(picker);
    await u.type(
      screen.getByRole("combobox", { name: "Search Project *" }),
      "Website",
    );
    await u.click(
      await screen.findByRole("option", { name: /Website experience/ }),
    );
    await waitFor(() =>
      expect(
        within(d).getByRole("combobox", { name: "Project *" }),
      ).toHaveTextContent("Website experience"),
    );
    expect(within(d).queryByLabelText("Project id")).toBeNull();
  });
  it("disables prepare when existence check finds no missing requirements", async () => {
    mount("/reports");
    expect(
      await screen.findByRole("heading", { name: "Everyone is set for today" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Prepare .*requirements/ }),
    ).not.toBeInTheDocument();
  });
  it("switches and remembers theme", async () => {
    mount();
    const u = userEvent.setup();
    const buttons = await screen.findAllByRole("button", {
      name: "Switch to light theme",
    });
    await u.click(buttons[0]);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("orbit-theme")).toBe('"light"');
  });
  it("opens command palette from Ctrl K and navigates by name", async () => {
    mount();
    await screen.findByRole("heading", {
      name: "Your work, in focus.",
      exact: true,
    });
    const u = userEvent.setup();
    await u.keyboard("{Control>}k{/Control}");
    const input = await screen.findByRole("combobox", {
      name: "Global search",
    });
    await u.type(input, "Employee portal");
    await u.click(screen.getByRole("option", { name: /^Employee portal/ }));
    expect(
      await screen.findByRole("heading", {
        name: "Employee portal",
        exact: true,
      }),
    ).toBeInTheDocument();
  });
  it("warns before discarding an edited project", async () => {
    mount("/projects");
    const u = userEvent.setup();
    await u.click(
      await screen.findByRole("button", { name: "New project", exact: true }),
    );
    const dialog = await screen.findByRole("dialog");
    await u.type(
      within(dialog).getByRole("textbox", { name: "Name *" }),
      "Test project",
    );
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await u.keyboard("{Escape}");
    expect(confirm).toHaveBeenCalled();
    expect(dialog).toBeInTheDocument();
    confirm.mockReturnValue(true);
    await u.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });
  it("shows junior report workflow without manager actions", async () => {
    localStorage.setItem("orbit-preview-role", '"junior"');
    mount("/reports");
    expect(
      await screen.findByRole("heading", { name: /Continue draft/ }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: "Today’s setup" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Submit report" }),
    ).toBeDisabled();
  });
  it("keeps unsafe preview writes from reaching the backend", async () => {
    const fetch = vi.spyOn(globalThis, "fetch");
    mount("/projects");
    const u = userEvent.setup();
    await u.click(
      await screen.findByRole("button", { name: "New project", exact: true }),
    );
    const d = await screen.findByRole("dialog");
    await u.type(
      within(d).getByRole("textbox", { name: "Name *" }),
      "Preview project",
    );
    const dates = d.querySelectorAll("input[type=date]");
    fireEvent.change(dates[1], { target: { value: "2027-12-31" } });
    await u.click(within(d).getByRole("button", { name: "Preview action" }));
    expect(
      await screen.findByText(/Preview only: this action is not saved/),
    ).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });
});
