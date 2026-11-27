import { request } from "./api";
import type { User } from "./types";
export interface DirectoryPage {
  items: User[];
  total: number;
  limit: number;
  offset: number;
}
export function directory(
  filters: {
    q?: string;
    specialty?: string;
    level?: string;
    offset?: number;
  } = {},
  signal?: AbortSignal,
) {
  const query = new URLSearchParams({
    limit: "20",
    offset: String(filters.offset ?? 0),
  });
  for (const key of ["q", "specialty", "level"] as const)
    if (filters[key]) query.set(key, filters[key]!);
  return request<DirectoryPage>(
    `/employees/directory?${query}`,
    "GET",
    undefined,
    signal,
  );
}
export async function directoryPeople(signal?: AbortSignal): Promise<User[]> {
  const people: User[] = [];
  for (let offset = 0; offset < 100000; offset += 100) {
    const page = await request<DirectoryPage>(
      `/employees/directory?limit=100&offset=${offset}`,
      "GET",
      undefined,
      signal,
    );
    people.push(...page.items);
    if (people.length >= page.total || page.items.length < 100) return people;
  }
  throw new Error("Directory is too large. Use the Team search.");
}
