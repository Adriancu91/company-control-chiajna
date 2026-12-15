import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import type {
  RemovalOut, ShiftOut, VehicleCheck, VehicleExceptionOut, VisitOptions, VisitOut, VisitorOut,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, formatDateTime, useErrorText } from "../components/ui";
import { submit as queueSubmit } from "../offline/queue";

export const authClass = (s: string) => (s === "pending" ? "warn" : s === "refused" ? "bad" : "ok");

/** Hub of Module F/G/H: what this person can do at the gate and on guard duty. */
export function SecurityHubPage() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const [shift, setShift] = useState<ShiftOut | null | undefined>(undefined);
  const [inside, setInside] = useState<VisitOut[] | null>(null);
  const [removals, setRemovals] = useState<RemovalOut[]>([]);
  useEffect(() => {
    if (can("shift.start_end")) get<ShiftOut | null>("/shifts/current").then(setShift).catch(() => setShift(null));
    if (can("visitor.read") || can("visitor.register")) get<VisitOut[]>("/visits?scope=inside").then(setInside).catch(() => undefined);
    if (can("removal.gate_check")) get<RemovalOut[]>("/removals?scope=gate").then(setRemovals).catch(() => undefined);
    else if (can("removal.approve")) get<RemovalOut[]>("/removals?scope=pending").then(setRemovals).catch(() => undefined);
  }, [can]);
  const tiles = [
    { to: "/ture", icon: "🕒", label: t("sec.myShift"), show: can("shift.start_end"),
      badge: shift === undefined ? "" : shift ? t(`shift.status.${shift.status}`) : t("shift.none") },
    { to: "/poarta", icon: "🚧", label: t("sec.gate"), show: can("visitor.register") || can("visitor.read"),
      badge: inside ? t("gate.insideN", { n: inside.length }) : "" },
    { to: "/iesiri", icon: "📦", label: t("sec.removals"), show: can("removal.request") || can("removal.read") || can("removal.approve"),
      badge: removals.length ? String(removals.length) : "" },
    { to: "/ture", icon: "📅", label: t("sec.planning"), show: can("shift.read") && !can("shift.start_end") },
    { to: "/poarta/exceptii", icon: "🚗", label: t("sec.vehicles"), show: true },
  ].filter((x) => x.show);
  return (
    <>
      <h1>{t("sec.title")}</h1>
      <p className="muted small">{t("sec.help")}</p>
      <div className="list">
        {tiles.map((x) => (
          <Link key={x.to + x.label} to={x.to} className="listitem row">
            <span>{x.icon} <strong>{x.label}</strong></span>
            {x.badge && <span className="badge">{x.badge}</span>}
          </Link>
        ))}
      </div>
    </>
  );
}

