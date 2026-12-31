/**
 * DEMO-ONLY fake of the Phase 2 + 3 API (transports, seals, departure, gate, delivery, incidents,
 * cargo lines and weighings, commercial prices).
 * It mirrors the rules of backend/app/operations/*.py so the preview behaves like the app,
 * but it runs in the browser with fictional data and has no security value.
 */
import type {
  AttachmentOut,
  CargoItemOut,
  CategoryOut,
  PriceSheetOut,
  PriceVersionOut,
  SnapshotOut,
  IncidentOut,
  PartnerOut,
  TransportAction,
  TransportDetail,
  TransportStatus,
  TransportSummary,
  VehicleOut,
} from "../api/types";
import { canSeeRemoval, handleSecurity, incidentSource, seedSecurity, sourceCode, tick, type SecEnv, type SecState } from "./security";

export interface DemoActor {
  id: string;
  full_name: string;
  roles: string[];
  perms: string[];
}

export interface OpsCtx {
  actor: DemoActor;
  users: { id: string; full_name: string; roles: string[]; perms: string[] }[];
  audit: (action: string, entityType: string, entityId: string | null, before: Record<string, unknown> | null, after: Record<string, unknown> | null) => void;
  problem: (status: number, code: string) => Error;
  json: (status: number, body: unknown) => Response;
  store: { get(k: string): string | null; set(k: string, v: string): void; del(k: string): void };
}

interface Seal {
  id: string; seal_number: string; status: string; installed_by: string; installed_at: string; photo_attachment_id: string;
  verifications: { stage: "origin" | "destination"; verified_by: string; verified_at: string; observed_number: string; number_matches: boolean; integrity: "intact" | "damaged"; photo_attachment_id: string | null; notes: string | null }[];
}
interface Transport {
  id: string; code: string; status: TransportStatus; direction: string; scheduled_at: string; transport_type: string | null;
  partner_id: string | null; destination_location_id: string | null; truck_vehicle_id: string | null; trailer_vehicle_id: string | null;
  driver_user_id: string | null; responsible_user_id: string | null; delivery_rep_user_id: string | null; notes: string | null;
  documentation_submitted_by: string | null; created_by: string; created_at: string; version: number;
  documentation_approved_at: string | null; snapshots: Snapshot[]; estimated_value: string | null; currency: string | null;
  seals: Seal[];
  history: { from_status: string | null; to_status: string; changed_by: string | null; changed_at: string; reason: string | null }[];
  approvals: { id: string; approval_type: string; requested_by: string | null; requested_at: string; decided_by: string | null; decided_at: string | null; decision: "pending" | "approved" | "rejected"; comment: string | null }[];
  delivery: { announced_at: string; announced_by: string; expected_arrival_at: string | null; arrived_at: string | null;
    verification: { verified_by: string; verified_at: string; seal_ok: boolean; quantities_ok: boolean; result: string; notes: string | null;
      received_net_weight: string | null; expected_net_weight: string | null; difference_kg: string | null; difference_pct: string | null;
      ticket_attachment_id: string | null } | null } | null;
}
interface Cargo {
  id: string; transport_id: string; line_no: number; category_id: string; description: string | null; quantity: string | null; unit: "kg";
  gross_weight: string | null; tare_weight: string | null; ticket_number: string | null; ticket_attachment_id: string | null;
  responsible_user_id: string; status: string; version: number;
  weighings: { kind: "gross" | "tare"; weight_kg: string; source: string; ticket_number: string | null; recorded_by: string; recorded_at: string }[];
}
interface Snapshot { cargo_item_id: string; flag: SnapshotOut["flag"]; price_version_id: string | null; net_weight: string | null; estimated_value: string | null }
interface Version extends Omit<PriceVersionOut, "negotiator" | "approved_by" | "expiring"> { negotiator: string; approved_by: string | null }
interface Sheet { id: string; partner_id: string; category_id: string; versions: Version[] }
interface Attachment extends Omit<AttachmentOut, "uploaded_by_name"> { thumb: string | null }
interface Incident extends Omit<IncidentOut, "reported_by" | "closed_by" | "history" | "attachments" | "can_close" | "source_code" | "responsible" | "investigator" | "actions"> {
  reported_by: string | null; responsible_user_id: string | null; investigator_user_id: string | null; closed_by: string | null;
  history: { from_status: string | null; to_status: string; changed_by: string | null; changed_at: string; note: string | null }[];
}
interface Ops {
  partners: PartnerOut[]; vehicles: VehicleOut[]; transports: Transport[]; attachments: Attachment[]; incidents: Incident[];
  usedSeals: string[]; counters: Record<string, number>;
  categories: CategoryOut[]; cargo: Cargo[]; sheets: Sheet[];
  sec: SecState;
}

const KEY = "ccc-demo-ops-v3";
const blobs = new Map<string, Blob>(); // full files live only in this tab's memory
const uid = () => "xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx".replace(/x/g, () => Math.floor(Math.random() * 16).toString(16));
const now = () => new Date().toISOString();

const TRANSITIONS: Record<string, string[]> = {
  draft: ["pending_documentation", "cancelled"],
  pending_documentation: ["pending_price_approval", "cancelled"],
  pending_price_approval: ["pending_seal_verification", "pending_documentation", "cancelled"],
  pending_seal_verification: ["pending_departure_approval", "cancelled"],
  pending_departure_approval: ["approved_for_departure", "pending_seal_verification", "cancelled"],
  approved_for_departure: ["in_transit"],
  in_transit: ["arrived"],
  arrived: ["reception_verification"],
  reception_verification: ["completed", "incident_reported"],
  incident_reported: ["completed"],
  completed: [],
  cancelled: [],
};
const CARGO_EDITABLE = ["draft", "pending_documentation"];
const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addDays = (n: number) => day(new Date(Date.now() + n * 86400_000));
const num2 = (n: number) => n.toFixed(2);
// Weight alert: the stricter of 0.5% and 50 kg (same rule as the server).
const toleranceKg = (expected: number) => Math.round(Math.min(expected * 0.005, 50) * 100) / 100;
const CANCELLABLE = Object.keys(TRANSITIONS).filter((s) => TRANSITIONS[s].includes("cancelled"));
const EDITABLE = ["draft", "pending_documentation"];
const ACTIVE_SEAL = ["installed", "verified_origin"];
const FULL_VIEW = ["transport.create", "transport.edit", "transport.assign", "transport.cancel", "documentation.approve", "departure.approve", "cargo.edit", "price.read", "audit.read"];
const GATE_STATUSES = ["pending_seal_verification", "pending_departure_approval", "approved_for_departure"];
const WORK = ["assign", "edit_cargo", "fix_prices", "submit_documentation", "decide_documentation", "register_seal", "verify_seal_origin", "decide_departure", "gate_exit", "confirm_arrival", "verify_destination"];

