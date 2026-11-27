import { directoryPeople } from "./directory";
import type { Row, User, Project, Task, Workspace, Spec } from "./types";
export const previewMode = import.meta.env.VITE_PREVIEW_MODE === "true";
export class ApiError extends Error {
  status: number;
  fields: Record<string, string>;
  constructor(
    status: number,
    message: string,
    fields: Record<string, string> = {},
  ) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}
export async function request<T = Row>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  if (previewMode) {
    const { previewRequest } = await import("./preview");
    return previewRequest(path, method, body) as Promise<T>;
  }
  let res: Response;
  try {
    res = await fetch("/api" + path, {
      method,
      credentials: "include",
      cache: "no-store",
      signal,
      headers: {
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(method === "GET" ? {} : { "X-Requested-With": "office-pms" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new ApiError(
      0,
      method === "GET"
        ? "Cannot reach the server. Check your connection."
        : "Connection lost. The change may have saved. Refresh before retrying.",
    );
  }
  const text = await res.text();
  let data: Row | null = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* Report non-JSON responses safely. */
  }
  if (!res.ok) {
    const fields: Record<string, string> = {};
    if (Array.isArray(data?.detail))
      for (const issue of data.detail)
        fields[(issue.loc ?? []).slice(1).join(".")] = issue.msg;
    const message =
      typeof data?.detail === "string"
        ? data.detail
        : Object.values(fields).join("\n") ||
          "The server could not complete this request.";
    if (res.status === 401 && path !== "/auth/login" && path !== "/auth/me")
      window.dispatchEvent(new Event("pms-session-expired"));
    throw new ApiError(
      res.status,
      message +
        (res.headers.get("Retry-After")
          ? ` Try again in ${res.headers.get("Retry-After")} seconds.`
          : ""),
      fields,
    );
  }
  if (text && !data && text !== "null")
    throw new ApiError(502, "Unexpected response. Check the API proxy.");
  return data as T;
}
export async function all<T = Row>(
  path: string,
  signal?: AbortSignal,
): Promise<T[]> {
  const result: T[] = [];
  for (let offset = 0; offset < 100000; offset += 100) {
    const page = await request<T[]>(
      path + (path.includes("?") ? "&" : "?") + `limit=100&offset=${offset}`,
      "GET",
      undefined,
      signal,
    );
    if (!Array.isArray(page)) throw new Error("Expected a list response.");
    result.push(...page);
    if (page.length < 100) return result;
  }
  throw new Error(
    "This list exceeds the supported size. Narrow the date range.",
  );
}
export async function pooled<T, R>(
  items: T[],
  fn: (item: T) => Promise<R>,
): Promise<R[]> {
  const result: R[] = [];
  let next = 0;
  await Promise.all(
    Array.from({ length: Math.min(4, items.length) }, async () => {
      while (next < items.length) {
        const i = next++;
        result[i] = await fn(items[i]);
      }
    }),
  );
  return result;
}
export const getSpec = (signal?: AbortSignal) =>
  request<Spec>("/openapi.json", "GET", undefined, signal);
export async function workspace(
  user: User,
  signal?: AbortSignal,
): Promise<Workspace> {
  const [projects, people, specialties] = await Promise.all([
    all<Project>("/projects?include_archived=true", signal),
    user.role === "admin_manager" || previewMode
      ? all<User>("/users", signal)
      : directoryPeople(signal),
    all("/specialties", signal),
  ]);
  const visible = projects.filter((p) => p.status !== "archived");
  const [main, membershipGroups] = await Promise.all([
    pooled(visible, (p) => all<Task>(`/projects/${p.id}/tasks`, signal)),
    pooled(visible, (p) => all(`/projects/${p.id}/members`, signal)),
  ]);
  const mains = main.flat();
  const children = (
    await pooled(mains, (t) => all<Task>(`/tasks/${t.id}/subtasks`, signal))
  ).flat();
  return {
    user,
    projects,
    people,
    specialties,
    tasks: [...new Map([...mains, ...children].map((t) => [t.id, t])).values()],
    memberships: membershipGroups.flat(),
    directoryAvailable: true,
  };
}
export const perform = (method: string, path: string, body?: unknown) =>
  request(path, method, body);
