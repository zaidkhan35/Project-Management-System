import type { Row } from "../services/types";
export const human = (s: string) =>
  s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const today = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
export const dateLabel = (v?: string) =>
  v
    ? new Intl.DateTimeFormat("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "Asia/Karachi",
      }).format(new Date(v.length === 10 ? v + "T12:00:00Z" : v))
    : "Not set";
export const timeLabel = (v?: string) =>
  v
    ? new Intl.DateTimeFormat("en-GB", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Asia/Karachi",
      }).format(new Date(v))
    : "";
export const errorText = (e: unknown) =>
  e instanceof Error ? e.message : "Something went wrong. Please retry.";
export const initials = (name: string) =>
  name
    .split(" ")
    .map((x) => x[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
export const overdue = (r: Row) =>
  r.status !== "done" &&
  r.status !== "completed" &&
  !!r.due_at &&
  Date.parse(r.due_at) < Date.now();
export const percent = (a: number, b: number) =>
  b ? Math.round((a / b) * 100) : 0;
export function storage<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null") ?? fallback;
  } catch {
    return fallback;
  }
}
export function remember(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Storage may be disabled. */
  }
}
export function csv(rows: Row[], filename: string) {
  const keys = [...new Set(rows.flatMap(Object.keys))].filter(
    (k) => !k.endsWith("_id") && k !== "id",
  );
  const quote = (v: unknown) =>
    '"' +
    String(v ?? "")
      .replace(/^[=+@-]/, "'")
      .replaceAll('"', '""') +
    '"';
  const text = [
    keys.map(quote).join(","),
    ...rows.map((row) =>
      keys
        .map((k) =>
          quote(typeof row[k] === "object" ? JSON.stringify(row[k]) : row[k]),
        )
        .join(","),
    ),
  ].join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob(["\uFEFF" + text], { type: "text/csv;charset=utf-8;" }),
  );
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
