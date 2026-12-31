import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { DEMO, get } from "../api/client";
import type {
  IncidentOut, PriceSheetOut, ReceptionOut, RemovalOut, ShiftOut, SiatdPending, SiteLive, StockDay, StockSummary, TransportSummary,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Sparkline } from "../components/Charts";
import { Guide, useGuide } from "../components/Guide";
import { Icon, type IconName } from "../components/Icon";
import { isAdmin } from "../components/Layout";
import { Loading } from "../components/ui";
import { PendingVisits } from "./GatePage";
import { entityLink, eventText, fmtKg, timeOf } from "./SitePage";
import { ACTIVE_STATUSES } from "./TransportsPage";
import { statusClass } from "./transportUtil";

type Tone = "ok" | "warn" | "bad" | "info";
interface Todo { key: string; to: string; tone: Tone; icon: IconName; title: string; sub?: string; pill: string }

const LIVE_EVERY_MS = 20000;
export const shiftHours = (s: ShiftOut) =>
  [s.planned_start, s.planned_end].map((d) => timeOf(d, "ro").replace(":00", "")).join("–");

export default function HomePage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { user, can } = useAuth();
  const [transports, setTransports] = useState<TransportSummary[] | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const [incidents, setIncidents] = useState<IncidentOut[] | null>(null);
  const [pricesPending, setPricesPending] = useState<PriceSheetOut[]>([]);
  const [pricesExpiring, setPricesExpiring] = useState<PriceSheetOut[]>([]);
  const [shift, setShift] = useState<ShiftOut | null>(null);
  const [removals, setRemovals] = useState<RemovalOut[]>([]);
  const [siatd, setSiatd] = useState<SiatdPending[]>([]);
  const [docs, setDocs] = useState(0);
  const [live, setLive] = useState<SiteLive | null>(null);
  const guide = useGuide();

  useEffect(() => {
    const quiet = () => undefined;
    if (can("transport.read")) {
      get<TransportSummary[]>("/transports?todo=true").then(setTransports).catch(() => setTransports([]));
      get<TransportSummary[]>(`/transports?status=${ACTIVE_STATUSES}`).then((x) => setActive(x.length)).catch(quiet);
    } else setTransports([]);
    if (can("incident.read")) get<IncidentOut[]>("/incidents?status=open").then(setIncidents).catch(quiet);
    if (can("price.approve")) get<PriceSheetOut[]>("/prices?pending=true").then((p) => setPricesPending(p.filter((s) => s.actions.includes("decide")))).catch(quiet);
    if (can("price.read")) get<PriceSheetOut[]>("/prices/expiring").then(setPricesExpiring).catch(quiet);
    if (can("shift.start_end")) get<ShiftOut | null>("/shifts/current").then(setShift).catch(quiet);
    if (can("removal.approve")) get<RemovalOut[]>("/removals?scope=pending").then((r) => setRemovals(r.filter((x) => x.actions.includes("decide")))).catch(quiet);
    else if (can("removal.gate_check")) get<RemovalOut[]>("/removals?scope=gate").then(setRemovals).catch(quiet);
    if (DEMO) return;
    if (can("reception.manage")) get<SiatdPending[]>("/siatd/pending").then(setSiatd).catch(quiet);
    if (can("documentation.approve") || can("reception.manage")) get<ReceptionOut[]>("/receptions?scope=docs").then((x) => setDocs(x.length)).catch(quiet);
  }, [can]);

  // the last events on site, kept fresh while the screen is open
  useEffect(() => {
    if (DEMO || !can("site.read")) return;
    const load = () => { if (document.visibilityState === "visible") get<SiteLive>("/site/live").then(setLive).catch(() => undefined); };
    load();
    const id = window.setInterval(load, LIVE_EVERY_MS);
    return () => window.clearInterval(id);
  }, [can]);

  if (!user) return null;

  const todo: Todo[] = [];
  if (shift && (shift.can_start || shift.status === "active")) todo.push({
    key: "shift", to: "/ture", icon: "gate", tone: shift.status === "active" ? "ok" : "warn",
    title: t(shift.status === "active" ? "home.shiftActive" : "home.shiftToStart", { post: shift.post.name }), pill: t(`shift.status.${shift.status}`),
  });
  if (siatd.length) {
    const urgent = siatd.some((x) => x.days_left <= 3);
    todo.push({
      key: "siatd", to: `/receptii/${siatd[0].reception_id}#siatd`, icon: "file", tone: urgent ? "bad" : "warn", title: t("siatd.home", { n: siatd.length }),
      sub: t("siatd.next", { code: siatd[0].reception_code, due: siatd[0].due.split("-").reverse().join(".") }), pill: t(urgent ? "home.pill.urgent" : "home.pill.wait"),
    });
  }
  (transports ?? []).forEach((x) => todo.push({
    key: x.id, to: `/transporturi/${x.id}`, icon: "truck", tone: x.open_incidents > 0 ? "bad" : statusClass(x.status) as Tone, title: x.code,
    sub: [t(`tr.status.${x.status}`), x.truck].filter(Boolean).join(" · "), pill: t(x.open_incidents > 0 ? "home.pill.urgent" : "home.pill.wait"),
  }));
  if (docs) todo.push({ key: "docs", to: "/receptii?dir=docs", icon: "file", tone: "warn", title: t("load.home", { n: docs }), pill: t("home.pill.wait") });
  if (removals.length) todo.push({
    key: "rem", to: "/iesiri", icon: "open", tone: "warn", title: t(can("removal.approve") ? "home.removalsPending" : "home.removalsGate", { n: removals.length }), pill: t("home.pill.wait"),
  });
  if (pricesPending.length) todo.push({ key: "pp", to: "/preturi", icon: "tag", tone: "warn", title: t("home.pricesPending", { n: pricesPending.length }), pill: t("home.pill.wait") });
  if (pricesExpiring.length) todo.push({ key: "pe", to: "/preturi", icon: "clock", tone: "warn", title: t("home.pricesExpiring", { n: pricesExpiring.length }), pill: t("home.pill.soon") });
  (incidents ?? []).slice(0, 5).forEach((i) => todo.push({
    key: i.id, to: `/incidente/${i.id}`, icon: "alert", tone: "bad", title: i.code,
    sub: `${t(`inc.cat.${i.category}`)}${i.source_code ? ` · ${i.source_code}` : ""}`, pill: t("home.pill.open"),
  }));

  const day = new Date().toLocaleDateString(lang === "en" ? "en-GB" : "ro-RO", { timeZone: "Europe/Bucharest", weekday: "long", day: "numeric", month: "long" });
  const guard = shift ? t("home.shiftHours", { hours: shiftHours(shift) })
    : live?.now.shift ? t("home.guardUntil", { time: timeOf(live.now.shift.until, lang) }) : "";
  const feed = (live?.feed ?? []).filter((e) => e.action !== "attachment.uploaded").slice(0, 5);

  return (
    <>
      <h1 className="hello">{t("home.hello", { name: user.full_name.replace(/\s*\(.*?\)/g, "") })}</h1>
      <p className="dateline">{day}{guard && ` · ${guard}`}</p>

      {guide.open && <Guide onClose={guide.close} />}
      {(can("stock.read") || can("stock.manage")) && <StockHero />}

      <div className="stats">
        {active !== null && <Stat to="/transporturi" icon="truck" mod="transport" n={active} label={t("home.stat.transports", { count: active })} />}
        {transports && <Stat to="#de-facut" icon="wait" mod="price" n={todo.length} label={t("home.stat.todo", { count: todo.length })} />}
        {incidents && <Stat to="/incidente" icon="alert" mod="incident" n={incidents.length} label={t("home.stat.incidents", { count: incidents.length })} />}
      </div>

      <QuickActions />

      <div className="row-between" id="de-facut"><h2>{t("home.todo")}</h2><b className="muted">{todo.length || ""}</b></div>
      {!transports ? <Loading /> : todo.length === 0 ? <div className="alert success">{t("home.nothingTodo")}</div> : (
        <div className="list">{todo.map((x) => (
          <Link key={x.key} to={x.to} className={`task ${x.tone}`}>
            <Icon n={x.icon} />
            <span className="task-text"><strong>{x.title}</strong>{x.sub && <small>{x.sub}</small>}</span>
            <span className="pill">{x.pill}</span>
          </Link>
        ))}</div>
      )}
      {can("visitor.authorize") && <PendingVisits />}

      {feed.length > 0 && <>
        <div className="row-between"><h2>{t("home.feed")}</h2><Link to="/panou" className="small">{t("live.allDay")}</Link></div>
        <ol className="timeline">{feed.map((e, i) => {
          const link = entityLink(e);
          const text = <>{eventText(t, e)}{e.code ? <> · {e.code}</> : null}</>;
          return <li key={`${e.at}-${i}`} className={i === 0 ? "now" : ""}><span className="t">{timeOf(e.at, lang)}</span><span>{link ? <Link to={link}>{text}</Link> : text}</span></li>;
        })}</ol>
      </>}

      {!guide.open && <button className="linkish guide-again" onClick={guide.show}><Icon n="help" /> {t("guide.again")}</button>}
    </>
  );
}

