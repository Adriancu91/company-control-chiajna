import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { IncidentOut, PriceSheetOut, RoleOut, TransportSummary } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Loading } from "../components/ui";
import { Guide, useGuide } from "../components/Guide";
import { TransportCard } from "./TransportsPage";
import { PendingVisits } from "./GatePage";
import type { ReceptionOut, RemovalOut, ShiftOut, SiatdPending } from "../api/types";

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
  const guide = useGuide();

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

      {guide.open && <Guide onClose={guide.close} />}
      <QuickActions />

      <h2>{t("home.todo")}</h2>
      {!todo ? <Loading /> : todo.length === 0 ? <div className="alert success">{t("home.nothingTodo")}</div> : (
        <div className="list">{todo.map((x) => <TransportCard key={x.id} t={x} />)}</div>
      )}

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
      {can("reception.manage") && <SiatdDue />}
      {(can("documentation.approve") || can("reception.manage")) && <DocsTodo />}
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
      {!guide.open && <button className="linkish guide-again" onClick={guide.show}>❓ {t("guide.again")}</button>}
    </>
  );
}

/** The few things this person does every day, as big coloured buttons: one tap, no menus. */
function QuickActions() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const items = [
    { to: "/poarta", icon: "🚧", label: t("home.qa.gate"), mod: "gate", show: can("visitor.register") },
    { to: "/receptii/nou", icon: "⚖", label: t("home.qa.reception"), mod: "reception", show: can("reception.manage") },
    { to: "/receptii/nou?dir=out", icon: "🚛", label: t("home.qa.load"), mod: "transport", show: can("reception.manage") },
    { to: "/tratare", icon: "🔧", label: t("home.qa.treatment"), mod: "treatment", show: can("treatment.operate") },
    { to: "/stoc", icon: "📦", label: t("home.qa.stock"), mod: "stock", show: can("stock.read") || can("stock.manage") },
    { to: "/transporturi/nou", icon: "🚚", label: t("home.qa.transport"), mod: "transport", show: can("transport.create") },
    { to: "/panou", icon: "📡", label: t("live.title"), mod: "site", show: can("site.read") },
    { to: "/incidente/nou", icon: "⚠", label: t("home.qa.problem"), mod: "incident", show: can("incident.report") },
    { to: "/cautare", icon: "🔍", label: t("home.qa.search"), mod: "home", show: import.meta.env.VITE_DEMO !== "1" },
  ].filter((x) => x.show);
  if (items.length === 0) return null;
  return (
    <div className="quick">
      {items.map((x) => (
        <Link key={x.to} to={x.to} className="qa" data-mod={x.mod}>
          <span className="qa-ic" aria-hidden>{x.icon}</span>
          <span>{x.label}</span>
        </Link>
      ))}
    </div>
  );
}

/** Receipts that still have to be confirmed in SIATD: a late one can bring a fine. */
function SiatdDue() {
  const { t } = useTranslation();
  const [items, setItems] = useState<SiatdPending[]>([]);
  useEffect(() => {
    if (import.meta.env.VITE_DEMO === "1") return;
    get<SiatdPending[]>("/siatd/pending").then(setItems).catch(() => undefined);
  }, []);
  if (items.length === 0) return null;
  const urgent = items.filter((x) => x.days_left <= 3).length;
  return (
    <Link className={`listitem row ${urgent ? "urgent" : ""}`} to={`/receptii/${items[0].reception_id}#siatd`} style={{ marginTop: ".8rem" }}>
      <span>🧾 {t("siatd.home", { n: items.length })}<div className="muted small">{t("siatd.next", { code: items[0].reception_code, due: items[0].due.split("-").reverse().join(".") })}</div></span>
      <span className={`badge ${urgent ? "bad" : "warn"}`}>{urgent ? t("siatd.urgent", { n: urgent }) : "⏳"}</span>
    </Link>
  );
}

/** Loaded trucks waiting for the office to make the transport documents. */
function DocsTodo() {
  const { t } = useTranslation();
  const [n, setN] = useState(0);
  useEffect(() => {
    if (import.meta.env.VITE_DEMO === "1") return;
    get<ReceptionOut[]>("/receptions?scope=docs").then((x) => setN(x.length)).catch(() => undefined);
  }, []);
  if (!n) return null;
  return (
    <Link className="listitem row" to="/receptii?dir=docs" style={{ marginTop: ".8rem" }}>
      <span>📄 {t("load.home", { n })}</span><span className="badge warn">⏳</span>
    </Link>
  );
}