function seed(ctx: OpsCtx): Ops {
  const byRole = (r: string) => ctx.users.find((u) => u.roles.includes(r))?.id ?? null;
  const lm = byRole("logistics_manager") as string;
  const ops: Ops = {
    partners: [
      { id: uid(), name: "Reciclare Demo SRL", tax_id: null, type: "recycler", city: "Oraș Test", active: true, locations: [{ id: uid(), name: "Depozit Nord", address: "Str. Exemplu 1", active: true }] },
      { id: uid(), name: "Metal Test SA", tax_id: null, type: "recycler", city: "Localitate Demo", active: true, locations: [{ id: uid(), name: "Hala 2", address: "Zona Industrială 7", active: true }] },
    ],
    vehicles: ["B-01-TST:truck", "B-02-TST:trailer", "B-03-TST:truck", "B-04-TST:trailer"].map((x) => {
      const [registration, kind] = x.split(":");
      return { id: uid(), registration: registration.replace(/-/g, ""), kind: kind as VehicleOut["kind"], owner: "company", active: true };
    }),
    transports: [], attachments: [], incidents: [], usedSeals: [], counters: {},
    categories: [["fier_vechi", "Fier vechi", "Scrap iron"], ["cupru", "Cupru", "Copper"], ["aluminiu", "Aluminiu", "Aluminium"], ["carton", "Carton", "Cardboard"]]
      .map(([code, name_ro, name_en]) => ({ id: uid(), code, name_ro, name_en, waste_code: null, default_unit: "kg" as const, active: true })),
    cargo: [], sheets: [], sec: seedSecurity(ctx.users, uid),
  };
  // FICTIONAL prices. Metal Test SA has no price for scrap iron on purpose ("price missing").
  const cm = byRole("commercial_negotiator") as string, apr = byRole("management_approver") as string;
  const start = `${new Date().getFullYear()}-01-01`;
  for (const [pi, code, price, days] of [[0, "fier_vechi", "1.2000", 0], [0, "cupru", "32.5000", 10], [0, "carton", "0.4500", 0], [1, "aluminiu", "6.8000", 0]] as const) {
    ops.sheets.push({ id: uid(), partner_id: ops.partners[pi].id, category_id: ops.categories.find((c) => c.code === code)!.id, versions: [{
      id: uid(), version_no: 1, price, currency: "RON", unit: "kg", negotiated_at: start, valid_from: start, valid_to: days ? addDays(days) : null,
      negotiator: cm, status: "approved", approved_by: apr, approved_at: now(), decision_comment: null, notes: "Preț fictiv pentru demo", created_at: now(),
    }] });
  }
  const base = (n: number, partner: number) => ({
    scheduled_at: new Date(Date.now() + n * 3600_000).toISOString(), transport_type: partner ? "aluminiu" : "fier vechi",
    partner_id: ops.partners[partner].id, destination_location_id: ops.partners[partner].locations[0].id,
    truck_vehicle_id: ops.vehicles[partner * 2].id, trailer_vehicle_id: ops.vehicles[partner * 2 + 1].id,
    driver_user_id: byRole("driver"), responsible_user_id: lm, delivery_rep_user_id: byRole("delivery_rep"),
  });
  const mk = (over: Partial<Transport>): Transport => {
    const t: Transport = {
      id: uid(), code: code(ops, "TR"), status: "draft", direction: "outgoing", scheduled_at: now(), transport_type: null,
      partner_id: null, destination_location_id: null, truck_vehicle_id: null, trailer_vehicle_id: null, driver_user_id: null,
      responsible_user_id: null, delivery_rep_user_id: null, notes: null, documentation_submitted_by: null, created_by: lm,
      created_at: now(), version: 1, seals: [], history: [{ from_status: null, to_status: "draft", changed_by: lm, changed_at: now(), reason: null }],
      approvals: [], delivery: null, documentation_approved_at: null, snapshots: [], estimated_value: null, currency: null, ...over,
    };
    ops.transports.push(t);
    return t;
  };
  mk({ ...base(2, 0), notes: "Exemplu: ciornă completă, gata de atribuit." });
  const t2 = mk({ ...base(1, 1), notes: "Exemplu: documentația e aprobată, șoferul poate monta sigiliul." });
  const rc = byRole("receptionist"), ap = byRole("management_approver");
  for (const [to, by, reason] of [["pending_documentation", lm, null], ["pending_price_approval", rc, null], ["pending_seal_verification", ap, "documentation and prices approved"]] as const) {
    t2.history.push({ from_status: t2.history[t2.history.length - 1].to_status, to_status: to, changed_by: by, changed_at: now(), reason });
    t2.status = to;
  }
  t2.documentation_submitted_by = rc;
  t2.approvals.push({ id: uid(), approval_type: "documentation", requested_by: rc, requested_at: now(), decided_by: ap, decided_at: now(), decision: "approved", comment: null });
  t2.delivery = { announced_at: now(), announced_by: lm, expected_arrival_at: null, arrived_at: null, verification: null };
  const doc: Attachment = { id: uid(), entity_type: "transport", entity_id: t2.id, purpose: "document", mime_type: "application/pdf", size_bytes: 0, sha256: "", original_filename: "aviz-demo.pdf", uploaded_by: rc as string, uploaded_at: now(), client_captured_at: null, thumb: null };
  const ticket: Attachment = { ...doc, id: uid(), purpose: "ticket_origin", original_filename: "bon-cantar-demo.pdf" };
  ops.attachments.push(doc, ticket);
  t2.documentation_approved_at = now();
  const alu = ops.categories.find((c) => c.code === "aluminiu")!;
  const line: Cargo = { id: uid(), transport_id: t2.id, line_no: 1, category_id: alu.id, description: "Profile aluminiu (demo)", quantity: null, unit: "kg",
    gross_weight: "9850.00", tare_weight: "7400.00", ticket_number: "BC-DEMO-01", ticket_attachment_id: ticket.id, responsible_user_id: rc as string, status: "approved", version: 1,
    weighings: [{ kind: "gross", weight_kg: "9850.00", source: "manual", ticket_number: "BC-DEMO-01", recorded_by: rc as string, recorded_at: now() },
      { kind: "tare", weight_kg: "7400.00", source: "manual", ticket_number: "BC-DEMO-01", recorded_by: rc as string, recorded_at: now() }] };
  ops.cargo.push(line);
  // 2 450 kg x 6.80 RON/kg
  t2.snapshots = [{ cargo_item_id: line.id, flag: "ok", price_version_id: ops.sheets[3].versions[0].id, net_weight: "2450.00", estimated_value: "16660.00" }];
  t2.estimated_value = "16660.0000";
  t2.currency = "RON";
  return ops;
}

function code(ops: Ops, prefix: string) {
  const year = new Date().getFullYear();
  const k = `${prefix}-${year}`;
  ops.counters[k] = (ops.counters[k] ?? 0) + 1;
  return `${k}-${String(ops.counters[k]).padStart(4, "0")}`;
}

let cache: Ops | null = null;
function load(ctx: OpsCtx): Ops {
  if (cache) return cache;
  try {
    const raw = ctx.store.get(KEY);
    if (raw) return (cache = JSON.parse(raw) as Ops);
  } catch {
    /* reseed */
  }
  cache = seed(ctx);
  ctx.store.set(KEY, JSON.stringify(cache));
  return cache;
}
export function resetOps(store: OpsCtx["store"]) {
  cache = null;
  store.del(KEY);
}

async function thumbnail(blob: Blob): Promise<string | null> {
  if (!blob.type.startsWith("image/")) return null;
  try {
    const img = await createImageBitmap(blob);
    const scale = Math.min(1, 480 / Math.max(img.width, img.height));
    const c = document.createElement("canvas");
    c.width = Math.round(img.width * scale);
    c.height = Math.round(img.height * scale);
    c.getContext("2d")?.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.7);
  } catch {
    return null;
  }
}

const regNorm = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, "");

