/**
 * DEMO-ONLY fake of the Phase 4 API (gate, personal cars, property removals, guard shifts).
 * Mirrors backend/app/operations/{gate,removals,shifts}.py and app/jobs.py with fictional data.
 */
import type {
  AttachmentOut, CoverageOut, GapOut, IncidentRef, RemovalAction, RemovalOut, ShiftOut, VehicleExceptionOut, VisitOut,
} from "../api/types";

type Ref = { id: string; name: string } | null;
interface Visitor { id: string; full_name: string; company: string | null; id_document_last4: string | null; created_at: string; anonymized_at: string | null }
interface Visit {
  id: string; code: string; kind?: "visitor" | "employee" | "truck"; employee_user_id?: string | null; seal_in?: string | null; seal_out?: string | null;
  visitor_id: string | null; vehicle_registration: string | null; purpose: string; host_user_id: string | null;
  entry_at: string; entry_client_at: string | null; entry_guard_id: string; exit_at: string | null; exit_client_at: string | null;
  exit_guard_id: string | null; authorization_status: VisitOut["authorization_status"]; authorized_by: string | null; authorized_at: string | null;
  notes: string | null; version: number;
}
interface Vae {
  id: string; employee_user_id: string; vehicle_registration: string; reason: string; valid_from: string; valid_to: string;
  status: VehicleExceptionOut["status"]; requested_by: string; requested_at: string; approved_by: string | null; approved_at: string | null; decision_comment: string | null;
}
interface Removal {
  id: string; code: string; requested_by: string; reason: string; destination: string | null; status: RemovalOut["status"];
  created_at: string; submitted_at: string | null; approved_by: string | null; approved_at: string | null; decision_comment: string | null;
  gate_checked_by: string | null; gate_checked_at: string | null; gate_notes: string | null;
  items: { id: string; description: string; quantity: string; unit: string }[]; version: number;
}
interface Shift {
  id: string; post_id: string; planned_user_id: string; planned_start: string; planned_end: string; actual_user_id: string | null;
  actual_start: string | null; actual_end: string | null; status: ShiftOut["status"]; handover_from_shift_id: string | null;
  handover_notes: string | null; version: number;
  logs: { id: number; kind: string; text: string; user_id: string; logged_at: string; client_logged_at: string | null }[];
}
export interface SecState {
  visitors: Visitor[]; visits: Visit[]; vaes: Vae[]; removals: Removal[]; posts: { id: string; name: string; active: boolean }[]; shifts: Shift[]; logSeq: number;
}

export interface SecEnv {
  method: string; p: string; q: URLSearchParams; b: Record<string, unknown>; headers: Record<string, string>;
  me: { id: string; roles: string[] }; has: (perm: string) => boolean; need: (...perms: string[]) => void;
  name: (id: string | null) => Ref; online: () => void; notSelf: (code: string, ...ids: (string | null)[]) => void;
  problem: (status: number, code: string) => Error; json: (status: number, body: unknown) => Response; save: () => void;
  uid: () => string; code: (prefix: string) => string; audit: (action: string, type: string, id: string | null, before: Record<string, unknown> | null, after: Record<string, unknown> | null) => void;
  users: { id: string; full_name: string; roles: string[]; perms: string[] }[];
  vehicles: { registration: string; kind: string; active: boolean }[];
  attachments: Omit<AttachmentOut, "uploaded_by_name">[]; attOut: (a: never) => AttachmentOut;
  raise: (o: { category: string; description: string; source_type: string; source_id: string; responsible: string | null; system: boolean }) => void;
  incidentsFor: (type: string, id: string) => IncidentRef[];
  sec: SecState;
}

const H = 3600_000;
const iso = (ms: number) => new Date(ms).toISOString();
const t = (s: string) => new Date(s).getTime();
const regNorm = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, "");
const localDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const PURPOSES = ["delivery", "meeting", "service", "inspection", "interview", "other"];
const NO_AUTH = ["delivery"];
const RETENTION_DAYS = 90, MISSED_MIN = 15, EARLY_MIN = 30;

