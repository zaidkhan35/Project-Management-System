import { describe, it, expect, vi, afterEach } from "vitest";
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.resetModules();
});
async function live() {
  vi.resetModules();
  vi.stubEnv("VITE_PREVIEW_MODE", "false");
  return import("../src/services/api");
}
describe("Live transport contract (mock HTTP; no backend writes)", () => {
  it("keeps session cookies and the existing write header", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ id: 4 }), { status: 201 }),
      );
    vi.stubGlobal("fetch", fetch);
    const { request } = await live();
    await request("/projects", "POST", { name: "Website" });
    expect(fetch).toHaveBeenCalledWith(
      "/api/projects",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        headers: expect.objectContaining({ "X-Requested-With": "office-pms" }),
        body: '{"name":"Website"}',
      }),
    );
  });
  it("fetches every list page instead of hiding records after 100", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(Array.from({ length: 100 }, (_, id) => ({ id }))),
        ),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify([{ id: 100 }])));
    vi.stubGlobal("fetch", fetch);
    const { all } = await live();
    expect(await all("/users")).toHaveLength(101);
    expect(fetch.mock.calls[1][0]).toBe("/api/users?limit=100&offset=100");
  });
  it("preserves field validation messages and retry delay", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [{ loc: ["body", "title"], msg: "Title is required" }],
          }),
          { status: 422, headers: { "Retry-After": "60" } },
        ),
      ),
    );
    const { request } = await live();
    await expect(request("/projects", "POST", {})).rejects.toMatchObject({
      status: 422,
      fields: { title: "Title is required" },
      message: "Title is required Try again in 60 seconds.",
    });
  });
  it("does not retry an ambiguous write failure", async () => {
    const fetch = vi.fn().mockRejectedValue(new TypeError("offline"));
    vi.stubGlobal("fetch", fetch);
    const { request } = await live();
    await expect(request("/projects", "POST", {})).rejects.toThrow(
      "may have saved",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("signals expired sessions without inventing an authentication flow", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response('{"detail":"Please log in again"}', { status: 401 }),
        ),
    );
    const handler = vi.fn();
    window.addEventListener("pms-session-expired", handler);
    const { request } = await live();
    await expect(request("/projects")).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledTimes(1);
    window.removeEventListener("pms-session-expired", handler);
  });
});