export async function handleOps(method: string, p: string, q: URLSearchParams, body: unknown, headers: Record<string, string>, ctx: OpsCtx): Promise<Response | null> {
  const ops = load(ctx);
  const save = () => ctx.store.set(KEY, JSON.stringify(ops));
  const me = ctx.actor;
  const has = (perm: string) => me.perms.includes(perm);
  const need = (...perms: string[]) => {
    for (const x of perms) if (!has(x)) throw ctx.problem(403, "missing_permission");
  };
  const b = (body ?? {}) as Record<string, unknown>;
  const name = (id: string | null) => (id ? { id, name: ctx.users.find((u) => u.id === id)?.full_name ?? "?" } : null);
  const online = () => {
    if (headers["X-CCC-Queued"]) throw ctx.problem(409, "online_required");
  };
  const notSelf = (code: string, ...ids: (string | null)[]) => {
    if (ids.includes(me.id)) throw ctx.problem(403, code);
  };
  const todayStart = new Date(); todayStart.setHours(0, 0, 0, 0);
  const canSee = (t: Transport) => {
    if (FULL_VIEW.some(has)) return true;
    if ([t.driver_user_id, t.delivery_rep_user_id, t.responsible_user_id].includes(me.id)) return true;
    if (has("seal.verify_origin") || has("transport.gate_exit")) {
      const d = new Date(t.scheduled_at).getTime();
      return GATE_STATUSES.includes(t.status) || (d >= todayStart.getTime() && d < todayStart.getTime() + 86400_000);
    }
    return false;
  };
  const getT = (id: string) => {
    if (!has("transport.read")) throw ctx.problem(403, "missing_permission");
    const t = ops.transports.find((x) => x.id === id);
    if (!t || !canSee(t)) throw ctx.problem(404, "not_found");
    return t;
  };
  const requireStatus = (t: Transport, ...s: string[]) => {
    if (!s.includes(t.status)) throw ctx.problem(409, "invalid_status");
  };
  const move = (t: Transport, to: TransportStatus, reason: string | null = null) => {
    if (!TRANSITIONS[t.status].includes(to)) throw ctx.problem(409, "invalid_transition");
    t.history.push({ from_status: t.status, to_status: to, changed_by: me.id, changed_at: now(), reason });
    ctx.audit("transport.status_changed", "transport", t.id, { status: t.status }, { status: to, reason });
    t.status = to;
    t.version += 1;
  };
  const activeSeal = (t: Transport) => t.seals.find((s) => ACTIVE_SEAL.includes(s.status));
  // ---- Phase 3 helpers (cargo, prices)
  const linesOf = (t: Transport) => ops.cargo.filter((c) => c.transport_id === t.id).sort((a, c) => a.line_no - c.line_no);
  const netOf = (c: Cargo) => (c.gross_weight != null && c.tare_weight != null ? Number(c.gross_weight) - Number(c.tare_weight) : null);
  const covers = (v: Version, d: string) => v.valid_from <= d && (v.valid_to == null || d <= v.valid_to);
  const sheetOf = (partner: string | null, cat: string) => ops.sheets.find((x) => x.partner_id === partner && x.category_id === cat);
  const lookup = (partner: string | null, cat: string, d: string): [SnapshotOut["flag"], Version | null] => {
    const sh = partner ? sheetOf(partner, cat) : undefined;
    if (!sh) return ["missing", null];
    const vs = [...sh.versions].sort((a, c) => c.version_no - a.version_no);
    for (const v of vs) {
      if (["approved", "superseded"].includes(v.status) && covers(v, d)
        && !vs.some((w) => w.status === "approved" && w.version_no > v.version_no && covers(w, d))) return ["ok", v];
    }
    if (vs.some((v) => ["draft", "pending_approval"].includes(v.status) && covers(v, d))) return ["unapproved", null];
    if (vs.some((v) => ["approved", "superseded"].includes(v.status) && v.valid_to != null && v.valid_to < d)) return ["expired", null];
    return ["missing", null];
  };
  const computeSnapshots = (t: Transport) => {
    const d = day(new Date(t.scheduled_at));
    let total = 0, allOk = true;
    t.snapshots = linesOf(t).map((c) => {
      const [flag, v] = lookup(t.partner_id, c.category_id, d);
      const net = netOf(c);
      const value = v && net != null ? Math.round(net * Number(v.price) * 100) / 100 : null;
      if (value != null) total += value;
      allOk = allOk && flag === "ok";
      return { cargo_item_id: c.id, flag, price_version_id: v?.id ?? null, net_weight: net == null ? null : num2(net), estimated_value: value == null ? null : num2(value) };
    });
    const ok = t.snapshots.length > 0 && allOk;
    t.estimated_value = ok ? total.toFixed(4) : null;
    t.currency = ok ? "RON" : null;
    return ok;
  };
  const tryAdvance = (t: Transport) => {
    if (t.status !== "pending_price_approval" || !t.documentation_approved_at) return false;
    const ok = computeSnapshots(t);
    ctx.audit("transport.prices_applied", "transport", t.id, null, { all_ok: ok });
    if (ok) move(t, "pending_seal_verification", "documentation and prices approved");
    return ok;
  };
  const catOut = (id: string) => ops.categories.find((c) => c.id === id) as CategoryOut;
  const cargoOut = (c: Cargo): CargoItemOut => ({
    ...c, category: catOut(c.category_id), net_weight: netOf(c) == null ? null : num2(netOf(c) as number),
    responsible: name(c.responsible_user_id) as { id: string; name: string },
    weighings: c.weighings.map((w) => ({ ...w, recorded_by: name(w.recorded_by) as { id: string; name: string } })),
  });
  const expiringV = (v: Version, sh: Sheet) => {
    if (v.status !== "approved" || !v.valid_to) return false;
    const today = day(new Date());
    return v.valid_to >= today && v.valid_to <= addDays(14) && !sh.versions.some((w) => w.status === "approved" && w.valid_from > (v.valid_to as string));
  };
  const versionOut = (v: Version, sh: Sheet): PriceVersionOut => ({
    ...v, negotiator: name(v.negotiator) as { id: string; name: string }, approved_by: name(v.approved_by), expiring: expiringV(v, sh),
  });
  const sheetOut = (sh: Sheet): PriceSheetOut => {
    const [, cur] = lookup(sh.partner_id, sh.category_id, day(new Date()));
    const acts: PriceSheetOut["actions"] = [];
    if (has("price.propose")) acts.push("propose");
    if (has("price.approve") && sh.versions.some((v) => v.status === "pending_approval" && v.negotiator !== me.id)) acts.push("decide");
    return {
      id: sh.id, partner: { id: sh.partner_id, name: ops.partners.find((x) => x.id === sh.partner_id)?.name ?? "?" }, category: catOut(sh.category_id),
      current: cur ? versionOut(cur, sh) : null, versions: [...sh.versions].reverse().map((v) => versionOut(v, sh)), actions: acts,
    };
  };
  const incident = (t: Transport | null, category: string, description: string, auto = true, severity: "low" | "medium" | "high" = "high") => {
    const inc: Incident = {
      id: uid(), code: code(ops, "INC"), category, severity, description, status: "open", auto_generated: auto,
      source_entity_type: t ? "transport" : null, source_entity_id: t?.id ?? null, reported_by: me.id,
      responsible_user_id: t?.responsible_user_id ?? null, investigator_user_id: null, created_at: now(), resolution_notes: null, closed_by: null, closed_at: null,
      history: [{ from_status: null, to_status: "open", changed_by: me.id, changed_at: now(), note: null }], version: 1,
    };
    ops.incidents.push(inc);
    ctx.audit("incident.created", "incident", inc.id, null, { category, auto, transport: t?.code ?? null });
    return inc;
  };
  const openIncidents = (t: Transport) => ops.incidents.filter((i) => i.source_entity_id === t.id && i.status !== "closed").length;
  const photoOf = (id: unknown, t: Transport, purposes: string[]) => {
    const a = ops.attachments.find((x) => x.id === id);
    if (!a || a.entity_id !== t.id || !purposes.includes(a.purpose) || !a.mime_type.startsWith("image/")) throw ctx.problem(422, "attachment_invalid");
    return a;
  };
  const actions = (t: Transport): TransportAction[] => {
    const a: TransportAction[] = [];
    const s = t.status;
    if (EDITABLE.includes(s) && has("transport.edit")) a.push("edit");
    if (s === "draft" && has("transport.assign")) a.push("assign");
    if (CARGO_EDITABLE.includes(s) && has("cargo.edit")) a.push("edit_cargo");
    if (s === "pending_documentation" && (has("transport.submit") || has("cargo.submit"))) a.push("submit_documentation");
    if (["draft", "pending_documentation", "pending_price_approval"].includes(s) && has("attachment.upload")) a.push("upload_document");
    if (s === "pending_price_approval" && has("documentation.approve") && !t.documentation_approved_at && t.documentation_submitted_by !== me.id) a.push("decide_documentation");
    if (s === "pending_price_approval" && t.documentation_approved_at) {
      if (has("price.read") || has("documentation.approve")) a.push("recompute_prices");
      if (has("price.propose")) a.push("fix_prices");
    }
    const seal = activeSeal(t);
    if (s === "pending_seal_verification") {
      const ownDriver = t.driver_user_id === me.id || !me.roles.includes("driver");
      if (!seal && has("seal.register") && has("seal.photo") && ownDriver) a.push("register_seal");
      if (seal?.status === "installed" && has("seal.verify_origin") && seal.installed_by !== me.id) a.push("verify_seal_origin");
    }
    if (s === "pending_departure_approval" && has("departure.approve") && ![t.created_by, t.responsible_user_id].includes(me.id)) a.push("decide_departure");
    if (s === "approved_for_departure" && has("transport.gate_exit")) a.push("gate_exit");
    if (!t.delivery && has("delivery.announce") && !["cancelled", "completed", "incident_reported", "arrived", "reception_verification"].includes(s)) a.push("announce_delivery");
    const repOk = [null, me.id].includes(t.delivery_rep_user_id) || has("transport.edit");
    if (s === "in_transit" && has("delivery.verify") && repOk) a.push("confirm_arrival");
    if (s === "arrived" && has("seal.verify_destination") && has("delivery.confirm") && repOk) a.push("verify_destination");
    if (CANCELLABLE.includes(s) && has("transport.cancel")) a.push("cancel");
    if (has("incident.report") && s !== "cancelled") a.push("report_incident");
    return a;
  };
  const partnerOf = (t: Transport) => ops.partners.find((x) => x.id === t.partner_id);
  const reg = (id: string | null) => ops.vehicles.find((v) => v.id === id)?.registration ?? null;
  const summary = (t: Transport): TransportSummary => ({
    id: t.id, code: t.code, status: t.status, direction: t.direction, scheduled_at: t.scheduled_at,
    partner: partnerOf(t)?.name ?? null, destination: partnerOf(t)?.locations.find((l) => l.id === t.destination_location_id)?.name ?? null,
    truck: reg(t.truck_vehicle_id), trailer: reg(t.trailer_vehicle_id), driver: name(t.driver_user_id),
    delivery_rep: name(t.delivery_rep_user_id), responsible: name(t.responsible_user_id), open_incidents: openIncidents(t), version: t.version,
  });
  const attOut = (a: Attachment): AttachmentOut => {
    const { thumb, ...rest } = a;
    void thumb;
    return { ...rest, uploaded_by_name: name(a.uploaded_by)?.name ?? null };
  };
  const showSeal = (s: Seal) => has("seal.register") || has("audit.read") || !ACTIVE_SEAL.includes(s.status);
  const detail = (t: Transport): TransportDetail => ({
    ...summary(t), transport_type: t.transport_type, partner_id: t.partner_id, destination_location_id: t.destination_location_id,
    truck_vehicle_id: t.truck_vehicle_id, trailer_vehicle_id: t.trailer_vehicle_id, notes: t.notes,
    created_by: name(t.created_by) as { id: string; name: string }, created_at: t.created_at,
    estimated_value: has("price.read_value") ? t.estimated_value : null, currency: has("price.read_value") ? t.currency : null,
    seals: t.seals.map((s) => ({
      ...s, seal_number: showSeal(s) ? s.seal_number : null, installed_by: name(s.installed_by) as { id: string; name: string },
      verifications: s.verifications.map((v) => ({ ...v, verified_by: name(v.verified_by) as { id: string; name: string }, observed_number: showSeal(s) ? v.observed_number : null })),
    })),
    history: t.history.map((h) => ({ ...h, changed_by: name(h.changed_by) })),
    approvals: t.approvals.map((a) => ({ ...a, requested_by: name(a.requested_by), decided_by: name(a.decided_by) })),
    attachments: ops.attachments.filter((a) => a.entity_type === "transport" && a.entity_id === t.id).map(attOut),
    delivery: t.delivery ? {
      ...t.delivery, announced_by: name(t.delivery.announced_by) as { id: string; name: string },
      verification: t.delivery.verification ? { ...t.delivery.verification, verified_by: name(t.delivery.verification.verified_by) as { id: string; name: string } } : null,
    } : null,
    incidents: ops.incidents.filter((i) => i.source_entity_id === t.id).map((i) => ({ id: i.id, code: i.code, category: i.category, status: i.status })),
    cargo: linesOf(t).map(cargoOut),
    net_weight_total: linesOf(t).some((c) => netOf(c) != null) ? num2(linesOf(t).reduce((n, c) => n + (netOf(c) ?? 0), 0)) : null,
    prices: t.snapshots.map((sn) => {
      const c = ops.cargo.find((x) => x.id === sn.cargo_item_id) as Cargo;
      const v = ops.sheets.flatMap((x) => x.versions).find((x) => x.id === sn.price_version_id);
      const seeP = has("price.read"), seeV = has("price.read_value");
      return { cargo_item_id: c.id, line_no: c.line_no, category: catOut(c.category_id).name_ro, flag: sn.flag, net_weight: sn.net_weight,
        price: seeP && v ? v.price : null, currency: (seeP || seeV) && v ? v.currency : null, unit: seeP && v ? v.unit : null,
        estimated_value: seeV ? sn.estimated_value : null, price_version_no: seeP && v ? v.version_no : null };
    }),
    price_status: t.snapshots.length === 0 ? null : t.snapshots.every((x) => x.flag === "ok") ? "ok" : "blocked",
    documentation_approved_at: t.documentation_approved_at,
    actions: actions(t),
  });
  const done = (t: Transport, status = 200) => {
    save();
    return ctx.json(status, detail(t));
  };
  const canSeeInc = (i: Incident) => {
    if (!has("incident.read")) return false;
    if (["incident.investigate", "incident.approve_closure", "audit.read"].some(has)) return true;
    if ([i.reported_by, i.responsible_user_id, i.investigator_user_id].includes(me.id)) return true;
    const t = ops.transports.find((x) => x.id === i.source_entity_id);
    return !!t && [t.driver_user_id, t.delivery_rep_user_id, t.responsible_user_id].includes(me.id);
  };
  const canCloseInc = (i: Incident) => i.status !== "closed" && has("incident.approve_closure") && ![i.reported_by, i.responsible_user_id, i.investigator_user_id].includes(me.id);
  const incActions = (i: Incident): IncidentOut["actions"] => {
    const a: IncidentOut["actions"] = [];
    if (["open", "under_investigation"].includes(i.status) && has("incident.investigate") && ![i.reported_by, i.responsible_user_id].includes(me.id)) a.push("assign");
    if (i.status === "under_investigation" && i.investigator_user_id === me.id) a.push("propose");
    if (i.status === "awaiting_approval" && canCloseInc(i)) a.push("decide");
    if (["open", "under_investigation"].includes(i.status) && canCloseInc(i)) a.push("close");
    return a;
  };
  const incOut = (i: Incident, full = false): IncidentOut => ({
    ...i, reported_by: name(i.reported_by), closed_by: name(i.closed_by), responsible: name(i.responsible_user_id), investigator: name(i.investigator_user_id),
    source_code: ops.transports.find((t) => t.id === i.source_entity_id)?.code ?? sourceCode(ops.sec, i.source_entity_type, i.source_entity_id),
    history: full ? i.history.map((h) => ({ ...h, changed_by: name(h.changed_by) })) : [],
    attachments: full ? ops.attachments.filter((a) => a.entity_type === "incident" && a.entity_id === i.id).map(attOut) : [],
    can_close: canCloseInc(i), actions: incActions(i),
  });
  const secEnv: SecEnv = {
    method, p, q, b, headers, me, has, need, name, online, notSelf, problem: ctx.problem, json: ctx.json, save, uid, code: (prefix) => code(ops, prefix),
    audit: ctx.audit, users: ctx.users, vehicles: ops.vehicles, attachments: ops.attachments, attOut: attOut as (a: never) => AttachmentOut, sec: ops.sec,
    raise: (o) => {
      const inc: Incident = {
        id: uid(), code: code(ops, "INC"), category: o.category, severity: "high", description: o.description, status: "open", auto_generated: true,
        source_entity_type: o.source_type, source_entity_id: o.source_id, reported_by: o.system ? null : me.id, responsible_user_id: o.responsible,
        investigator_user_id: null, created_at: now(), resolution_notes: null, closed_by: null, closed_at: null,
        history: [{ from_status: null, to_status: "open", changed_by: o.system ? null : me.id, changed_at: now(), note: null }], version: 1,
      };
      ops.incidents.push(inc);
      ctx.audit("incident.created", "incident", inc.id, null, { category: o.category, auto: true, source: o.source_type });
    },
    incidentsFor: (type, id) => ops.incidents.filter((i) => i.source_entity_type === type && i.source_entity_id === id).map((i) => ({ id: i.id, code: i.code, category: i.category, status: i.status })),
  };
  tick(secEnv);
  const people = (perm: string, role?: string) => ctx.users.filter((u) => u.perms.includes(perm) && (!role || u.roles.includes(role))).map((u) => ({ id: u.id, full_name: u.full_name, roles: u.roles }));
  let m: RegExpMatchArray | null;

  // ---------------- master data
  if (method === "GET" && (p === "/partners" || p === "/vehicles")) {
    if (!has("transport.read") && !has("nomenclature.manage") && !has("price.read")) throw ctx.problem(403, "missing_permission");
    return ctx.json(200, p === "/partners" ? ops.partners : ops.vehicles);
  }
  if (p === "/cargo-categories") {
    if (method === "GET") {
      if (!["transport.read", "nomenclature.manage", "price.read", "cargo.read"].some(has)) throw ctx.problem(403, "missing_permission");
      return ctx.json(200, [...ops.categories].sort((a, c) => a.name_ro.localeCompare(c.name_ro)));
    }
    if (method === "POST") {
      need("nomenclature.manage");
      const code2 = String(b.code ?? "");
      if (!/^[a-z0-9_]+$/.test(code2)) throw ctx.problem(422, "validation_error");
      if (ops.categories.some((c) => c.code === code2)) throw ctx.problem(409, "category_exists");
      const c: CategoryOut = { id: uid(), code: code2, name_ro: String(b.name_ro), name_en: String(b.name_en || b.name_ro), waste_code: (b.waste_code as string) ?? null, default_unit: "kg", active: true };
      ops.categories.push(c);
      ctx.audit("cargo_category.created", "cargo_category", c.id, null, { code: code2 });
      save();
      return ctx.json(201, c);
    }
  }

  // ---------------- prices
  if (method === "GET" && (p === "/prices" || p === "/prices/expiring")) {
    need("price.read");
    let list = ops.sheets.map(sheetOut);
    if (p === "/prices/expiring") list = list.filter((x) => x.versions.some((v) => v.expiring));
    if (q.get("pending") === "true") list = list.filter((x) => x.versions.some((v) => v.status === "pending_approval"));
    list.sort((a, c) => `${a.partner.name}${a.category.name_ro}`.localeCompare(`${c.partner.name}${c.category.name_ro}`));
    return ctx.json(200, list);
  }
  if (method === "POST" && p === "/price-versions") {
    need("price.propose");
    if (!ops.partners.some((x) => x.id === b.partner_id)) throw ctx.problem(422, "unknown_partner");
    if (!ops.categories.some((x) => x.id === b.category_id)) throw ctx.problem(422, "unknown_category");
    if (!(Number(b.price) > 0)) throw ctx.problem(422, "validation_error");
    if (b.valid_to && String(b.valid_to) < String(b.valid_from)) throw ctx.problem(422, "invalid_period");
    let sh = sheetOf(String(b.partner_id), String(b.category_id));
    if (!sh) { sh = { id: uid(), partner_id: String(b.partner_id), category_id: String(b.category_id), versions: [] }; ops.sheets.push(sh); }
    if (sh.versions.some((v) => v.status === "pending_approval")) throw ctx.problem(409, "price_pending_exists");
    const v: Version = {
      id: uid(), version_no: Math.max(0, ...sh.versions.map((x) => x.version_no)) + 1, price: Number(b.price).toFixed(4), currency: String(b.currency ?? "RON"),
      unit: (b.unit as Version["unit"]) ?? "kg", negotiated_at: String(b.negotiated_at), valid_from: String(b.valid_from), valid_to: (b.valid_to as string) || null,
      negotiator: me.id, status: "pending_approval", approved_by: null, approved_at: null, decision_comment: null, notes: (b.notes as string) || null, created_at: now(),
    };
    sh.versions.push(v);
    ctx.audit("price.proposed", "price_version", v.id, null, { price: v.price, valid_from: v.valid_from });
    save();
    return ctx.json(201, sheetOut(sh));
  }
  if (method === "POST" && (m = p.match(/^\/price-versions\/([^/]+)\/decision$/))) {
    need("price.approve");
    online();
    const sh = ops.sheets.find((x) => x.versions.some((v) => v.id === m![1]));
    if (!sh) throw ctx.problem(404, "not_found");
    const v = sh.versions.find((x) => x.id === m![1]) as Version;
    if (v.status !== "pending_approval") throw ctx.problem(409, "invalid_status");
    notSelf("self_approval", v.negotiator);
    if (b.decision === "rejected") {
      if (!b.comment) throw ctx.problem(422, "comment_required");
      Object.assign(v, { status: "rejected", decision_comment: b.comment });
    } else {
      for (const old of sh.versions) {
        if (old.id !== v.id && old.status === "approved" && (old.valid_to == null || old.valid_to >= v.valid_from) && (v.valid_to == null || v.valid_to >= old.valid_from)) old.status = "superseded";
      }
      Object.assign(v, { status: "approved", approved_by: me.id, approved_at: now(), decision_comment: (b.comment as string) ?? null });
      for (const t of ops.transports.filter((x) => x.status === "pending_price_approval" && x.documentation_approved_at && x.partner_id === sh.partner_id)) tryAdvance(t);
    }
    ctx.audit(`price.${b.decision}`, "price_version", v.id, null, { version_no: v.version_no });
    save();
    return ctx.json(200, sheetOut(sh));
  }

  // ---------------- cargo lines
  const cargoBody = (t: Transport) => {
    if (!ops.categories.some((c) => c.id === b.category_id)) throw ctx.problem(422, "unknown_category");
    if ((b.gross_weight != null || b.tare_weight != null) && !has("cargo.weigh")) throw ctx.problem(403, "missing_permission");
    if (b.gross_weight != null && b.tare_weight != null && Number(b.tare_weight) > Number(b.gross_weight)) throw ctx.problem(422, "tare_exceeds_gross");
    if (b.ticket_attachment_id) {
      const a = ops.attachments.find((x) => x.id === b.ticket_attachment_id);
      if (!a || a.entity_id !== t.id || a.purpose !== "ticket_origin") throw ctx.problem(422, "attachment_invalid");
    }
    const kgs = (v: unknown) => (v == null || v === "" ? null : num2(Number(v)));
    return { category_id: String(b.category_id), description: (b.description as string) || null, gross_weight: kgs(b.gross_weight), tare_weight: kgs(b.tare_weight),
      ticket_number: (b.ticket_number as string) || null, ticket_attachment_id: (b.ticket_attachment_id as string) || null };
  };
  const logWeights = (c: Cargo, before: { gross_weight: string | null; tare_weight: string | null }) => {
    for (const kind of ["gross", "tare"] as const) {
      const v = c[`${kind}_weight`];
      if (v != null && v !== before[`${kind}_weight`]) c.weighings.push({ kind, weight_kg: v, source: "manual", ticket_number: c.ticket_number, recorded_by: me.id, recorded_at: now() });
    }
  };
  if ((m = p.match(/^\/cargo\/([^/]+)$/)) && (method === "PATCH" || method === "DELETE")) {
    need("cargo.edit");
    const c = ops.cargo.find((x) => x.id === m![1]);
    if (!c) throw ctx.problem(404, "not_found");
    const t = getT(c.transport_id);
    requireStatus(t, ...CARGO_EDITABLE);
    if (method === "DELETE") {
      if (c.weighings.length) throw ctx.problem(409, "cargo_has_weighings");
      ops.cargo = ops.cargo.filter((x) => x.id !== c.id);
      ctx.audit("cargo.line_deleted", "transport", t.id, null, { line_no: c.line_no });
    } else {
      if (b.version !== c.version) throw ctx.problem(409, "version_conflict");
      const before = { gross_weight: c.gross_weight, tare_weight: c.tare_weight };
      Object.assign(c, cargoBody(t), { status: "draft", version: c.version + 1 });
      logWeights(c, before);
      ctx.audit("cargo.line_updated", "transport", t.id, before, { line_no: c.line_no, gross: c.gross_weight, tare: c.tare_weight });
    }
    t.version += 1;
    return done(t);
  }
  if (method === "POST" && p === "/partners") {
    need("nomenclature.manage");
    const nm = String(b.name ?? "").trim();
    if (nm.length < 2) throw ctx.problem(422, "validation_error");
    if (ops.partners.some((x) => x.name === nm)) throw ctx.problem(409, "partner_exists");
    const x: PartnerOut = { id: uid(), name: nm, tax_id: null, type: "recycler", city: (b.city as string) ?? null, active: true,
      locations: ((b.locations as { name: string; address: string | null }[]) ?? []).map((l) => ({ id: uid(), name: l.name, address: l.address, active: true })) };
    ops.partners.push(x);
    ctx.audit("partner.created", "partner", x.id, null, { name: nm });
    save();
    return ctx.json(201, x);
  }
  if (method === "POST" && p === "/vehicles") {
    need("nomenclature.manage");
    const r = regNorm(String(b.registration ?? ""));
    if (r.length < 4) throw ctx.problem(422, "validation_error");
    if (ops.vehicles.some((v) => v.registration === r)) throw ctx.problem(409, "vehicle_exists");
    const v: VehicleOut = { id: uid(), registration: r, kind: b.kind as VehicleOut["kind"], owner: "company", active: true };
    ops.vehicles.push(v);
    ctx.audit("vehicle.created", "vehicle", v.id, null, { registration: r });
    save();
    return ctx.json(201, v);
  }
  if (method === "GET" && p === "/transport-options") {
    need("transport.create");
    return ctx.json(200, { partners: ops.partners, vehicles: ops.vehicles, drivers: people("seal.register", "driver"), delivery_reps: people("delivery.verify", "delivery_rep"), responsibles: people("transport.edit") });
  }

  // ---------------- attachments
  if (method === "POST" && p === "/attachments") {
    need("attachment.upload");
    const form = body as FormData;
    const file = form.get("file") as File;
    const entityType = String(form.get("entity_type")), entityId = String(form.get("entity_id")), purpose = String(form.get("purpose"));
    if (entityType === "transport") getT(entityId);
    else if (entityType === "removal" && !canSeeRemoval(secEnv, entityId)) throw ctx.problem(404, "not_found");
    else if (entityType === "visit" && !ops.sec.visits.some((v) => v.id === entityId)) throw ctx.problem(404, "not_found");
    const head = new Uint8Array(await file.slice(0, 8).arrayBuffer());
    const isJpeg = head[0] === 0xff && head[1] === 0xd8, isPng = head[0] === 0x89 && head[1] === 0x50, isPdf = head[0] === 0x25 && head[1] === 0x50;
    const isHeic = file.type.includes("heic") || file.type.includes("heif");
    const isXlsx = head[0] === 0x50 && head[1] === 0x4b && /\.xlsx$/i.test(file.name);
    if (!isJpeg && !isPng && !isPdf && !isHeic && !isXlsx) throw ctx.problem(415, "file_type_not_allowed");
    const mime = isJpeg ? "image/jpeg" : isPng ? "image/png" : isPdf ? "application/pdf" : isXlsx ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" : "image/heic";
    if (purpose.startsWith("seal") && !mime.startsWith("image/")) throw ctx.problem(415, "photo_required");
    const a: Attachment = { id: uid(), entity_type: entityType, entity_id: entityId, purpose, mime_type: mime, size_bytes: file.size, sha256: String(form.get("client_sha256") ?? ""),
      original_filename: file.name, uploaded_by: me.id, uploaded_at: now(), client_captured_at: (form.get("client_captured_at") as string) ?? null, thumb: await thumbnail(file) };
    blobs.set(a.id, file);
    ops.attachments.push(a);
    ctx.audit("attachment.uploaded", entityType, entityId, null, { attachment: a.id, purpose });
    save();
    return ctx.json(201, attOut(a));
  }
  if (method === "GET" && (m = p.match(/^\/attachments\/([^/]+)\/content$/))) {
    const a = ops.attachments.find((x) => x.id === m![1]);
    if (!a) throw ctx.problem(404, "not_found");
    if (a.entity_type === "transport") getT(a.entity_id);
    if (a.entity_type === "removal" && !canSeeRemoval(secEnv, a.entity_id)) throw ctx.problem(404, "not_found");
    if (a.purpose === "visit_id_card" && !has("visitor.read_id")) throw ctx.problem(403, "missing_permission");
    const blob = blobs.get(a.id) ?? (a.thumb ? await (await fetch(a.thumb)).blob()
      : new Blob([`Document demo (${a.original_filename ?? "fișier"}) – conținutul nu se păstrează după reîncărcarea paginii.`], { type: "text/plain" }));
    return new Response(blob, { status: 200, headers: { "Content-Type": blob.type } });
  }

  // ---------------- transports
  if (method === "GET" && p === "/transports") {
    need("transport.read");
    let list = ops.transports.filter(canSee);
    const st = q.get("status");
    if (st) list = list.filter((t) => st.split(",").includes(t.status));
    const s = (q.get("q") ?? "").toLowerCase();
    if (s) list = list.filter((t) => t.code.toLowerCase().includes(s) || (partnerOf(t)?.name ?? "").toLowerCase().includes(s));
    if (q.get("todo") === "true") list = list.filter((t) => actions(t).some((a) => WORK.includes(a)));
    list.sort((x, y) => y.scheduled_at.localeCompare(x.scheduled_at));
    return ctx.json(200, list.map(summary));
  }
  const FIELDS = ["scheduled_at", "transport_type", "partner_id", "destination_location_id", "truck_vehicle_id", "trailer_vehicle_id", "driver_user_id", "responsible_user_id", "delivery_rep_user_id", "notes"] as const;
  const checkRefs = () => {
    if (b.destination_location_id && !ops.partners.find((x) => x.id === b.partner_id)?.locations.some((l) => l.id === b.destination_location_id)) throw ctx.problem(422, "unknown_location");
  };
  if (method === "POST" && p === "/transports") {
    need("transport.create");
    checkRefs();
    const t: Transport = {
      id: uid(), code: code(ops, "TR"), status: "draft", direction: "outgoing", scheduled_at: String(b.scheduled_at), transport_type: null,
      partner_id: null, destination_location_id: null, truck_vehicle_id: null, trailer_vehicle_id: null, driver_user_id: null,
      responsible_user_id: null, delivery_rep_user_id: null, notes: null, documentation_submitted_by: null, created_by: me.id,
      created_at: now(), version: 1, seals: [], history: [{ from_status: null, to_status: "draft", changed_by: me.id, changed_at: now(), reason: null }], approvals: [], delivery: null,
      documentation_approved_at: null, snapshots: [], estimated_value: null, currency: null,
    };
    for (const f of FIELDS) (t as unknown as Record<string, unknown>)[f] = b[f] ?? null;
    ops.transports.push(t);
    ctx.audit("transport.created", "transport", t.id, null, { code: t.code });
    return done(t, 201);
  }
  if ((m = p.match(/^\/transports\/([^/]+)$/))) {
    const t = getT(m[1]);
    if (method === "GET") return ctx.json(200, detail(t));
    if (method === "PATCH") {
      need("transport.edit");
      requireStatus(t, ...EDITABLE);
      if (b.version !== t.version) throw ctx.problem(409, "version_conflict");
      checkRefs();
      for (const f of FIELDS) (t as unknown as Record<string, unknown>)[f] = b[f] ?? null;
      t.version += 1;
      ctx.audit("transport.updated", "transport", t.id, null, { code: t.code });
      return done(t);
    }
  }
  if ((m = p.match(/^\/transports\/([^/]+)\/([a-z-]+)$/)) && method === "POST") {
    const t = getT(m[1]);
    const act = m[2];
    if (act === "assign") {
      need("transport.assign");
      requireStatus(t, "draft");
      if (!t.partner_id || !t.destination_location_id || !t.truck_vehicle_id || !t.driver_user_id || !t.responsible_user_id || !t.delivery_rep_user_id) throw ctx.problem(422, "transport_incomplete");
      move(t, "pending_documentation");
      return done(t);
    }
    if (act === "cargo") {
      need("cargo.edit");
      requireStatus(t, ...CARGO_EDITABLE);
      const c: Cargo = { id: uid(), transport_id: t.id, line_no: Math.max(0, ...linesOf(t).map((x) => x.line_no)) + 1, quantity: null, unit: "kg",
        responsible_user_id: me.id, status: "draft", version: 1, weighings: [], ...cargoBody(t) };
      logWeights(c, { gross_weight: null, tare_weight: null });
      ops.cargo.push(c);
      t.version += 1;
      ctx.audit("cargo.line_added", "transport", t.id, null, { line_no: c.line_no, gross: c.gross_weight, tare: c.tare_weight });
      return done(t, 201);
    }
    if (act === "recompute-prices") {
      if (!has("price.read") && !has("documentation.approve")) throw ctx.problem(403, "missing_permission");
      if (t.status !== "pending_price_approval" || !t.documentation_approved_at) throw ctx.problem(409, "invalid_status");
      tryAdvance(t);
      return done(t);
    }
    if (act === "submit-documentation") {
      if (!has("transport.submit") && !has("cargo.submit")) throw ctx.problem(403, "missing_permission");
      requireStatus(t, "pending_documentation");
      if (!ops.attachments.some((a) => a.entity_id === t.id && a.purpose === "document")) throw ctx.problem(422, "documents_missing");
      const lines = linesOf(t);
      if (!lines.length) throw ctx.problem(422, "cargo_missing");
      if (lines.some((c) => c.gross_weight == null || c.tare_weight == null || (netOf(c) ?? 0) <= 0 || !c.ticket_attachment_id)) throw ctx.problem(422, "cargo_incomplete");
      for (const c of lines) c.status = "submitted";
      t.documentation_approved_at = null;
      t.documentation_submitted_by = me.id;
      t.approvals.push({ id: uid(), approval_type: "documentation", requested_by: me.id, requested_at: now(), decided_by: null, decided_at: null, decision: "pending", comment: null });
      move(t, "pending_price_approval");
      return done(t);
    }
    const decide = (kind: string) => {
      const a = t.approvals.find((x) => x.approval_type === kind && x.decision === "pending");
      if (!a) throw ctx.problem(409, "no_pending_approval");
      if (b.decision === "rejected" && !b.comment) throw ctx.problem(422, "comment_required");
      Object.assign(a, { decision: b.decision, decided_by: me.id, decided_at: now(), comment: (b.comment as string) ?? null });
    };
    if (act === "documentation-decision") {
      need("documentation.approve");
      online();
      requireStatus(t, "pending_price_approval");
      if (t.documentation_approved_at) throw ctx.problem(409, "no_pending_approval");
      notSelf("self_approval", t.documentation_submitted_by);
      decide("documentation");
      if (b.decision === "approved") {
        t.documentation_approved_at = now();
        for (const c of linesOf(t)) c.status = "approved";
        tryAdvance(t);
      } else {
        for (const c of linesOf(t)) c.status = "draft";
        t.snapshots = [];
        move(t, "pending_documentation", b.comment as string);
      }
      return done(t);
    }
    if (act === "seals") {
      need("seal.register", "seal.photo");
      if (me.roles.includes("driver") && t.driver_user_id !== me.id && !FULL_VIEW.some(has)) throw ctx.problem(403, "not_assigned");
      requireStatus(t, "pending_seal_verification");
      if (activeSeal(t)) throw ctx.problem(409, "seal_already_active");
      photoOf(b.photo_attachment_id, t, ["seal_installed"]);
      const n = String(b.seal_number).trim().toUpperCase();
      if (ops.usedSeals.includes(n)) throw ctx.problem(409, "seal_number_used");
      ops.usedSeals.push(n);
      t.seals.push({ id: uid(), seal_number: n, status: "installed", installed_by: me.id, installed_at: now(), photo_attachment_id: b.photo_attachment_id as string, verifications: [] });
      ctx.audit("seal.installed", "transport", t.id, null, { seal_number: n });
      return done(t, 201);
    }
    if (act === "departure-decision") {
      need("departure.approve");
      online();
      requireStatus(t, "pending_departure_approval");
      notSelf("self_approval", t.created_by, t.responsible_user_id);
      decide("departure");
      if (b.decision === "approved") move(t, "approved_for_departure", (b.comment as string) ?? null);
      else {
        const s = activeSeal(t);
        if (s) s.status = "replaced";
        move(t, "pending_seal_verification", b.comment as string);
      }
      return done(t);
    }
    if (act === "gate-exit") {
      need("transport.gate_exit");
      online();
      requireStatus(t, "approved_for_departure");
      if (regNorm(String(b.registration)) !== reg(t.truck_vehicle_id)) throw ctx.problem(409, "registration_mismatch");
      move(t, "in_transit", `gate exit ${reg(t.truck_vehicle_id)}`);
      return done(t);
    }
    if (act === "delivery") {
      need("delivery.announce");
      if (t.delivery) throw ctx.problem(409, "delivery_exists");
      t.delivery = { announced_at: now(), announced_by: me.id, expected_arrival_at: (b.expected_arrival_at as string) ?? null, arrived_at: null, verification: null };
      ctx.audit("delivery.announced", "transport", t.id, null, null);
      return done(t);
    }
    const repCheck = () => {
      if (![null, me.id].includes(t.delivery_rep_user_id) && !has("transport.edit")) throw ctx.problem(403, "not_assigned");
      if (!t.delivery) throw ctx.problem(409, "delivery_not_announced");
    };
    if (act === "arrive") {
      need("delivery.verify");
      requireStatus(t, "in_transit");
      repCheck();
      t.delivery!.arrived_at = now();
      move(t, "arrived");
      return done(t);
    }
    if (act === "destination-verification") {
      need("seal.verify_destination", "delivery.confirm");
      online();
      requireStatus(t, "arrived");
      repCheck();
      const seal = t.seals.find((s) => s.status === "verified_origin");
      if (!seal) throw ctx.problem(409, "no_verified_seal");
      photoOf(b.photo_attachment_id, t, ["seal_destination"]);
      const ticket = ops.attachments.find((x) => x.id === b.ticket_attachment_id);
      if (!ticket || ticket.entity_id !== t.id || ticket.purpose !== "ticket_destination") throw ctx.problem(422, "attachment_invalid");
      const received = Number(b.received_net_weight);
      if (!(received >= 0)) throw ctx.problem(422, "validation_error");
      const nets = linesOf(t).map(netOf).filter((n): n is number => n != null);
      const expected = nets.length ? nets.reduce((a, c) => a + c, 0) : null;
      const diff = expected == null ? null : Math.abs(received - expected);
      const limit = expected == null ? null : toleranceKg(expected);
      const qtyOk = diff == null || diff <= (limit as number);
      const observed = String(b.observed_seal_number).trim().toUpperCase();
      const matches = observed === seal.seal_number;
      seal.verifications.push({ stage: "destination", verified_by: me.id, verified_at: now(), observed_number: observed, number_matches: matches, integrity: b.integrity as "intact", photo_attachment_id: b.photo_attachment_id as string, notes: (b.notes as string) ?? null });
      const sealOk = matches && b.integrity === "intact";
      seal.status = sealOk ? "verified_destination" : matches ? "damaged" : "mismatch";
      const ok = sealOk && qtyOk;
      t.delivery!.verification = { verified_by: me.id, verified_at: now(), seal_ok: sealOk, quantities_ok: qtyOk, result: ok ? "confirmed" : "discrepancy", notes: (b.notes as string) ?? null,
        received_net_weight: num2(received), expected_net_weight: expected == null ? null : num2(expected), difference_kg: diff == null ? null : num2(diff),
        difference_pct: diff == null || !expected ? null : (diff / expected * 100).toFixed(3), ticket_attachment_id: ticket.id };
      move(t, "reception_verification");
      if (!sealOk) incident(t, matches ? "seal_damaged" : "seal_mismatch", `Verificare la destinație ${t.code}: ${matches ? "sigiliu deteriorat la sosire" : "numărul citit diferă de sigiliul montat la plecare"}`);
      if (!qtyOk) incident(t, "weight_discrepancy", `Recepție ${t.code}: diferență de greutate ${num2(diff as number)} kg (${(diff as number / (expected as number) * 100).toFixed(3)}%) – plecare ${num2(expected as number)} kg, destinație ${num2(received)} kg. Prag: ${num2(limit as number)} kg. ${(b.notes as string) ?? ""}`.trim());
      move(t, ok ? "completed" : "incident_reported");
      return done(t);
    }
    if (act === "cancel") {
      need("transport.cancel");
      requireStatus(t, ...CANCELLABLE);
      for (const a of t.approvals.filter((x) => x.decision === "pending")) Object.assign(a, { decision: "rejected", comment: "transport cancelled", decided_at: now() });
      move(t, "cancelled", b.reason as string);
      return done(t);
    }
  }
  if (method === "POST" && (m = p.match(/^\/seals\/([^/]+)\/verify-origin$/))) {
    need("seal.verify_origin");
    const t = ops.transports.find((x) => x.seals.some((s) => s.id === m![1]));
    if (!t || !canSee(t)) throw ctx.problem(404, "not_found");
    const seal = t.seals.find((s) => s.id === m![1]) as Seal;
    requireStatus(t, "pending_seal_verification");
    if (seal.status !== "installed") throw ctx.problem(409, "seal_not_installed");
    notSelf("seal_self_verification", seal.installed_by);
    if (b.photo_attachment_id) photoOf(b.photo_attachment_id, t, ["seal_origin", "seal_installed"]);
    const observed = String(b.observed_number).trim().toUpperCase();
    const matches = observed === seal.seal_number;
    seal.verifications.push({ stage: "origin", verified_by: me.id, verified_at: now(), observed_number: observed, number_matches: matches, integrity: b.integrity as "intact", photo_attachment_id: (b.photo_attachment_id as string) ?? null, notes: (b.notes as string) ?? null });
    const ok = matches && b.integrity === "intact";
    seal.status = ok ? "verified_origin" : matches ? "damaged" : "mismatch";
    if (ok) {
      t.approvals.push({ id: uid(), approval_type: "departure", requested_by: me.id, requested_at: now(), decided_by: null, decided_at: null, decision: "pending", comment: null });
      move(t, "pending_departure_approval");
    } else {
      incident(t, matches ? "seal_damaged" : "seal_mismatch", `Verificare la plecare ${t.code}: ${matches ? "sigiliu deteriorat" : "numărul citit diferă de cel înregistrat"}. Trebuie montat un sigiliu nou.`);
    }
    return done(t);
  }

  // ---------------- Phase 4: gate, removals, shifts
  const secRes = handleSecurity(secEnv);
  if (secRes) return secRes;

  // ---------------- incidents
  if (method === "GET" && p === "/incident-investigators") {
    need("incident.investigate");
    return ctx.json(200, ctx.users.filter((u) => u.perms.includes("incident.investigate")).map((u) => ({ id: u.id, name: u.full_name })));
  }
  if (method === "POST" && (m = p.match(/^\/incidents\/([^/]+)\/(assign|propose|decision)$/))) {
    const inc = ops.incidents.find((i) => i.id === m![1]);
    if (!inc) throw ctx.problem(404, "not_found");
    if (b.version !== inc.version) throw ctx.problem(409, "version_conflict");
    const acts = incActions(inc);
    const step = (to: string, note: string | null) => {
      inc.history.push({ from_status: inc.status, to_status: to, changed_by: me.id, changed_at: now(), note });
      inc.status = to;
      inc.version += 1;
      ctx.audit(`incident.${to}`, "incident", inc.id, null, { status: to });
    };
    if (m[2] === "assign") {
      need("incident.investigate");
      if (!acts.includes("assign")) throw ctx.problem(409, "invalid_status");
      const who = ctx.users.find((u) => u.id === b.investigator_user_id && u.perms.includes("incident.investigate"));
      if (!who) throw ctx.problem(422, "validation_error");
      if ([inc.reported_by, inc.responsible_user_id].includes(who.id)) throw ctx.problem(403, "self_investigation");
      inc.investigator_user_id = who.id;
      step("under_investigation", null);
    } else if (m[2] === "propose") {
      if (!acts.includes("propose")) throw ctx.problem(409, "invalid_status");
      inc.resolution_notes = String(b.resolution_notes);
      step("awaiting_approval", inc.resolution_notes);
    } else {
      need("incident.approve_closure");
      online();
      if (inc.status !== "awaiting_approval") throw ctx.problem(409, "invalid_status");
      notSelf("self_approval", inc.reported_by, inc.responsible_user_id, inc.investigator_user_id);
      if (b.decision === "rejected") {
        if (!String(b.comment ?? "").trim()) throw ctx.problem(422, "comment_required");
        step("under_investigation", String(b.comment));
      } else {
        Object.assign(inc, { closed_by: me.id, closed_at: now() });
        step("closed", (b.comment as string) ?? null);
        const t = ops.transports.find((x) => x.id === inc.source_entity_id);
        if (t && t.status === "incident_reported" && openIncidents(t) === 0) move(t, "completed", `incidents closed (${inc.code})`);
      }
    }
    save();
    return ctx.json(200, incOut(inc, true));
  }
  if (method === "GET" && p === "/incidents") {
    need("incident.read");
    const st = q.get("status");
    const list = ops.incidents.filter(canSeeInc).filter((i) => !st || (st === "open" ? i.status !== "closed" : i.status === "closed"));
    return ctx.json(200, list.sort((a, b2) => b2.created_at.localeCompare(a.created_at)).map((i) => incOut(i)));
  }
  if (method === "POST" && p === "/incidents") {
    need("incident.report");
    const t = b.transport_id ? getT(String(b.transport_id)) : null;
    const inc = incident(t, String(b.category ?? "other"), String(b.description ?? ""), false, (b.severity as "low") ?? "medium");
    if (b.source_type) {
      inc.responsible_user_id = incidentSource(secEnv, String(b.source_type), String(b.source_id));
      Object.assign(inc, { source_entity_type: b.source_type, source_entity_id: b.source_id });
    }
    save();
    return ctx.json(201, incOut(inc, true));
  }
  if ((m = p.match(/^\/incidents\/([^/]+)(\/close)?$/))) {
    need("incident.read");
    const inc = ops.incidents.find((i) => i.id === m![1]);
    if (!inc || (!m[2] && !canSeeInc(inc))) throw ctx.problem(404, "not_found");
    if (method === "GET" && !m[2]) return ctx.json(200, incOut(inc, true));
    if (method === "POST" && m[2]) {
      need("incident.approve_closure");
      if (inc.status === "closed") throw ctx.problem(409, "invalid_status");
      notSelf("self_approval", inc.reported_by, inc.responsible_user_id, inc.investigator_user_id);
      inc.history.push({ from_status: inc.status, to_status: "closed", changed_by: me.id, changed_at: now(), note: String(b.resolution_notes) });
      Object.assign(inc, { status: "closed", resolution_notes: b.resolution_notes, closed_by: me.id, closed_at: now(), version: inc.version + 1 });
      ctx.audit("incident.closed", "incident", inc.id, null, { resolution: b.resolution_notes });
      const t = ops.transports.find((x) => x.id === inc.source_entity_id);
      if (t && t.status === "incident_reported" && openIncidents(t) === 0) move(t, "completed", `incidents closed (${inc.code})`);
      save();
      return ctx.json(200, incOut(inc, true));
    }
  }
  return null;
}