export function seedSecurity(users: SecEnv["users"], uid: () => string): SecState {
  const by = (u: string) => users.find((x) => x.roles.includes(u))?.id as string;
  const guards = users.filter((x) => x.roles.includes("security_guard")).map((x) => x.id);
  const [g1, g2] = [guards[0], guards[1] ?? guards[0]];
  const post = { id: uid(), name: "Poarta principală", active: true };
  const sec: SecState = { visitors: [], visits: [], vaes: [], removals: [], posts: [post], shifts: [], logSeq: 0 };
  const nowMs = Math.floor(Date.now() / 60000) * 60000;
  const first = Math.ceil((nowMs + 60000) / (30 * 60000)) * 30 * 60000; // next half hour: can be started right away
  for (let d = -3; d < 6; d++) {
    for (const [half, g] of [[0, g1], [1, g2]] as const) {
      if (d >= 3 && half === 1) continue; // deliberate gap: nobody planned
      const s = first + d * 24 * H + half * 12 * H;
      const sh: Shift = { id: uid(), post_id: post.id, planned_user_id: g, planned_start: iso(s), planned_end: iso(s + 12 * H), actual_user_id: null,
        actual_start: null, actual_end: null, status: "planned", handover_from_shift_id: null, handover_notes: null, version: 1, logs: [] };
      if (s < nowMs) {
        const end = Math.min(s + 12 * H, nowMs);
        Object.assign(sh, { status: "completed", actual_user_id: g, actual_start: iso(s + (d === -2 ? 40 : 5) * 60000), actual_end: iso(end),
          handover_notes: end === nowMs ? "Poarta 2 se închide greu; cheia de rezervă e la recepție (demo)." : "Fără evenimente deosebite (demo)." });
      }
      sec.shifts.push(sh);
    }
  }
  const v: Visitor = { id: uid(), full_name: "Mihai Vizitator", company: "Service Fictiv SRL", id_document_last4: null, created_at: iso(nowMs), anonymized_at: null };
  sec.visitors.push(v);
  sec.visits.push({ id: uid(), code: "VIZ-DEMO-0001", visitor_id: v.id, vehicle_registration: null, purpose: "meeting", host_user_id: by("receptionist"),
    entry_at: iso(nowMs - 3 * 60000), entry_client_at: null, entry_guard_id: g1, exit_at: null, exit_client_at: null, exit_guard_id: null,
    authorization_status: "pending", authorized_by: null, authorized_at: null, notes: null, version: 1 });
  sec.vaes.push({ id: uid(), employee_user_id: by("driver"), vehicle_registration: "B123DEM", reason: "Mașină personală, tura de noapte (demo).",
    valid_from: localDay(new Date(nowMs - 10 * 24 * H)), valid_to: localDay(new Date(nowMs + 80 * 24 * H)), status: "approved",
    requested_by: by("driver"), requested_at: iso(nowMs), approved_by: by("management_approver"), approved_at: iso(nowMs), decision_comment: null });
  return sec;
}

/** What the worker does every 5 minutes on the server; here it runs before each request. */
export function tick(e: SecEnv) {
  const nowMs = Date.now();
  let changed = false;
  for (const sh of e.sec.shifts) {
    if (sh.status === "planned" && t(sh.planned_start) <= nowMs - MISSED_MIN * 60000) {
      sh.status = "missed";
      sh.version += 1;
      const post = e.sec.posts.find((x) => x.id === sh.post_id);
      const when = new Date(sh.planned_start).toLocaleString("ro-RO", { dateStyle: "short", timeStyle: "short" });
      e.raise({ category: "missing_shift", description: `Tura de la ${post?.name} planificată la ${when} (${e.name(sh.planned_user_id)?.name}) nu a început.`,
        source_type: "shift", source_id: sh.id, responsible: sh.planned_user_id, system: true });
      changed = true;
    }
  }
  const cutoff = nowMs - RETENTION_DAYS * 24 * H;
  for (const v of e.sec.visitors) {
    if (v.anonymized_at || t(v.created_at) > cutoff) continue;
    const visits = e.sec.visits.filter((x) => x.visitor_id === v.id);
    if (visits.some((x) => !x.exit_at || t(x.exit_at) > cutoff)) continue;
    Object.assign(v, { full_name: "Vizitator anonimizat", company: null, id_document_last4: null, anonymized_at: iso(nowMs) });
    visits.forEach((x) => Object.assign(x, { vehicle_registration: null, notes: null }));
    changed = true;
  }
  if (changed) e.save();
}

export function canSeeRemoval(e: SecEnv, id: string) {
  const r = e.sec.removals.find((x) => x.id === id);
  return !!r && (e.has("removal.read") || e.has("removal.approve") || r.requested_by === e.me.id);
}