function Stat({ to, icon, mod, n, label }: { to: string; icon: IconName; mod: string; n: number; label: string }) {
  const body = <><span className="stat-ic"><Icon n={icon} /></span><b>{n}</b><span>{label}</span></>;
  return to.startsWith("#")
    ? <a href={to} data-mod={mod} className="stat" onClick={(e) => { e.preventDefault(); document.querySelector(to)?.scrollIntoView({ behavior: "smooth" }); }}>{body}</a>
    : <Link to={to} data-mod={mod} className="stat">{body}</Link>;
}

/** The first thing management wants to know: how much is on site, and which way it is going. */
function StockHero() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [sum, setSum] = useState<StockSummary | null>(null);
  const [days, setDays] = useState<StockDay[]>([]);
  useEffect(() => {
    if (DEMO) return;
    get<StockSummary>("/stock/summary").then(setSum).catch(() => undefined);
    get<StockDay[]>("/stock/history").then(setDays).catch(() => undefined);
  }, []);
  if (!sum) return null;
  const first = Number(days[0]?.kg ?? 0), last = Number(days[days.length - 1]?.kg ?? 0);
  const pct = first > 0 ? Math.round(((last - first) / first) * 100) : null;
  const cats = sum.groups.filter((g) => Number(g.kg) > 0).length;
  const letter = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString(lang === "en" ? "en-GB" : "ro-RO", { weekday: "short" }).replace(".", "");
  return (
    <Link to="/stoc" className="hero">
      <span className="hero-top"><span>{t("home.stockOnSite")}</span>
        {pct !== null && <span className={`trend ${pct < 0 ? "down" : ""}`} title={t("home.last7")}><Icon n={pct < 0 ? "down" : "up"} />{pct > 0 ? "+" : ""}{pct}%</span>}</span>
      <b className="hero-kg">{fmtKg(sum.total_kg, lang)}</b>
      <span className="muted">{t("home.lotsAndCats", { lots: sum.lots, cats })}</span>
      <Sparkline values={days.map((d) => Number(d.kg))} labels={days.map((d) => letter(d.day))} label={t("home.last7")} />
    </Link>
  );
}

