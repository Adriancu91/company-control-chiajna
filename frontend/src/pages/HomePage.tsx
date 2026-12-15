import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { IncidentOut, PriceSheetOut, RoleOut, TransportSummary } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Loading } from "../components/ui";
import { TransportCard } from "./TransportsPage";
import { PendingVisits } from "./GatePage";
import type { RemovalOut, ShiftOut } from "../api/types";

export default function HomePage() {
  const { t, i18n } = useTranslation();
  const { user, can } = useAuth();
  const [roles, setRoles] = useState<RoleOut[]>([]);
  const [todo, setTodo] = useState<TransportSummary[] | null>(null);
  const [incidents, setIncidents] = useState<IncidentOut[]>([]);
  const [pricesPending, setPricesPending] = useState<PriceSheetOut[]>([]);
  const [pricesExpiring, setPricesExpiring] = useState<PriceSheetOut[]>([]);
  const [shift, setShift] = useState<ShiftOut | null>(null);
  const [removals, setRemovals] = useState<RemovalOut[]>([]);

  useEffect(() => {
    if (can("user.read")) get<RoleOut[]>("/roles").then(setRoles).catch(() => undefined);
    if (can("transport.read")) get<TransportSummary[]>("/transports?todo=true").then(setTodo).catch(() => setTodo([]));
    else setTodo([]);
    if (can("incident.read")) get<IncidentOut[]>("/incidents?status=open").then(setIncidents).catch(() => undefined);
    if (can("price.approve")) get<PriceSheetOut[]>("/prices?pending=true").then(setPricesPending).catch(() => undefined);
    if (can("price.read")) get<PriceSheetOut[]>("/prices/expiring").then(setPricesExpiring).catch(() => undefined);
    if (can("shift.start_end")) get<ShiftOut | null>("/shifts/current").then(setShift).catch(() => undefined);
    if (can("removal.approve")) get<RemovalOut[]>("/removals?scope=pending").then((r) => setRemovals(r.filter((x) => x.actions.includes("decide")))).catch(() => undefined);
    else if (can("removal.gate_check")) get<RemovalOut[]>("/removals?scope=gate").then(setRemovals).catch(() => undefined);
  }, [can]);

  if (!user) return null;
  const roleName = (code: string) => {
    const r = roles.find((x) => x.code === code);
    return r ? (i18n.language === "en" ? r.name_en : r.name_ro) : t(`roleName.${code}`, { defaultValue: code });
  };

  return (
    <>
      <h1>{t("home.hello", { name: user.full_name })}</h1>
      <div className="chips">{user.roles.map((r) => <span key={r} className="badge">{roleName(r)}</span>)}</div>

      <h2>{t("home.todo")}</h2>
      {!todo ? <Loading /> : todo.length === 0 ? <div className="alert success">{t("home.nothingTodo")}</div> : (
        <div className="list">{todo.map((x) => <TransportCard key={x.id} t={x} />)}</div>
      )}
      {can("site.read") && <Link className="btn block live-btn" style={{ marginTop: ".8rem" }} to="/panou">📡 {t("live.title")}</Link>}
      {can("transport.create") && <Link className="btn block" style={{ marginTop: ".8rem" }} to="/transporturi/nou">+ {t("tr.new")}</Link>}

      {shift && (shift.can_start || shift.status === "active") && (
        <Link className="listitem row" to="/ture" style={{ marginTop: ".8rem" }}>
          <span>🕒 {shift.status === "active" ? t("home.shiftActive", { post: shift.post.name }) : t("home.shiftToStart", { post: shift.post.name })}</span>
          <span className={`badge ${shift.status === "active" ? "ok" : "warn"}`}>{t(`shift.status.${shift.status}`)}</span>
        </Link>
      )}
      {removals.length > 0 && (
        <Link className="listitem row" to="/iesiri" style={{ marginTop: ".5rem" }}>
          <span>📦 {t(can("removal.approve") ? "home.removalsPending" : "home.removalsGate", { n: removals.length })}</span><span className="badge warn">⏳</span>
        </Link>
      )}
      {can("visitor.authorize") && <PendingVisits />}
      {pricesPending.some((s) => s.actions.includes("decide")) && (
        <Link className="listitem row" to="/preturi" style={{ marginTop: ".8rem" }}>
          <span>🏷 {t("home.pricesPending", { n: pricesPending.filter((s) => s.actions.includes("decide")).length })}</span><span className="badge warn">⏳</span>
        </Link>
      )}
      {pricesExpiring.length > 0 && (
        <Link className="listitem row" to="/preturi" style={{ marginTop: ".5rem" }}>
          <span>⏰ {t("home.pricesExpiring", { n: pricesExpiring.length })}</span><span className="badge warn">!</span>
        </Link>
      )}

      {incidents.length > 0 && (
        <>
          <h2>⚠ {t("home.openIncidents", { n: incidents.length })}</h2>
          <div className="list">
            {incidents.slice(0, 5).map((i) => (
              <Link key={i.id} className="listitem" to={`/incidente/${i.id}`}>
                <strong>{i.code}</strong> · {t(`inc.cat.${i.category}`)}{i.source_code ? ` · ${i.source_code}` : ""}
              </Link>
            ))}
          </div>
        </>
      )}

      <h2>{t("home.upcoming")}</h2>
      <div className="alert info">{t("home.phaseNote")}</div>
      <div className="list">
        {(["dashboard"] as const).map((m) => (
          <div key={m} className="listitem row"><span>{t(`home.modules.${m}`)}</span><span className="badge warn">⏳</span></div>
        ))}
      </div>
    </>
  );
}
