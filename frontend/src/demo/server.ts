/**
 * DEMO-ONLY in-browser fake API, used when the app is built with VITE_DEMO=1
 * (GitHub Pages preview). It answers the same endpoints as the real FastAPI backend,
 * using fictional data kept in this browser's localStorage. It has no security value:
 * every password is "demo" and any 6-digit MFA code is accepted.
 * The real backend (Argon2id, JWT, audit hash chain in PostgreSQL) is NOT used here.
 */
import type { AuditOut, Me, PermissionOut, RoleOut, TokenOut, UserOut } from "../api/types";
import catalog from "./catalog.json";
import { handleOps, resetOps } from "./ops";
import { DEMO_USERS } from "./users";

const DEMO_PASSWORD = "demo";
const KEY = "ccc-demo-state-v2";
const SESSION_KEY = "ccc-demo-session";

interface DemoUser extends Omit<UserOut, "roles" | "effective_permissions"> {
  role_codes: string[];
}
type DemoRole = Omit<RoleOut, "user_count">;
interface State {
  users: DemoUser[];
  roles: DemoRole[];
  audit: AuditOut[];
  seq: number;
}

const PERMS: PermissionOut[] = catalog.permissions;


const uid = () =>
  "xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx".replace(/x/g, () => Math.floor(Math.random() * 16).toString(16));
const now = () => new Date().toISOString();

function seed(): State {
  const roles: DemoRole[] = catalog.roles.map((r) => ({
    id: uid(),
    code: r.code,
    name_ro: r.name_ro,
    name_en: r.name_en,
    is_system: true,
    permissions: r.permissions,
    version: 1,
  }));
  const users: DemoUser[] = DEMO_USERS.map(([username, full_name, role]) => ({
    id: uid(),
    username,
    full_name,
    email: `${username}@exemplu.test`,
    phone: null,
    language: "ro",
    status: "active",
    mfa_enabled: false,
    must_change_password: false,
    last_login_at: null,
    locked_until: null,
    overrides: [],
    role_codes: [role],
    version: 1,
  }));
  const s: State = { users, roles, audit: [], seq: 0 };
  addAudit(s, null, "system.demo_seeded", "system", null, null, { users: users.length });
  return s;
}

// Storage can be missing or throw (private mode, sandboxed frames): fall back to memory.
const mem = new Map<string, string>();
function store(kind: "local" | "session") {
  return {
    get(k: string): string | null {
      try {
        return (kind === "local" ? localStorage : sessionStorage).getItem(k);
      } catch {
        return mem.get(kind + k) ?? null;
      }
    },
    set(k: string, v: string) {
      mem.set(kind + k, v);
      try {
        (kind === "local" ? localStorage : sessionStorage).setItem(k, v);
      } catch {
        /* memory only */
      }
    },
    del(k: string) {
      mem.delete(kind + k);
      try {
        (kind === "local" ? localStorage : sessionStorage).removeItem(k);
      } catch {
        /* memory only */
      }
    },
  };
}
const ls = store("local");
const ss = store("session");

let state: State = load();
function load(): State {
  try {
    const raw = ls.get(KEY);
    if (raw) return JSON.parse(raw) as State;
  } catch {
    /* ignore */
  }
  const s = seed();
  ls.set(KEY, JSON.stringify(s));
  return s;
}
const save = () => ls.set(KEY, JSON.stringify(state));

export function resetDemo() {
  ls.del(KEY);
  ss.del(SESSION_KEY);
  resetOps(ls);
  state = load();
}

/** Demo role switcher: become another fictional user without typing a password. */
export function demoSwitch(username: string) {
  const u = state.users.find((x) => x.username === username);
  if (u) ss.set(SESSION_KEY, u.id);
}
export function demoCurrentUsername(): string | null {
  return state.users.find((x) => x.id === ss.get(SESSION_KEY))?.username ?? null;
}

function addAudit(
  s: State,
  actor: DemoUser | null,
  action: string,
  entity_type: string,
  entity_id: string | null,
  before: Record<string, unknown> | null,
  after: Record<string, unknown> | null,
) {
  s.seq += 1;
  s.audit.unshift({
    id: s.seq,
    occurred_at: now(),
    actor_user_id: actor?.id ?? null,
    actor_name: actor?.full_name ?? null,
    actor_roles: actor?.role_codes ?? [],
    via: null,
    action,
    entity_type,
    entity_id,
    before,
    after,
    ip: "demo",
    request_id: uid(),
  });
}

