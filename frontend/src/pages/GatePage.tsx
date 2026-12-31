import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import type {
  RemovalOut, ShiftOut, VehicleCheck, VehicleExceptionOut, VisitOut,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, formatDateTime, useErrorText } from "../components/ui";
import { Icon, type IconName } from "../components/Icon";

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
  const tiles = ([
    { to: "/ture", icon: "clock", label: t("sec.myShift"), show: can("shift.start_end"),
      badge: shift === undefined ? "" : shift ? t(`shift.status.${shift.status}`) : t("shift.none") },
    { to: "/poarta", icon: "gate", label: t("sec.gate"), show: can("visitor.register") || can("visitor.read"),
      badge: inside ? t("gate.insideN", { n: inside.length }) : "" },
    { to: "/iesiri", icon: "stock", label: t("sec.removals"), show: can("removal.request") || can("removal.read") || can("removal.approve"),
      badge: removals.length ? String(removals.length) : "" },
    { to: "/ture", icon: "calendar", label: t("sec.planning"), show: can("shift.read") && !can("shift.start_end") },
    { to: "/poarta/exceptii", icon: "car", label: t("sec.vehicles"), show: true },
  ] satisfies { to: string; icon: IconName; label: string; show: boolean; badge?: string }[]).filter((x) => x.show);
  return (
    <>
      <h1>{t("sec.title")}</h1>
      <p className="muted small">{t("sec.help")}</p>
      <div className="list">
        {tiles.map((x) => (
          <Link key={x.to + x.label} to={x.to} className="listitem row">
            <span><Icon n={x.icon} /> <strong>{x.label}</strong></span>
            {x.badge && <span className="badge">{x.badge}</span>}
          </Link>
        ))}
      </div>
    </>
  );
}

export function VehicleCheckCard() {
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
      <label htmlFor="vcr"><Icon n="car" /> {t("gate.vehicleCheck")}</label>
      <div className="row">
        <input id="vcr" value={reg} onChange={(e) => { setReg(e.target.value); setRes(null); }} autoCapitalize="characters" placeholder="B 123 ABC" />
        <button className="btn" disabled={reg.replace(/\W/g, "").length < 4}>{t("gate.check")}</button>
      </div>
      <Alert kind="error">{error}</Alert>
      {res && (res.result === "none" ? (
        <div className="card alarm">
          <strong><Icon n="stop" /> {t("gate.noException")}</strong>
          <div className="actions">
            <Link className="btn secondary" to={`/incidente/nou?category=unauthorized_vehicle&text=${encodeURIComponent(res.registration)}`}>{t("gate.report")}</Link>
          </div>
        </div>
      ) : (
        <div className="alert success"><Icon n="done" /> {res.result === "company_vehicle" ? t("gate.companyVehicle") : t("gate.exceptionOk", { name: res.detail, to: res.valid_to })}</div>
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
              <div className="row"><strong><Icon n="car" /> {x.vehicle_registration}</strong><span className={`badge ${x.status === "approved" ? "ok" : x.status === "pending" ? "warn" : "bad"}`}>{t(`veh.status.${x.status}`)}</span></div>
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
      <h2><Icon n="gate" /> {t("gate.waitingForYou", { n: mine.length })}</h2>
      <Alert kind="error">{error}</Alert>
      <div className="list">
        {mine.map((v) => (
          <div key={v.id} className="card visit">
            <strong>{v.name}</strong> · {v.visitor?.company ?? "—"}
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