/** The guard's gate screen: visitor entry (≤ 4 taps), who is inside, vehicle check. */
export default function GatePage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const { can } = useAuth();
  const [inside, setInside] = useState<VisitOut[] | null>(null);
  const [today, setToday] = useState<VisitOut[]>([]);
  const [entry, setEntry] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => {
    get<VisitOut[]>("/visits?scope=inside").then(setInside).catch((e) => setError(errText(e)));
    get<VisitOut[]>("/visits?scope=today").then(setToday).catch(() => undefined);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  const fmt = (s: string | null) => formatDateTime(s, i18n.language);

  async function exit(v: VisitOut) {
    setError("");
    setNotice("");
    try {
      const r = await queueSubmit({ kind: "request", label: t("gate.exitOf", { name: v.visitor.full_name }), path: `/visits/${v.id}/exit`, body: {} });
      setNotice(r === "queued" ? t("gate.queued") : t("gate.exited", { name: v.visitor.full_name }));
      load();
    } catch (e) { setError(errText(e)); }
  }

  async function authorize(v: VisitOut, decision: "authorized" | "refused") {
    setError("");
    setNotice("");
    try {
      await post(`/visits/${v.id}/authorization`, { decision });
      setNotice(t(`gate.auth.${decision}`));
      load();
    } catch (e) { setError(errText(e)); }
  }

  return (
    <>
      <Link to="/paza" className="muted small">← {t("sec.title")}</Link>
      <h1>{t("sec.gate")}</h1>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      {can("visitor.register") && (entry
        ? <VisitorEntry onDone={(msg) => { setEntry(false); setNotice(msg); load(); }} onCancel={() => setEntry(false)} />
        : <button className="btn block" onClick={() => { setNotice(""); setEntry(true); }}>＋ {t("gate.newVisitor")}</button>)}
      {can("visitor.register") && <VehicleCheckCard />}
      {can("removal.gate_check") && <Link to="/iesiri?scope=gate" className="listitem row" style={{ marginTop: ".6rem" }}>
        <span>📦 {t("gate.removalsToCheck")}</span><span className="badge">→</span></Link>}

      <h2>{t("gate.inside")} {inside && <span className="badge">{inside.length}</span>}</h2>
      {!inside ? <Loading /> : inside.length === 0 ? <p className="muted">{t("gate.nobodyInside")}</p> : (
        <div className="list">
          {inside.map((v) => (
            <div key={v.id} className="card visit">
              <div className="row">
                <strong>{v.visitor.full_name}</strong>
                <span className={`badge ${authClass(v.authorization_status)}`}>{t(`gate.auth.${v.authorization_status}`)}</span>
              </div>
              <div className="small">{v.visitor.company ?? "—"} · {t(`gate.purpose.${v.purpose}`)}{v.host ? ` · ${t("gate.visits", { name: v.host.name })}` : ""}</div>
              <div className="muted small">{v.code} · {t("gate.since", { time: fmt(v.entry_at) })}{v.vehicle_registration ? ` · 🚗 ${v.vehicle_registration}` : ""}</div>
              {v.incidents.length > 0 && <div className="small">⚠ {v.incidents.map((i) => <Link key={i.id} to={`/incidente/${i.id}`}>{i.code} </Link>)}</div>}
              <div className="actions">
                {v.can_authorize && <button className="btn" onClick={() => authorize(v, "authorized")}>{t("gate.authorize")}</button>}
                {v.can_authorize && <button className="btn secondary" onClick={() => authorize(v, "refused")}>{t("gate.refuse")}</button>}
                {v.can_exit && <button className="btn" onClick={() => exit(v)}>{t("gate.exit")}</button>}
                <Link className="btn secondary" to={`/incidente/nou?source_type=visit&source_id=${v.id}&category=unauthorized_visitor`}>{t("gate.report")}</Link>
              </div>
            </div>
          ))}
        </div>
      )}
      {today.some((v) => v.exit_at) && (
        <details className="card"><summary><strong>{t("gate.leftToday")}</strong></summary>
          {today.filter((v) => v.exit_at).map((v) => (
            <div key={v.id} className="small hist">{v.visitor.full_name} · {v.visitor.company ?? "—"} · {fmt(v.entry_at)} → {fmt(v.exit_at)}</div>
          ))}
        </details>
      )}
    </>
  );
}