function effective(u: DemoUser): string[] {
  const set = new Set<string>();
  for (const c of u.role_codes) state.roles.find((r) => r.code === c)?.permissions.forEach((p) => set.add(p));
  for (const o of u.overrides) if (o.effect === "grant") set.add(o.permission);
  for (const o of u.overrides) if (o.effect === "deny") set.delete(o.permission);
  return [...set].sort();
}
const me = (u: DemoUser): Me => ({
  id: u.id,
  username: u.username,
  full_name: u.full_name,
  language: u.language,
  mfa_enabled: u.mfa_enabled,
  must_change_password: u.must_change_password,
  roles: u.role_codes,
  permissions: effective(u),
});
const userOut = (u: DemoUser): UserOut => {
  const { role_codes, ...rest } = u;
  return {
    ...rest,
    roles: role_codes
      .map((c) => state.roles.find((r) => r.code === c))
      .filter((r): r is DemoRole => !!r)
      .map(({ id, code, name_ro, name_en }) => ({ id, code, name_ro, name_en })),
    effective_permissions: effective(u),
  };
};
const roleOut = (r: DemoRole): RoleOut => ({
  ...r,
  user_count: state.users.filter((u) => u.role_codes.includes(r.code)).length,
});

class Problem extends Error {
  constructor(public status: number, public code: string, public extra: Record<string, unknown> = {}) {
    super(code);
  }
}
const json = (status: number, body: unknown) =>
  new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

function currentUser(headers: Record<string, string>): DemoUser {
  const sid = ss.get(SESSION_KEY);
  const token = headers.Authorization?.replace("Bearer ", "");
  const u = state.users.find((x) => x.id === sid);
  if (!u || !token || token !== `demo.${sid}` || u.status !== "active") throw new Problem(401, "session_revoked");
  return u;
}
function need(u: DemoUser, perm: string) {
  if (!effective(u).includes(perm)) throw new Problem(403, "missing_permission");
}
const findUser = (id: string) => {
  const u = state.users.find((x) => x.id === id);
  if (!u) throw new Problem(404, "not_found");
  return u;
};
function adminsLeft(except?: DemoUser) {
  return state.users.filter(
    (u) => u !== except && u.status === "active" && ["user.manage", "role.manage"].every((p) => effective(u).includes(p)),
  ).length;
}
function checkPassword(p: string) {
  if (p.length < 10) throw new Problem(422, "password_too_short");
  if (!/[a-z]/.test(p) || !/[A-Z]/.test(p) || !/\d/.test(p)) throw new Problem(422, "password_too_weak");
}
const token = (u: DemoUser): TokenOut => {
  ss.set(SESSION_KEY, u.id);
  return { access_token: `demo.${u.id}`, expires_in: 900, mfa_required: false, mfa_token: null, user: me(u) };
};

type Body = Record<string, unknown>;