export function sourceCode(sec: SecState, type: string | null, id: string | null): string | null {
  if (type === "visit") return sec.visits.find((x) => x.id === id)?.code ?? null;
  if (type === "removal") return sec.removals.find((x) => x.id === id)?.code ?? null;
  if (type === "shift") {
    const sh = sec.shifts.find((x) => x.id === id);
    return sec.posts.find((x) => x.id === sh?.post_id)?.name ?? null;
  }
  return null;
}

/** Validates the source of an incident reported by hand; returns the person responsible. */
export function incidentSource(e: SecEnv, type: string, id: string): string | null {
  if (type === "visit") {
    const v = e.sec.visits.find((x) => x.id === id);
    if (!v || !(e.has("visitor.read") || e.has("visitor.register") || v.host_user_id === e.me.id)) throw e.problem(404, "not_found");
    return v.host_user_id;
  }
  if (type === "removal") {
    if (!canSeeRemoval(e, id)) throw e.problem(404, "not_found");
    return e.sec.removals.find((x) => x.id === id)!.requested_by;
  }
  const sh = e.sec.shifts.find((x) => x.id === id);
  if (!sh || !(e.has("shift.read") || e.has("shift.start_end"))) throw e.problem(404, "not_found");
  return sh.planned_user_id;
}

