import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, get, setAccessToken } from "../api/client";

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.restoreAllMocks();
  setAccessToken(null);
});

describe("api client", () => {
  it("sends the bearer token and returns JSON", async () => {
    setAccessToken("tok");
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(json(200, { ok: 1 }));
    expect(await get("/x")).toEqual({ ok: 1 });
    const headers = f.mock.calls[0][1]!.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer tok");
  });

  it("refreshes once on 401 with the CSRF header and retries", async () => {
    setAccessToken("old");
    const f = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, { code: "invalid_token" }))
      .mockResolvedValueOnce(json(200, { access_token: "new", user: null }))
      .mockResolvedValueOnce(json(200, { ok: 2 }));
    expect(await get("/x")).toEqual({ ok: 2 });
    expect(f.mock.calls[1][0]).toBe("/api/v1/auth/refresh");
    expect((f.mock.calls[1][1]!.headers as Record<string, string>)["X-CCC-CSRF"]).toBe("1");
    expect((f.mock.calls[2][1]!.headers as Record<string, string>).Authorization).toBe("Bearer new");
  });

  it("maps problem+json errors to ApiError codes", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(403, { code: "missing_permission", detail: "no" }));
    await expect(get("/x")).rejects.toMatchObject({ status: 403, code: "missing_permission" });
  });

  it("reports network failures distinctly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    const err = (await get("/x").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("network");
  });

  it("never stores the access token in localStorage", async () => {
    setAccessToken("secret-token");
    expect(JSON.stringify({ ...localStorage })).not.toContain("secret-token");
  });
});