/** The few things this person does every day as coloured buttons; the rest one line below. */
function QuickActions() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const items = ([
    { to: "/poarta", icon: "gate", label: t("home.qa.gate"), mod: "gate", show: can("visitor.register") || can("visitor.read") },
    { to: "/receptii/nou", icon: "scale", label: t("home.qa.reception"), mod: "reception", show: can("reception.manage") },
    { to: "/receptii/nou?dir=out", icon: "truck", label: t("home.qa.load"), mod: "transport", show: can("reception.manage") },
    { to: "/tratare", icon: "wrench", label: t("home.qa.treatment"), mod: "treatment", show: can("treatment.operate") },
    { to: "/stoc", icon: "stock", label: t("home.qa.stock"), mod: "stock", show: can("stock.read") || can("stock.manage") },
    { to: "/incidente/nou", icon: "alert", label: t("home.qa.problem"), mod: "incident", show: can("incident.report") },
  ] satisfies { to: string; icon: IconName; label: string; mod: string; show: boolean }[]).filter((x) => x.show);
  const more = ([
    { to: "/panou", icon: "live", label: t("live.title"), show: can("site.read") },
    { to: "/amplasament", icon: "factory", label: t("nav.site"), show: can("site.read") || can("stock.read") },
    { to: "/transporturi/nou", icon: "truck", label: t("home.qa.transport"), show: can("transport.create") },
    { to: "/preturi", icon: "tag", label: t("nav.prices"), show: can("price.read") },
    { to: "/paza", icon: "clock", label: t("nav.security"), show: can("shift.read") || can("shift.start_end") || can("removal.request") },
    { to: "/incidente", icon: "alert", label: t("nav.incidents"), show: can("incident.read") },
    { to: "/cautare", icon: "search", label: t("home.qa.search"), show: !DEMO },
    { to: "/admin", icon: "settings", label: t("home.adminShortcuts"), show: isAdmin(can) },
  ] satisfies { to: string; icon: IconName; label: string; show: boolean }[]).filter((x) => x.show);
  return (
    <>
      {items.length > 0 && <h2>{t("home.quick")}</h2>}
      <div className="quick">
        {items.map((x) => (
          <Link key={x.to} to={x.to} className="qa" data-mod={x.mod}><span className="qa-ic"><Icon n={x.icon} /></span><span>{x.label}</span></Link>
        ))}
      </div>
      <div className="chips more-links">
        {more.map((x) => <Link key={x.to} to={x.to} className="chip"><Icon n={x.icon} />{x.label}</Link>)}
      </div>
    </>
  );
}