export function handleSecurity(e: SecEnv): Response | null {
  const { method, p, q, b, me, has, need, name, json, sec } = e;
  const nowMs = Date.now();
  const nowIso = iso(nowMs);
  const done = (status: number, body: unknown) => { e.save(); return json(status, body); };
  let m: RegExpMatchArray | null;

  // ---------------- gate
  const visitorOut = (id: string, last: string | null = null) => {
    const v = sec.visitors.find((x) => x.id === id)!;
    return { id: v.id, full_name: v.full_name, company: v.company, id_document_last4: v.id_document_last4, last_visit_at: last, anonymized: !!v.anonymized_at };
  };
  const visitOut = (v: Visit): VisitOut => ({
    ...v, kind: v.kind ?? "visitor", seal_in: v.seal_in ?? null, seal_out: v.seal_out ?? null,
    visitor: v.visitor_id ? visitorOut(v.visitor_id) : null, employee: v.employee_user_id ? name(v.employee_user_id) : null,
    name: v.visitor_id ? visitorOut(v.visitor_id).full_name : v.employee_user_id ? name(v.employee_user_id)!.name : (v.vehicle_registration ?? "?"),
    photos: e.attachments.filter((a) => a.entity_type === "visit" && a.entity_id === v.id).map((a) => e.attOut(a as never)),
    can_view_id: has("visitor.read_id"), host: name(v.host_user_id), entry_guard: name(v.entry_guard_id)!, exit_guard: name(v.exit_guard_id),
    authorized_by: name(v.authorized_by),
    can_authorize: v.authorization_status === "pending" && !v.exit_at && has("visitor.authorize") && me.id !== v.entry_guard_id,
    can_exit: !v.exit_at && has("visitor.register"), incidents: e.incidentsFor("visit", v.id),
  });
  const gateReader = () => has("visitor.read") || has("visitor.register");
  const getVisit = (id: string) => {
    const v = sec.visits.find((x) => x.id === id);
    if (!v || !(gateReader() || (has("visitor.authorize") && v.host_user_id === me.id))) throw e.problem(404, "not_found");
    return v;
  };
  if (method === "GET" && p === "/visit-options") {
    need("visitor.register");
    return json(200, { hosts: e.users.map((u) => ({ id: u.id, name: u.full_name })).sort((a, c) => a.name.localeCompare(c.name)), purposes: PURPOSES, purposes_without_authorization: NO_AUTH });
  }
  if (method === "GET" && p === "/visitors") {
    need("visitor.register");
    const s = (q.get("q") ?? "").trim().toLowerCase();
    if (s.length < 2) throw e.problem(422, "validation_error");
    const last = (id: string) => sec.visits.filter((x) => x.visitor_id === id).map((x) => x.entry_at).sort().pop() ?? null;
    return json(200, sec.visitors.filter((v) => !v.anonymized_at && (v.full_name.toLowerCase().includes(s) || (v.company ?? "").toLowerCase().includes(s)))
      .map((v) => visitorOut(v.id, last(v.id))).sort((a, c) => (c.last_visit_at ?? "").localeCompare(a.last_visit_at ?? "")).slice(0, 10));
  }
  if (method === "GET" && p === "/visits") {
    const scope = q.get("scope") ?? "inside";
    let list: Visit[];
    if (scope === "pending") {
      need("visitor.authorize");
      list = sec.visits.filter((v) => v.authorization_status === "pending" && !v.exit_at && (gateReader() || v.host_user_id === me.id));
    } else {
      if (!gateReader()) throw e.problem(403, "missing_permission");
      const start = new Date(); start.setHours(0, 0, 0, 0);
      list = scope === "inside" ? sec.visits.filter((v) => !v.exit_at)
        : scope === "today" ? sec.visits.filter((v) => t(v.entry_at) >= start.getTime()).reverse() : [...sec.visits].reverse();
    }
    return json(200, list.map(visitOut));
  }
  if (method === "GET" && (m = p.match(/^\/visits\/([^/]+)$/))) return json(200, visitOut(getVisit(m[1])));
  if (method === "POST" && p === "/visits" && (b.kind === "employee" || b.kind === "truck")) {
    need("visitor.register");
    const reg = regNorm(String(b.vehicle_registration ?? ""));
    if (reg.length < 4 || (b.kind === "employee" && !b.employee_user_id)) throw e.problem(422, "validation_error");
    const v: Visit = { id: e.uid(), code: e.code("VIZ"), kind: b.kind, employee_user_id: (b.employee_user_id as string) || null,
      seal_in: b.kind === "truck" ? String(b.seal_number ?? "").trim().toUpperCase() || null : null, visitor_id: null, vehicle_registration: reg,
      purpose: b.kind === "truck" ? "delivery" : "other", host_user_id: null, entry_at: nowIso, entry_client_at: (b.client_at as string) ?? null, entry_guard_id: me.id,
      exit_at: null, exit_client_at: null, exit_guard_id: null, authorization_status: "not_required", authorized_by: null, authorized_at: null, notes: null, version: 1 };
    sec.visits.push(v);
    e.audit("visit.entry", "visit", v.id, null, { kind: b.kind });
    return done(201, visitOut(v));
  }
  if (method === "POST" && p === "/visits") {
    need("visitor.register");
    let visitorId = b.visitor_id as string | undefined;
    if (visitorId) {
      const v = sec.visitors.find((x) => x.id === visitorId);
      if (!v || v.anonymized_at) throw e.problem(404, "not_found");
    } else {
      const n = String(b.full_name ?? "").trim();
      if (n.length < 3) throw e.problem(422, "validation_error");
      visitorId = e.uid();
      sec.visitors.push({ id: visitorId, full_name: n, company: (b.company as string) || null, id_document_last4: (b.id_document_last4 as string) || null, created_at: nowIso, anonymized_at: null });
    }
    const purpose = String(b.purpose);
    const needsAuth = !NO_AUTH.includes(purpose);
    if (needsAuth && !b.host_user_id) throw e.problem(422, "host_required");
    const v: Visit = { id: e.uid(), code: e.code("VIZ"), visitor_id: visitorId, vehicle_registration: b.vehicle_registration ? regNorm(String(b.vehicle_registration)) : null,
      purpose, host_user_id: (b.host_user_id as string) || null, entry_at: nowIso, entry_client_at: (b.client_at as string) ?? null, entry_guard_id: me.id,
      exit_at: null, exit_client_at: null, exit_guard_id: null, authorization_status: needsAuth ? "pending" : "not_required", authorized_by: null, authorized_at: null,
      notes: (b.notes as string) || null, version: 1 };
    sec.visits.push(v);
    e.audit("visit.entry", "visit", v.id, null, { purpose, authorization: v.authorization_status });
    return done(201, visitOut(v));
  }
  if (method === "POST" && (m = p.match(/^\/visits\/([^/]+)\/exit$/))) {
    need("visitor.register");
    const v = getVisit(m[1]);
    if (v.exit_at) throw e.problem(409, "already_exited");
    Object.assign(v, { exit_at: nowIso, exit_client_at: (b.client_at as string) ?? null, exit_guard_id: me.id, version: v.version + 1 });
    if (v.kind === "truck") v.seal_out = String(b.seal_number ?? "").trim().toUpperCase() || null;
    e.audit("visit.exit", "visit", v.id, null, null);
    return done(200, visitOut(v));
  }
  if (method === "POST" && (m = p.match(/^\/visits\/([^/]+)\/authorization$/))) {
    need("visitor.authorize");
    e.online();
    const v = getVisit(m[1]);
    if (v.authorization_status !== "pending" || v.exit_at) throw e.problem(409, "invalid_status");
    e.notSelf("self_approval", v.entry_guard_id);
    Object.assign(v, { authorization_status: b.decision, authorized_by: me.id, authorized_at: nowIso, version: v.version + 1 });
    e.audit(`visit.${b.decision}`, "visit", v.id, null, { authorization: b.decision });
    return done(200, visitOut(v));
  }
  const vaeOut = (x: Vae): VehicleExceptionOut => ({
    ...x, employee: name(x.employee_user_id)!, requested_by: name(x.requested_by)!, approved_by: name(x.approved_by),
    can_decide: has("vehicle_exception.approve") && ![x.requested_by, x.employee_user_id].includes(me.id) && ["pending", "approved"].includes(x.status),
  });
  if (method === "GET" && p === "/gate/vehicle-check") {
    need("visitor.register");
    const reg = regNorm(q.get("registration") ?? "");
    const today = localDay(new Date());
    const company = e.vehicles.find((v) => v.registration === reg && v.active);
    if (company) return json(200, { registration: reg, result: "company_vehicle", detail: company.kind, valid_to: null });
    const ex = sec.vaes.find((x) => x.vehicle_registration === reg && x.status === "approved" && x.valid_from <= today && x.valid_to >= today);
    if (ex) return json(200, { registration: reg, result: "exception", detail: name(ex.employee_user_id)?.name ?? null, valid_to: ex.valid_to });
    return json(200, { registration: reg, result: "none", detail: null, valid_to: null });
  }
  if (method === "GET" && p === "/vehicle-exceptions") {
    const all = has("vehicle_exception.approve") || has("visitor.read");
    return json(200, [...sec.vaes].reverse().filter((x) => all || [x.employee_user_id, x.requested_by].includes(me.id)).map(vaeOut));
  }
  if (method === "POST" && p === "/vehicle-exceptions") {
    if (String(b.valid_to) < String(b.valid_from) || String(b.reason ?? "").trim().length < 5) throw e.problem(422, "validation_error");
    const x: Vae = { id: e.uid(), employee_user_id: me.id, vehicle_registration: regNorm(String(b.vehicle_registration)), reason: String(b.reason),
      valid_from: String(b.valid_from), valid_to: String(b.valid_to), status: "pending", requested_by: me.id, requested_at: nowIso, approved_by: null, approved_at: null, decision_comment: null };
    sec.vaes.push(x);
    e.audit("vehicle_exception.requested", "vehicle_exception", x.id, null, { registration: x.vehicle_registration });
    return done(201, vaeOut(x));
  }
  if (method === "POST" && (m = p.match(/^\/vehicle-exceptions\/([^/]+)\/decision$/))) {
    need("vehicle_exception.approve");
    e.online();
    const x = sec.vaes.find((y) => y.id === m![1]);
    if (!x) throw e.problem(404, "not_found");
    const allowed: Record<string, string[]> = { pending: ["approved", "rejected"], approved: ["revoked"] };
    if (!(allowed[x.status] ?? []).includes(String(b.decision))) throw e.problem(409, "invalid_status");
    e.notSelf("self_approval", x.requested_by, x.employee_user_id);
    Object.assign(x, { status: b.decision, decision_comment: (b.comment as string) ?? null }, b.decision === "approved" ? { approved_by: me.id, approved_at: nowIso } : {});
    e.audit(`vehicle_exception.${b.decision}`, "vehicle_exception", x.id, null, { status: x.status });
    return done(200, vaeOut(x));
  }

  // ---------------- property removals
  const actions = (r: Removal): RemovalAction[] => {
    const mine = r.requested_by === me.id;
    const a: RemovalAction[] = [];
    if (r.status === "draft" && mine) a.push("edit", "submit", "cancel");
    if (r.status === "pending_approval") { if (mine) a.push("cancel"); else if (has("removal.approve")) a.push("decide"); }
    if (r.status === "approved" && has("removal.gate_check") && !mine) a.push("gate_check");
    return a;
  };
  const removalOut = (r: Removal): RemovalOut => ({
    ...r, requested_by: name(r.requested_by)!, approved_by: name(r.approved_by), gate_checked_by: name(r.gate_checked_by),
    attachments: e.attachments.filter((a) => a.entity_type === "removal" && a.entity_id === r.id).map((a) => e.attOut(a as never)),
    incidents: e.incidentsFor("removal", r.id), actions: actions(r),
  });
  const getR = (id: string) => {
    if (!canSeeRemoval(e, id)) throw e.problem(404, "not_found");
    return sec.removals.find((x) => x.id === id)!;
  };
  const ver = (r: Removal) => { if (b.version !== undefined && b.version !== r.version) throw e.problem(409, "version_conflict"); };
  if (method === "GET" && p === "/removals") {
    if (!["removal.read", "removal.request", "removal.approve"].some(has)) throw e.problem(403, "missing_permission");
    const scope = q.get("scope") ?? "all";
    const wide = has("removal.read") || has("removal.approve");
    let list = [...sec.removals].reverse();
    if (scope === "mine" || !wide) list = list.filter((r) => r.requested_by === me.id);
    if (scope === "pending") list = list.filter((r) => r.status === "pending_approval");
    else if (scope === "gate") list = list.filter((r) => r.status === "approved");
    else if (scope === "all") list = list.filter((r) => r.status !== "draft" || r.requested_by === me.id);
    return json(200, list.map(removalOut));
  }
  if (method === "POST" && p === "/removals") {
    need("removal.request");
    const items = (b.items as { description: string; quantity: string; unit: string }[]) ?? [];
    if (String(b.reason ?? "").trim().length < 5 || !items.length) throw e.problem(422, "validation_error");
    const r: Removal = { id: e.uid(), code: e.code("IEB"), requested_by: me.id, reason: String(b.reason), destination: (b.destination as string) || null,
      status: "draft", created_at: nowIso, submitted_at: null, approved_by: null, approved_at: null, decision_comment: null,
      gate_checked_by: null, gate_checked_at: null, gate_notes: null, items: items.map((i) => ({ ...i, id: e.uid(), quantity: String(i.quantity) })), version: 1 };
    sec.removals.push(r);
    e.audit("removal.created", "removal", r.id, null, { items: items.length });
    return done(201, removalOut(r));
  }
  if ((m = p.match(/^\/removals\/([^/]+)(?:\/(submit|cancel|decision|gate-check))?$/))) {
    const r = getR(m[1]);
    const act = m[2];
    if (method === "GET" && !act) return json(200, removalOut(r));
    if (method !== "POST") return null;
    ver(r);
    if (act === "submit") {
      if (!actions(r).includes("submit")) throw e.problem(409, "invalid_status");
      if (!e.attachments.some((a) => a.entity_type === "removal" && a.entity_id === r.id && a.purpose === "removal_before")) throw e.problem(422, "photo_required");
      Object.assign(r, { status: "pending_approval", submitted_at: nowIso });
    } else if (act === "cancel") {
      if (!actions(r).includes("cancel")) throw e.problem(409, "invalid_status");
      r.status = "cancelled";
    } else if (act === "decision") {
      need("removal.approve");
      e.online();
      if (r.status !== "pending_approval") throw e.problem(409, "invalid_status");
      e.notSelf("self_approval", r.requested_by);
      if (b.decision === "rejected" && !String(b.comment ?? "").trim()) throw e.problem(422, "comment_required");
      Object.assign(r, { status: b.decision, decision_comment: (b.comment as string) ?? null }, b.decision === "approved" ? { approved_by: me.id, approved_at: nowIso } : {});
    } else {
      need("removal.gate_check");
      e.online();
      if (r.status !== "approved") throw e.problem(409, "not_approved");
      e.notSelf("self_approval", r.requested_by);
      const ph = e.attachments.find((a) => a.id === b.gate_photo_id);
      if (!ph || ph.entity_id !== r.id || ph.purpose !== "removal_gate") throw e.problem(422, "photo_required");
      r.gate_notes = (b.notes as string) ?? null;
      if (b.matches) Object.assign(r, { status: "completed", gate_checked_by: me.id, gate_checked_at: nowIso });
      else e.raise({ category: "unapproved_removal", description: `${r.code}: ${b.notes}`, source_type: "removal", source_id: r.id, responsible: r.requested_by, system: false });
    }
    r.version += 1;
    e.audit(`removal.${act}`, "removal", r.id, null, { status: r.status });
    return done(200, removalOut(r));
  }

  // ---------------- shifts
  const postOut = (id: string) => sec.posts.find((x) => x.id === id)!;
  const previous = (sh: Shift) => sec.shifts.filter((x) => x.post_id === sh.post_id && x.id !== sh.id && x.status === "completed" && x.actual_end && t(x.actual_end) <= (sh.actual_start ? t(sh.actual_start) : nowMs))
    .sort((a, c) => t(c.actual_end!) - t(a.actual_end!))[0];
  const canStart = (sh: Shift) => ["planned", "missed"].includes(sh.status) && has("shift.start_end") && sh.planned_user_id === me.id
    && t(sh.planned_start) - EARLY_MIN * 60000 <= nowMs && nowMs < t(sh.planned_end);
  const shiftOut = (sh: Shift, full = false): ShiftOut => {
    const mine = sh.actual_user_id === me.id;
    const prev = full ? (sh.handover_from_shift_id ? sec.shifts.find((x) => x.id === sh.handover_from_shift_id) : ["planned", "missed"].includes(sh.status) ? previous(sh) : undefined) : undefined;
    return {
      ...sh, post: postOut(sh.post_id), planned_user: name(sh.planned_user_id)!, actual_user: name(sh.actual_user_id),
      previous_handover: prev?.handover_notes ?? null, previous_guard: prev ? name(prev.actual_user_id) : null,
      logs: full ? sh.logs.map((l) => ({ ...l, user: name(l.user_id)! })) : [], incidents: e.incidentsFor("shift", sh.id),
      can_start: canStart(sh), can_end: sh.status === "active" && mine, can_log: sh.status === "active" && mine && has("security_log.write"),
      can_cancel: sh.status === "planned" && has("shift.manage"),
    };
  };
  const getS = (id: string) => {
    const sh = sec.shifts.find((x) => x.id === id);
    if (!sh) throw e.problem(404, "not_found");
    return sh;
  };
  const range = () => {
    const start = q.get("start") ? t(q.get("start") as string) : new Date().setHours(0, 0, 0, 0);
    return [start, start + Number(q.get("days") ?? 7) * 24 * H];
  };
  if (method === "GET" && p === "/security-posts") { need("shift.read"); return json(200, sec.posts); }
  if (method === "GET" && p === "/shift-options") {
    need("shift.manage");
    return json(200, { posts: sec.posts, guards: e.users.filter((u) => u.perms.includes("shift.start_end")).map((u) => ({ id: u.id, name: u.full_name })) });
  }
  if (method === "GET" && p === "/shifts/current") {
    need("shift.start_end");
    const active = sec.shifts.find((x) => x.actual_user_id === me.id && x.status === "active");
    if (active) return json(200, shiftOut(active, true));
    const nxt = sec.shifts.filter((x) => x.planned_user_id === me.id && ["planned", "missed"].includes(x.status) && t(x.planned_end) > nowMs && t(x.planned_start) < nowMs + 24 * H)
      .sort((a, c) => t(a.planned_start) - t(c.planned_start))[0];
    return json(200, nxt ? shiftOut(nxt, true) : null);
  }
  if (method === "GET" && p === "/shifts/coverage") {
    need("shift.read");
    const [s, en] = range();
    return json(200, coverage(sec, s, en, nowMs));
  }
  if (method === "GET" && p === "/shifts") {
    need("shift.read");
    const [s, en] = range();
    return json(200, sec.shifts.filter((x) => t(x.planned_end) > s && t(x.planned_start) < en).sort((a, c) => t(a.planned_start) - t(c.planned_start)).map((x) => shiftOut(x)));
  }
  if (method === "POST" && p === "/shifts") {
    need("shift.manage");
    const [s, en] = [t(String(b.planned_start)), t(String(b.planned_end))];
    if (!(en > s) || en - s > 16 * H) throw e.problem(422, "validation_error");
    if (!e.users.some((u) => u.id === b.planned_user_id && u.perms.includes("shift.start_end"))) throw e.problem(422, "not_a_guard");
    if (sec.shifts.some((x) => x.status !== "cancelled" && t(x.planned_start) < en && t(x.planned_end) > s && (x.post_id === b.post_id || x.planned_user_id === b.planned_user_id))) throw e.problem(409, "shift_overlap");
    const sh: Shift = { id: e.uid(), post_id: String(b.post_id), planned_user_id: String(b.planned_user_id), planned_start: iso(s), planned_end: iso(en), actual_user_id: null,
      actual_start: null, actual_end: null, status: "planned", handover_from_shift_id: null, handover_notes: null, version: 1, logs: [] };
    sec.shifts.push(sh);
    e.audit("shift.planned", "shift", sh.id, null, { guard: sh.planned_user_id });
    return done(201, shiftOut(sh));
  }
  if ((m = p.match(/^\/shifts\/([^/]+)(?:\/(start|end|logs|cancel))?$/))) {
    const sh = getS(m[1]);
    const act = m[2];
    if (method === "GET" && !act) { need("shift.read"); return json(200, shiftOut(sh, true)); }
    if (method !== "POST") return null;
    if (act === "cancel") {
      need("shift.manage");
      if (sh.status !== "planned") throw e.problem(409, "invalid_status");
      sh.status = "cancelled";
    } else if (act === "start") {
      need("shift.start_end");
      if (!canStart(sh)) throw e.problem(409, "no_planned_shift");
      if (sec.shifts.some((x) => x.actual_user_id === me.id && x.status === "active")) throw e.problem(409, "shift_already_active");
      const prev = previous(sh);
      if (prev?.handover_notes && !b.handover_ack) throw e.problem(409, "handover_ack_required");
      Object.assign(sh, { status: "active", actual_user_id: me.id, actual_start: nowIso, handover_from_shift_id: prev?.id ?? null });
    } else if (act === "end") {
      need("shift.start_end");
      if (sh.status !== "active" || sh.actual_user_id !== me.id) throw e.problem(409, "invalid_status");
      Object.assign(sh, { status: "completed", actual_end: nowIso, handover_notes: String(b.handover_notes) });
      sh.logs.push({ id: ++sec.logSeq, kind: "handover", text: String(b.handover_notes), user_id: me.id, logged_at: nowIso, client_logged_at: null });
    } else {
      need("security_log.write");
      if (sh.actual_user_id !== me.id || !["active", "completed"].includes(sh.status)) throw e.problem(409, "invalid_status");
      sh.logs.push({ id: ++sec.logSeq, kind: String(b.kind), text: String(b.text), user_id: me.id, logged_at: nowIso, client_logged_at: (b.client_at as string) ?? null });
      e.save();
      return json(201, shiftOut(sh, true));
    }
    sh.version += 1;
    e.audit(`shift.${act}`, "shift", sh.id, null, { status: sh.status });
    return done(200, shiftOut(sh, true));
  }
  return null;
}