function VisitorEntry({ onDone, onCancel }: { onDone: (msg: string) => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [opts, setOpts] = useState<VisitOptions | null>(null);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<VisitorOut[]>([]);
  const [known, setKnown] = useState<VisitorOut | null>(null);
  const [f, setF] = useState({ full_name: "", company: "", purpose: "delivery", host_user_id: "", vehicle_registration: "", id_document_last4: "", notes: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { get<VisitOptions>("/visit-options").then(setOpts).catch((e) => setError(errText(e))); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (q.trim().length < 2) { setFound([]); return; }
    const h = setTimeout(() => get<VisitorOut[]>(`/visitors?q=${encodeURIComponent(q.trim())}`).then(setFound).catch(() => setFound([])), 250);
    return () => clearTimeout(h);
  }, [q]);
  if (!opts) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const needsHost = !opts.purposes_without_authorization.includes(f.purpose);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const valid = (known || f.full_name.trim().length >= 3) && (!needsHost || f.host_user_id)
    && (!f.id_document_last4 || /^[0-9A-Za-z]{4}$/.test(f.id_document_last4));

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body: Record<string, unknown> = {
      purpose: f.purpose, host_user_id: f.host_user_id || null,
      vehicle_registration: f.vehicle_registration || null, notes: f.notes || null,
    };
    if (known) body.visitor_id = known.id;
    else Object.assign(body, { full_name: f.full_name.trim(), company: f.company.trim() || null, id_document_last4: f.id_document_last4 || null });
    const name = known?.full_name ?? f.full_name.trim();
    try {
      const r = await queueSubmit({ kind: "request", label: t("gate.entryOf", { name }), path: "/visits", body });
      onDone(r === "queued" ? t("gate.queued") : needsHost ? t("gate.enteredPending", { name }) : t("gate.entered", { name }));
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }

  return (
    <form className="card action-panel" onSubmit={save}>
      <h2>{t("gate.newVisitor")}</h2>
      {known ? (
        <div className="row"><span>👤 <strong>{known.full_name}</strong> · {known.company ?? "—"}</span>
          <button type="button" className="btn small secondary" onClick={() => setKnown(null)}>✕</button></div>
      ) : (
        <>
          <label htmlFor="vq">{t("gate.search")}</label>
          <input id="vq" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("gate.searchHint")} autoComplete="off" />
          {found.length > 0 && <div className="list">{found.map((v) => (
            <button type="button" key={v.id} className="listitem demo-user" onClick={() => { setKnown(v); setQ(""); }}>
              <strong>{v.full_name}</strong><span className="muted small">{v.company ?? "—"}</span></button>
          ))}</div>}
          <label htmlFor="vn">{t("gate.name")}</label>
          <input id="vn" value={f.full_name} onChange={set("full_name")} autoComplete="off" />
          <label htmlFor="vc">{t("gate.company")}</label>
          <input id="vc" value={f.company} onChange={set("company")} autoComplete="off" />
        </>
      )}
      <label htmlFor="vp">{t("gate.purposeLabel")}</label>
      <select id="vp" value={f.purpose} onChange={set("purpose")}>
        {opts.purposes.map((p) => <option key={p} value={p}>{t(`gate.purpose.${p}`)}</option>)}
      </select>
      <label htmlFor="vh">{t("gate.host")}{needsHost ? " *" : ""}</label>
      <select id="vh" value={f.host_user_id} onChange={set("host_user_id")}>
        <option value="">—</option>
        {opts.hosts.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
      </select>
      {needsHost && <p className="muted small">{t("gate.needsAuth")}</p>}
      <label htmlFor="vr">{t("gate.registration")}</label>
      <input id="vr" value={f.vehicle_registration} onChange={set("vehicle_registration")} autoCapitalize="characters" />
      <details><summary className="small">{t("gate.more")}</summary>
        {!known && <><label htmlFor="vl">{t("gate.last4")}</label>
          <input id="vl" value={f.id_document_last4} onChange={set("id_document_last4")} maxLength={4} inputMode="text" />
          <p className="muted small">{t("gate.gdpr")}</p></>}
        <label htmlFor="vno">{t("tr.f.notes")}</label>
        <textarea id="vno" rows={2} value={f.notes} onChange={set("notes")} />
      </details>
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={busy || !valid}>{t("gate.registerEntry")}</button>
        <button type="button" className="btn secondary" onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}

function VehicleCheckCard() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [reg, setReg] = useState("");
  const [res, setRes] = useState<VehicleCheck | null>(null);
  const [error, setError] = useState("");
  return (
    <form className="card" style={{ marginTop: ".6rem" }} onSubmit={async (e) => {
      e.preventDefault();
      setError("");
      setRes(null);
      try { setRes(await get<VehicleCheck>(`/gate/vehicle-check?registration=${encodeURIComponent(reg)}`)); } catch (err) { setError(errText(err)); }
    }}>
      <label htmlFor="vcr">🚗 {t("gate.vehicleCheck")}</label>
      <div className="row">
        <input id="vcr" value={reg} onChange={(e) => { setReg(e.target.value); setRes(null); }} autoCapitalize="characters" placeholder="B 123 ABC" />
        <button className="btn" disabled={reg.replace(/\W/g, "").length < 4}>{t("gate.check")}</button>
      </div>
      <Alert kind="error">{error}</Alert>
      {res && (res.result === "none" ? (
        <div className="card alarm">
          <strong>⛔ {t("gate.noException")}</strong>
          <div className="actions">
            <Link className="btn secondary" to={`/incidente/nou?category=unauthorized_vehicle&text=${encodeURIComponent(res.registration)}`}>{t("gate.report")}</Link>
          </div>
        </div>
      ) : (
        <div className="alert success">✅ {res.result === "company_vehicle" ? t("gate.companyVehicle") : t("gate.exceptionOk", { name: res.detail, to: res.valid_to })}</div>
      ))}
    </form>
  );
}

const today = () => new Date().toISOString().slice(0, 10);

export function VehicleExceptionsPage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [items, setItems] = useState<VehicleExceptionOut[] | null>(null);
  const [f, setF] = useState({ vehicle_registration: "", reason: "", valid_from: today(), valid_to: today() });
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    get<VehicleExceptionOut[]>("/vehicle-exceptions").then(setItems).catch((e) => setError(errText(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function decide(x: VehicleExceptionOut, decision: string) {
    setError(""); setNotice("");
    try { await post(`/vehicle-exceptions/${x.id}/decision`, { decision }); setNotice(t(`veh.done.${decision}`)); load(); }
    catch (e) { setError(errText(e)); }
  }
  return (
    <>
      <Link to="/paza" className="muted small">← {t("sec.title")}</Link>
      <h1>{t("sec.vehicles")}</h1>
      <p className="muted small">{t("veh.help")}</p>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      <form className="card" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true); setError(""); setNotice("");
        try { await post("/vehicle-exceptions", f); setNotice(t("veh.sent")); setF({ ...f, vehicle_registration: "", reason: "" }); load(); }
        catch (err) { setError(errText(err)); } finally { setBusy(false); }
      }}>
        <h2>{t("veh.request")}</h2>
        <label htmlFor="er">{t("gate.registration")}</label>
        <input id="er" value={f.vehicle_registration} onChange={set("vehicle_registration")} autoCapitalize="characters" />
        <label htmlFor="ers">{t("veh.reason")}</label>
        <textarea id="ers" rows={2} value={f.reason} onChange={set("reason")} />
        <div className="grid2">
          <div><label htmlFor="ef">{t("price.validFrom")}</label><input id="ef" type="date" value={f.valid_from} onChange={set("valid_from")} /></div>
          <div><label htmlFor="et">{t("price.validTo")}</label><input id="et" type="date" value={f.valid_to} onChange={set("valid_to")} /></div>
        </div>
        <button className="btn" disabled={busy || f.vehicle_registration.length < 4 || f.reason.trim().length < 5 || f.valid_to < f.valid_from}>{t("veh.send")}</button>
      </form>
      {!items ? <Loading /> : items.length === 0 ? <p className="muted">{t("veh.none")}</p> : (
        <div className="list">
          {items.map((x) => (
            <div key={x.id} className="card">
              <div className="row"><strong>🚗 {x.vehicle_registration}</strong><span className={`badge ${x.status === "approved" ? "ok" : x.status === "pending" ? "warn" : "bad"}`}>{t(`veh.status.${x.status}`)}</span></div>
              <div className="small">{x.employee.name} · {x.valid_from} → {x.valid_to}</div>
              <div className="muted small">{x.reason}</div>
              {x.approved_by && <div className="muted small">{t("veh.approvedBy", { name: x.approved_by.name, at: formatDateTime(x.approved_at, i18n.language) })}</div>}
              {x.can_decide && (
                <div className="actions">
                  {x.status === "pending" && <button className="btn" onClick={() => decide(x, "approved")}>{t("veh.approve")}</button>}
                  {x.status === "pending" && <button className="btn secondary" onClick={() => decide(x, "rejected")}>{t("veh.reject")}</button>}
                  {x.status === "approved" && <button className="btn secondary" onClick={() => decide(x, "revoked")}>{t("veh.revoke")}</button>}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </>
  );
}

/** Visits waiting for the person visited (Home screen). */
export function PendingVisits() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [items, setItems] = useState<VisitOut[]>([]);
  const [error, setError] = useState("");
  const load = useCallback(() => { get<VisitOut[]>("/visits?scope=pending").then(setItems).catch(() => undefined); }, []);
  useEffect(load, [load]);
  const mine = items.filter((v) => v.can_authorize);
  if (mine.length === 0) return null;
  async function decide(v: VisitOut, decision: "authorized" | "refused") {
    setError("");
    try { await post(`/visits/${v.id}/authorization`, { decision }); load(); } catch (e) { setError(errText(e)); }
  }
  return (
    <>
      <h2>🚧 {t("gate.waitingForYou", { n: mine.length })}</h2>
      <Alert kind="error">{error}</Alert>
      <div className="list">
        {mine.map((v) => (
          <div key={v.id} className="card visit">
            <strong>{v.visitor.full_name}</strong> · {v.visitor.company ?? "—"}
            <div className="small">{t(`gate.purpose.${v.purpose}`)}{v.host ? ` · ${t("gate.visits", { name: v.host.name })}` : ""}</div>
            <div className="muted small">{t("gate.since", { time: formatDateTime(v.entry_at, i18n.language) })}</div>
            <div className="actions">
              <button className="btn" onClick={() => decide(v, "authorized")}>{t("gate.authorize")}</button>
              <button className="btn secondary" onClick={() => decide(v, "refused")}>{t("gate.refuse")}</button>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