async function handle(method: string, path: string, body: Body, headers: Record<string, string>, rawBody: unknown): Promise<Response> {
  const [p, qs] = path.split("?");
  const q = new URLSearchParams(qs ?? "");
  const m = (re: RegExp) => p.match(re);

  // ---- auth ----
  if (method === "POST" && p === "/auth/login") {
    const u = state.users.find((x) => x.username === String(body.username).trim().toLowerCase());
    if (!u || body.password !== DEMO_PASSWORD) {
      addAudit(state, null, "auth.login_failed", "user", u?.id ?? null, null, { username: body.username });
      save();
      throw new Problem(401, "invalid_credentials");
    }
    if (u.status !== "active") throw new Problem(403, "account_suspended");
    if (u.mfa_enabled) return json(200, { access_token: null, expires_in: null, mfa_required: true, mfa_token: `mfa.${u.id}`, user: null });
    u.last_login_at = now();
    addAudit(state, u, "auth.login", "user", u.id, null, null);
    save();
    return json(200, token(u));
  }
  if (method === "POST" && p === "/auth/mfa/verify") {
    const u = findUser(String(body.mfa_token).replace("mfa.", ""));
    if (!/^\d{6}$/.test(String(body.code))) throw new Problem(400, "mfa_code_invalid");
    u.last_login_at = now();
    addAudit(state, u, "auth.login", "user", u.id, null, { mfa: true });
    save();
    return json(200, token(u));
  }
  if (method === "POST" && p === "/auth/refresh") {
    const u = state.users.find((x) => x.id === ss.get(SESSION_KEY));
    if (!u || u.status !== "active") return json(401, { code: "session_revoked" });
    return json(200, token(u));
  }

  const actor = currentUser(headers);

  if (method === "POST" && p === "/auth/logout") {
    addAudit(state, actor, "auth.logout", "user", actor.id, null, null);
    save();
    ss.del(SESSION_KEY);
    return json(204, null);
  }
  if (method === "GET" && p === "/auth/me") return json(200, me(actor));
  if (method === "POST" && p === "/auth/language") {
    actor.language = body.language === "en" ? "en" : "ro";
    save();
    return json(200, me(actor));
  }
  if (method === "POST" && p === "/auth/password") {
    if (body.current_password !== DEMO_PASSWORD) throw new Problem(400, "invalid_current_password");
    checkPassword(String(body.new_password));
    actor.must_change_password = false;
    addAudit(state, actor, "auth.password_changed", "user", actor.id, null, null);
    save();
    return json(204, null);
  }
  if (method === "POST" && p === "/auth/mfa/setup") {
    const secret = "DEMODEMODEMODEMODEMODEMODEMODEMO";
    return json(200, {
      secret,
      otpauth_uri: `otpauth://totp/Company%20Control%20Chiajna%20DEMO:${actor.username}?secret=${secret}&issuer=CCC%20DEMO`,
    });
  }
  if (method === "POST" && p === "/auth/mfa/enable") {
    if (!/^\d{6}$/.test(String(body.code))) throw new Problem(400, "mfa_code_invalid");
    actor.mfa_enabled = true;
    addAudit(state, actor, "auth.mfa_enabled", "user", actor.id, null, null);
    save();
    return json(200, me(actor));
  }
  if (method === "POST" && p === "/auth/mfa/disable") {
    if (body.password !== DEMO_PASSWORD) throw new Problem(400, "invalid_current_password");
    actor.mfa_enabled = false;
    addAudit(state, actor, "auth.mfa_disabled", "user", actor.id, null, null);
    save();
    return json(200, me(actor));
  }

  // ---- catalog ----
  if (method === "GET" && p === "/permissions") return json(200, PERMS);
  if (method === "GET" && p === "/roles") return json(200, state.roles.map(roleOut));
  if (method === "POST" && p === "/roles") {
    need(actor, "role.manage");
    const code = String(body.code ?? "").trim();
    if (!/^[a-z][a-z0-9_]{1,40}$/.test(code)) throw new Problem(422, "validation_error");
    if (state.roles.some((r) => r.code === code)) throw new Problem(409, "role_code_taken");
    const r: DemoRole = { id: uid(), code, name_ro: String(body.name_ro), name_en: String(body.name_en), is_system: false, permissions: [], version: 1 };
    state.roles.push(r);
    addAudit(state, actor, "role.created", "role", r.id, null, { code });
    save();
    return json(201, roleOut(r));
  }
  let mm = m(/^\/roles\/([^/]+)$/);
  if (mm) {
    need(actor, "role.manage");
    const r = state.roles.find((x) => x.id === mm![1]);
    if (!r) throw new Problem(404, "not_found");
    if (method === "PATCH") {
      if (body.version !== r.version) throw new Problem(409, "version_conflict");
      const before = { permissions: r.permissions };
      const old = r.permissions;
      r.permissions = [...(body.permissions as string[])].sort();
      if (adminsLeft() === 0) {
        r.permissions = old;
        throw new Problem(409, "last_admin");
      }
      r.version += 1;
      addAudit(state, actor, "role.permissions_changed", "role", r.id, before, { permissions: r.permissions });
      save();
      return json(200, roleOut(r));
    }
    if (method === "DELETE") {
      if (r.is_system) throw new Problem(409, "system_role");
      if (state.users.some((u) => u.role_codes.includes(r.code))) throw new Problem(409, "role_in_use");
      state.roles = state.roles.filter((x) => x !== r);
      addAudit(state, actor, "role.deleted", "role", r.id, { code: r.code }, null);
      save();
      return json(204, null);
    }
  }

  // ---- users ----
  if (method === "GET" && p === "/users") {
    need(actor, "user.read");
    const s = (q.get("q") ?? "").toLowerCase();
    return json(
      200,
      state.users.filter((u) => !s || u.username.includes(s) || u.full_name.toLowerCase().includes(s)).map(userOut),
    );
  }
  if (method === "POST" && p === "/users") {
    need(actor, "user.manage");
    const username = String(body.username ?? "").trim().toLowerCase();
    if (!/^[a-z0-9._-]{3,64}$/.test(username) || !String(body.full_name ?? "").trim()) throw new Problem(422, "validation_error");
    if (state.users.some((u) => u.username === username)) throw new Problem(409, "username_taken");
    checkPassword(String(body.temporary_password ?? ""));
    const u: DemoUser = {
      id: uid(),
      username,
      full_name: String(body.full_name),
      email: (body.email as string) ?? null,
      phone: (body.phone as string) ?? null,
      language: body.language === "en" ? "en" : "ro",
      status: "active",
      mfa_enabled: false,
      must_change_password: true,
      last_login_at: null,
      locked_until: null,
      overrides: [],
      role_codes: (body.role_codes as string[]) ?? [],
      version: 1,
    };
    state.users.push(u);
    addAudit(state, actor, "user.created", "user", u.id, null, { username, roles: u.role_codes });
    save();
    return json(201, userOut(u));
  }
  mm = m(/^\/users\/([^/]+)(?:\/([a-z-]+))?$/);
  if (mm) {
    const u = findUser(mm[1]);
    const sub = mm[2];
    if (method === "GET" && !sub) {
      need(actor, "user.read");
      return json(200, userOut(u));
    }
    if (sub === "roles" || sub === "overrides") need(actor, "role.manage");
    else need(actor, "user.manage");
    const before = userOut(u);
    let action: string;
    if (method === "PATCH" && !sub) {
      if (body.version !== u.version) throw new Problem(409, "version_conflict");
      for (const k of ["full_name", "email", "phone", "language"] as const) if (k in body) (u as unknown as Body)[k] = body[k];
      action = "user.updated";
    } else if (method === "PUT" && sub === "roles") {
      const old = u.role_codes;
      u.role_codes = body.role_codes as string[];
      if (adminsLeft() === 0) {
        u.role_codes = old;
        throw new Problem(409, "last_admin");
      }
      action = "user.roles_changed";
    } else if (method === "PUT" && sub === "overrides") {
      const old = u.overrides;
      u.overrides = body.overrides as DemoUser["overrides"];
      if (adminsLeft() === 0) {
        u.overrides = old;
        throw new Problem(409, "last_admin");
      }
      action = "user.overrides_changed";
    } else if (method === "POST" && sub === "reset-password") {
      checkPassword(String(body.temporary_password ?? ""));
      u.must_change_password = true;
      action = "user.password_reset";
    } else if (method === "POST" && sub === "suspend") {
      if (u.id === actor.id) throw new Problem(409, "cannot_suspend_self");
      if (adminsLeft(u) === 0) throw new Problem(409, "last_admin");
      u.status = "suspended";
      action = "user.suspended";
    } else if (method === "POST" && sub === "reactivate") {
      u.status = "active";
      action = "user.reactivated";
    } else throw new Problem(404, "not_found");
    u.version += 1;
    const after = userOut(u);
    addAudit(
      state,
      actor,
      action,
      "user",
      u.id,
      { roles: before.roles.map((r) => r.code), status: before.status, overrides: before.overrides },
      { roles: after.roles.map((r) => r.code), status: after.status, overrides: after.overrides },
    );
    save();
    return json(200, after);
  }

  // ---- audit ----
  if (method === "GET" && p === "/audit") {
    need(actor, "audit.read");
    const action = q.get("action") ?? "";
    const before = Number(q.get("before_id") ?? Infinity);
    const limit = Number(q.get("limit") ?? 50);
    const items = state.audit.filter((e) => e.id < before && (!action || e.action.includes(action))).slice(0, limit);
    return json(200, { items, next_before_id: items.length === limit ? items[items.length - 1].id : null });
  }
  if (method === "GET" && p === "/audit/verify") {
    need(actor, "audit.read");
    return json(200, { ok: true, first_broken_id: null });
  }
  const ops = await handleOps(method, p, q, rawBody, headers, {
    actor: { id: actor.id, full_name: actor.full_name, roles: actor.role_codes, perms: effective(actor) },
    users: state.users.filter((u) => u.status === "active").map((u) => ({ id: u.id, full_name: u.full_name, roles: u.role_codes, perms: effective(u) })),
    audit: (action, entityType, entityId, before, after) => addAudit(state, actor, action, entityType, entityId, before, after),
    problem: (status, code) => new Problem(status, code),
    json,
    store: ls,
  });
  if (ops) {
    save();
    return ops;
  }
  throw new Problem(404, "not_found");
}

export async function demoFetch(method: string, path: string, body: unknown, headers: Record<string, string>): Promise<Response> {
  await new Promise((r) => setTimeout(r, 120)); // feel like a network call
  try {
    return await handle(method, path, (body instanceof FormData ? {} : (body ?? {})) as Body, headers, body);
  } catch (e) {
    if (e instanceof Problem) return json(e.status, { code: e.code, detail: e.code, ...e.extra });
    console.error("demo api", e); // details stay in the console, never in the response body
    return json(500, { code: "generic", detail: "generic" });
  }
}
