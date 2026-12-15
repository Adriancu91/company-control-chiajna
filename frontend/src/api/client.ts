/**
 * Minimal API client.
 * - Access token lives only in memory (never localStorage).
 * - The refresh token is an HttpOnly cookie handled by the browser; /auth/refresh needs the
 *   X-CCC-CSRF header, which a cross-site page cannot send without a CORS preflight.
 */
import type { TokenOut } from "./types";

/** True only in the GitHub Pages preview build (VITE_DEMO=1): requests go to an in-browser fake API. */
export const DEMO = import.meta.env.VITE_DEMO === "1";

export class ApiError extends Error {
  status: number;
  code: string;
  extra: Record<string, unknown>;
  constructor(status: number, code: string, detail: string, extra: Record<string, unknown> = {}) {
    super(detail);
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

let accessToken: string | null = null;
let refreshing: Promise<TokenOut | null> | null = null;
let onSessionLost: (() => void) | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}
export function setSessionLostHandler(fn: () => void) {
  onSessionLost = fn;
}

const BASE = "/api/v1";

async function parse(res: Response): Promise<unknown> {
  if (res.status === 204) return null;
  const text = await res.text();
  return text ? JSON.parse(text) : null;
}

async function raw(method: string, path: string, body?: unknown, extraHeaders: Record<string, string> = {}) {
  const headers: Record<string, string> = { Accept: "application/json", ...extraHeaders };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (DEMO) {
    const { demoFetch } = await import("../demo/server");
    return demoFetch(method, path, body, headers);
  }
  try {
    return await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, "network", "Network error");
  }
}

export async function refreshSession(): Promise<TokenOut | null> {
  if (!refreshing) {
    refreshing = (async () => {
      const res = await raw("POST", "/auth/refresh", undefined, { "X-CCC-CSRF": "1" });
      if (!res.ok) {
        setAccessToken(null);
        return null;
      }
      const data = (await parse(res)) as TokenOut;
      setAccessToken(data.access_token);
      return data;
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res = await raw(method, path, body);
  if (res.status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/mfa/verify")) {
    const refreshed = await refreshSession().catch(() => null);
    if (refreshed) {
      res = await raw(method, path, body);
    } else {
      onSessionLost?.();
    }
  }
  const data = await parse(res);
  if (!res.ok) {
    const d = (data ?? {}) as { code?: string; detail?: string } & Record<string, unknown>;
    throw new ApiError(res.status, d.code ?? "generic", d.detail ?? res.statusText, d);
  }
  return data as T;
}

export const get = <T,>(p: string) => api<T>("GET", p);
export const post = <T,>(p: string, b?: unknown) => api<T>("POST", p, b ?? {});
export const put = <T,>(p: string, b: unknown) => api<T>("PUT", p, b);
export const patch = <T,>(p: string, b: unknown) => api<T>("PATCH", p, b);
export const del = <T,>(p: string) => api<T>("DELETE", p);