type Iv = [number, number];
const union = (xs: Iv[]) => xs.sort((a, c) => a[0] - c[0]).reduce<Iv[]>((acc, [s, en]) => {
  const last = acc[acc.length - 1];
  if (last && s <= last[1]) last[1] = Math.max(last[1], en); else acc.push([s, en]);
  return acc;
}, []);
const clip = (xs: Iv[], s: number, en: number): Iv[] => xs.filter(([a, c]) => c > s && a < en).map(([a, c]) => [Math.max(a, s), Math.min(c, en)]);
const hours = (xs: Iv[]) => xs.reduce((n, [a, c]) => n + (c - a), 0) / H;
const r2 = (n: number) => Math.round(n * 100) / 100;

function coverage(sec: SecState, begin: number, end: number, nowMs: number): CoverageOut {
  const posts = sec.posts.filter((x) => x.active);
  const days: number[] = [];
  for (let d = new Date(begin); d.getTime() < end; d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)) days.push(d.getTime());
  const perDay = days.map(() => [0, 0]);
  let planned: Iv[] = [], actual: Iv[] = [];
  const gaps: GapOut[] = [];
  for (const post of posts) {
    const mine = sec.shifts.filter((x) => x.post_id === post.id && x.status !== "cancelled");
    const pl = clip(union(mine.map((x) => [t(x.planned_start), t(x.planned_end)] as Iv)), begin, end);
    const ac = clip(union(mine.filter((x) => x.actual_start).map((x) => [t(x.actual_start!), x.actual_end ? t(x.actual_end) : nowMs] as Iv)), begin, end);
    planned = planned.concat(pl);
    actual = actual.concat(ac);
    days.forEach((ds, i) => {
      const de = days[i + 1] ?? end;
      perDay[i][0] += hours(clip(pl, ds, de));
      perDay[i][1] += hours(clip(ac, ds, de));
    });
    let cursor = begin;
    for (const [s, en] of [...pl, [end, end] as Iv]) {
      if (s > cursor) gaps.push({ post, start: iso(cursor), end: iso(s), hours: r2((s - cursor) / H) });
      cursor = Math.max(cursor, en);
    }
  }
  const total = ((end - begin) / H) * Math.max(posts.length, 1);
  const ph = hours(planned), ah = hours(actual);
  return {
    start: iso(begin), end: iso(end), total_hours: r2(total), planned_hours: r2(ph), actual_hours: r2(ah),
    planned_pct: Math.round((1000 * ph) / total) / 10, actual_pct: Math.round((1000 * ah) / total) / 10,
    days: days.map((ds, i) => ({ day: localDay(new Date(ds)), planned_hours: r2(perDay[i][0]), actual_hours: r2(perDay[i][1]) })),
    gaps: gaps.sort((a, c) => a.start.localeCompare(c.start)),
  };
}
