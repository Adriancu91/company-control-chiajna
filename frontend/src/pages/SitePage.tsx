import type { TFunction } from "i18next";
import QRCode from "qrcode";
import { Fragment, useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { DEMO, api, get, post, put } from "../api/client";
import type {
  AttachmentOut, CategoryOrigin, CategoryOut, CategoryRef, CountPreview, StockCountOut, DayStatus, JournalEntry, LotDetail, LotOut, ReceptionOptions, ReceptionOut, Ref,
  SiteAlert, SiteLive, SiteNow, StockMoveLine, StockSummary, TreatmentOpOut, TreatmentOptions, ZoneOut,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthImage, PhotoInput, openAttachment } from "../components/Photo";
import { PdfButton, XLSX, downloadFile } from "../components/Pdf";
import { Alert, Loading, formatDateTime, useErrorText, Empty } from "../components/ui";
import { Donut, sliceColor } from "../components/Charts";
import { useHead } from "../components/Head";
import { Icon, type IconName } from "../components/Icon";

// ---------------------------------------------------------------- helpers

export const fmtKg = (v: string | number | null | undefined, lang = "ro") =>
  v === null || v === undefined || v === "" ? "—"
    : `${Number(v).toLocaleString(lang === "en" ? "en-GB" : "ro-RO", { maximumFractionDigits: 2 })} kg`;
export const timeOf = (iso: string, lang: string) =>
  new Date(iso).toLocaleTimeString(lang === "en" ? "en-GB" : "ro-RO", { timeZone: "Europe/Bucharest", hour: "2-digit", minute: "2-digit" });
const dayLabel = (d: string, lang: string) =>
  new Date(`${d}T12:00:00`).toLocaleDateString(lang === "en" ? "en-GB" : "ro-RO", { weekday: "long", day: "numeric", month: "long" });
const num = (s: string) => s.replace(",", ".").trim();
const lotClass = (s: string) => (s === "available" ? "ok" : s === "blocked" ? "bad" : s === "consumed" || s === "shipped" ? "" : "warn");
const CONTAINERS = ["bigbag", "pallet", "skip", "box", "container", "ibc"];
const DEDUCTIONS = ["pallets", "packaging", "wood", "foil", "cardboard", "plastic", "water", "other"];



function Back({ to, label }: { to: string; label: string }) {
  return <Link to={to} className="muted small">← {label}</Link>;
}

/** The new site pages run on the real server; the in-browser preview does not simulate them. */
function DemoNotice({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  if (!DEMO) return <>{children}</>;
  return (
    <div className="card">
      <h1>{t("site.title")}</h1>
      <Alert kind="info">{t("site.demoNotice")}</Alert>
      <a className="btn block" href="https://5-222-131-35.sslip.io/amplasament">{t("site.openServer")}</a>
    </div>
  );
}

function useLoad<T>(path: string | null, deps: unknown[] = []) {
  const errText = useErrorText();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    if (!path || DEMO) return;
    get<T>(path).then((d) => { setData(d); setError(""); }).catch((e) => setError(errText(e)));
  }, [path, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  return { data, setData, error, setError, reload: load };
}

function CatName({ c }: { c: CategoryRef }) {
  return <>{c.name}{c.waste_code ? <span className="muted small"> · {c.waste_code}</span> : null}{c.product_code ? <span className="muted small"> · {c.product_code}</span> : null}</>;
}

const CAT_KINDS = ["equipment", "component", "fraction", "other"] as const;

/** A supplier or carrier created on the spot from the reception sheet; it stays saved for next time. */
function QuickPartner({ type, onCreated, onClose }: { type: "supplier" | "carrier"; onCreated: (p: Ref) => void; onClose: () => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [f, setF] = useState({ name: "", tax_id: "", city: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function create() {
    setBusy(true); setError("");
    try { onCreated(await post<Ref>("/reception-options/partners", { type, name: f.name, tax_id: f.tax_id || null, city: f.city || null })); }
    catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }
  return (
    <div className="card quick-cat">
      <h3>{t(type === "supplier" ? "site.newSupplier" : "site.newCarrier")}</h3>
      <label htmlFor={`qp-${type}`}>{t("site.partnerName")}</label>
      <input id={`qp-${type}`} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <div className="grid2">
        <div><label htmlFor={`qp-tax-${type}`}>{t("site.taxId")}</label><input id={`qp-tax-${type}`} value={f.tax_id} onChange={(e) => setF({ ...f, tax_id: e.target.value })} /></div>
        <div><label htmlFor={`qp-city-${type}`}>{t("site.city")}</label><input id={`qp-city-${type}`} value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} /></div>
      </div>
      <p className="muted small">{t("site.savedForNext")}</p>
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button type="button" className="btn small" disabled={busy || f.name.trim().length < 2} onClick={create}>{t("site.savePartner")}</button>
        <button type="button" className="btn small secondary" onClick={onClose}>{t("common.cancel")}</button>
      </div>
    </div>
  );
}

/** A category created on the spot from the reception sheet. */
function QuickCategory({ onCreated, onClose }: { onCreated: (c: CategoryRef) => void; onClose: () => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [f, setF] = useState({ name: "", kind: "equipment", waste_code: "", product_code: "", ref_lot: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function create() {
    setBusy(true); setError("");
    try { onCreated(await post<CategoryRef>("/reception-options/categories", f)); }
    catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }
  const field = (k: "waste_code" | "product_code" | "ref_lot", label: string) => (
    <div><label htmlFor={`qc-${k}`}>{label}</label><input id={`qc-${k}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></div>
  );
  return (
    <div className="card quick-cat">
      <h3>{t("site.newCategory")}</h3>
      <label htmlFor="qc-name">{t("site.catName")}</label>
      <input id="qc-name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <label htmlFor="qc-kind">{t("site.catKind")}</label>
      <select id="qc-kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
        {CAT_KINDS.map((k) => <option key={k} value={k}>{t(`site.ckind.${k}`)}</option>)}
      </select>
      <div className="grid2">{field("waste_code", t("site.wasteCode"))}{field("product_code", t("site.productCode"))}</div>
      {field("ref_lot", t("site.refLot"))}
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button type="button" className="btn small" disabled={busy || f.name.trim().length < 2} onClick={create}>{t("site.createCategory")}</button>
        <button type="button" className="btn small secondary" onClick={onClose}>{t("common.cancel")}</button>
      </div>
    </div>
  );
}

function ZoneBar({ z }: { z: ZoneOut }) {
  const { i18n } = useTranslation();
  const pct = z.capacity_kg ? Math.min(100, (Number(z.kg) / Number(z.capacity_kg)) * 100) : null;
  return (
    <Link to={`/stoc?zone=${z.id}`} className="listitem zone">
      <div className="row"><strong>{z.name}</strong><span>{fmtKg(z.kg, i18n.language)}</span></div>
      {pct !== null && <div className={`fill ${pct > 90 ? "bad" : pct > 70 ? "warn" : ""}`}><span style={{ width: `${pct}%` }} /></div>}
      <div className="muted small">{z.lots} lot(uri) · {z.containers} recipient(e){z.capacity_kg ? ` · ${Math.round(pct ?? 0)}%` : ""}</div>
    </Link>
  );
}

// ---------------------------------------------------------------- monthly Excel report

function MonthlyReport() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <div className="card noprint">
      <h2><Icon n="chart" /> {t("site.report.title")}</h2>
      <p className="muted small">{t("site.report.help")}</p>
      <div className="row">
        <input type="month" aria-label={t("site.report.month")} value={month} onChange={(e) => setMonth(e.target.value)} />
        <button type="button" className="btn" disabled={busy || !/^\d{4}-\d{2}$/.test(month)} onClick={async () => {
          setBusy(true); setError("");
          try { await downloadFile(`/reports/monthly.xlsx?month=${month}`, `raport-${month}.xlsx`, XLSX); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
        }}><Icon n="in" /> {t("site.report.download")}</button>
      </div>
      <Alert kind="error">{error}</Alert>
    </div>
  );
}

// ---------------------------------------------------------------- hub: now on site

export default function SitePage() {
  return <DemoNotice><SiteNowView /></DemoNotice>;
}

function SiteNowView() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const { data: now, error, reload } = useLoad<SiteNow>("/site/now");
  useEffect(() => {
    const id = window.setInterval(reload, 30000);
    return () => window.clearInterval(id);
  }, [reload]);
  const links = ([
    { to: "/panou", label: t("live.short"), icon: "live", show: can("site.read") },
    { to: "/receptii", label: t("site.receptions"), icon: "scale", show: can("reception.manage") || can("stock.read") },
    { to: "/stoc", label: t("site.stock"), icon: "stock", show: can("stock.read") || can("stock.manage") },
    { to: "/tratare", label: t("site.treatment"), icon: "wrench", show: can("treatment.operate") || can("stock.read") },
    { to: "/jurnal", label: t("site.journal"), icon: "clock", show: true },
    { to: "/atentionari", label: t("site.alerts"), icon: "bell", show: true },
    { to: "/ziua", label: t("site.day"), icon: "done", show: true },
  ] satisfies { to: string; label: string; icon: IconName; show: boolean }[]).filter((x) => x.show);
  return (
    <>
      <div className="row"><h1>{t("site.now")}</h1>{now && <span className="muted small">{timeOf(now.at, i18n.language)}</span>}</div>
      <div className="hub">
        {links.map((l) => (
          <Link key={l.to} to={l.to} className="hubitem">
            <span className="ic" aria-hidden><Icon n={l.icon} /></span>{l.label}
            {l.to === "/atentionari" && now && now.alerts > 0 && <span className="badge bad">{now.alerts}</span>}
          </Link>
        ))}
      </div>
      <Alert kind="error">{error}</Alert>
      {can("site.read") && <MonthlyReport />}
      {!now ? <Loading /> : (
        <>
          {now.day_closed && <Alert kind="info">{t("site.dayClosedToday")}</Alert>}
          <div className="tiles">
            <div className="tile"><b>{now.visitors.length}</b><span>{t("site.tVisitors")}</span></div>
            <div className="tile"><b>{now.transports.length}</b><span>{t("site.tVehicles")}</span></div>
            <div className="tile"><b>{fmtKg(now.stock_kg, i18n.language)}</b><span>{t("site.tStock")}</span></div>
            <div className={`tile ${now.incidents.length ? "bad" : ""}`}><b>{now.incidents.length}</b><span>{t("site.tIncidents")}</span></div>
          </div>
          <h2>{t("site.guard")}</h2>
          {now.shift ? (
            <div className="listitem"><strong>{now.shift.guard}</strong> · {now.shift.post}
              <div className="muted small">{t("site.until", { time: timeOf(now.shift.until, i18n.language) })}</div></div>
          ) : <Alert kind="error">{t("site.noGuard")}</Alert>}
          {now.visitors.length > 0 && <>
            <h2>{t("site.visitorsInside")}</h2>
            <div className="list">{now.visitors.map((v) => (
              <div key={v.id} className="listitem row"><span>{v.name}{v.company ? <span className="muted small"> · {v.company}</span> : null}</span>
                <span className="muted small">{timeOf(v.entry_at, i18n.language)}</span></div>
            ))}</div>
          </>}
          {now.transports.length > 0 && <>
            <h2>{t("site.vehiclesOnSite")}</h2>
            <div className="list">{now.transports.map((x) => (
              <Link key={x.id} to={`/transporturi/${x.id}`} className="listitem row"><span><strong>{x.code}</strong> {x.plate ?? ""}</span>
                <span className="badge">{t(`tr.status.${x.status}`, { defaultValue: x.status })}</span></Link>
            ))}</div>
          </>}
          {(now.open_ops.length > 0 || now.draft_receptions.length > 0) && <h2>{t("site.inProgress")}</h2>}
          <div className="list">
            {now.open_ops.map((o) => (
              <Link key={o.id} to={`/tratare/${o.id}`} className="listitem row"><span><Icon n="wrench" /> <strong>{o.code}</strong> {t(`site.kind.${o.kind}`)}</span>
                <span className="small">{fmtKg(o.in_kg, i18n.language)} → {fmtKg(o.out_kg, i18n.language)}</span></Link>
            ))}
            {now.draft_receptions.map((r) => (
              <Link key={r.id} to={`/receptii/${r.id}`} className="listitem row"><span><Icon n="scale" /> <strong>{r.name}</strong></span><span className="badge warn">{t("site.rstatus.draft")}</span></Link>
            ))}
          </div>
          <h2>{t("site.zones")}</h2>
          <div className="list">{now.zones.filter((z) => Number(z.kg) > 0 || z.capacity_kg).map((z) => <ZoneBar key={z.id} z={z} />)}</div>
          {now.blocked_lots > 0 && <Link to="/stoc?status=blocked" className="listitem row" style={{ marginTop: ".5rem" }}><span><Icon n="stop" /> {t("site.blockedLots", { n: now.blocked_lots })}</span></Link>}
        </>
      )}
    </>
  );
}

// ---------------------------------------------------------------- receptions

export function ReceptionsPage() {
  return <DemoNotice><ReceptionsList /></DemoNotice>;
}

const recClass = (s: string) => (s === "finalized" ? "ok" : s === "cancelled" ? "bad" : "warn");

function ReceptionsList() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const dir = (params.get("dir") ?? "in") as "in" | "out" | "docs";
  const [scope, setScope] = useState<"recent" | "today" | "draft">("today");
  const url = dir === "docs" ? "/receptions?scope=docs" : `/receptions?scope=${scope}&direction=${dir}`;
  const { data, error } = useLoad<ReceptionOut[]>(url, [url]);
  const office = can("documentation.approve") || can("reception.manage");
  return (
    <>
      <Back to="/amplasament" label={t("site.title")} />
      <div className="row"><h1>{t(dir === "in" ? "site.receptions" : "load.title")}</h1>
        {can("reception.manage") && dir !== "docs" && <Link className="btn small" to={dir === "out" ? "/receptii/nou?dir=out" : "/receptii/nou"}>＋ {t(dir === "out" ? "load.new" : "site.newReception")}</Link>}</div>
      <div className="gate-big three dirtabs">
        <button className={`bigbtn small ${dir === "in" ? "on" : ""}`} data-mod="reception" onClick={() => setParams({ dir: "in" }, { replace: true })}><span><Icon n="in" /></span>{t("load.tabIn")}</button>
        <button className={`bigbtn small ${dir === "out" ? "on" : ""}`} data-mod="transport" onClick={() => setParams({ dir: "out" }, { replace: true })}><span><Icon n="out" /></span>{t("load.tabOut")}</button>
        {office && <button className={`bigbtn small ${dir === "docs" ? "on" : ""}`} data-mod="price" onClick={() => setParams({ dir: "docs" }, { replace: true })}><span><Icon n="file" /></span>{t("load.tabDocs")}</button>}
      </div>
      <p className="muted small">{t(dir === "in" ? "site.receptionsHelp" : dir === "out" ? "load.help" : "load.docsHelp")}</p>
      {dir !== "docs" && <div className="chips">{(["today", "draft", "recent"] as const).map((s) => (
        <button key={s} className={`chip ${scope === s ? "on" : ""}`} onClick={() => setScope(s)}>{t(`site.rscope.${s}`)}</button>
      ))}</div>}
      <Alert kind="error">{error}</Alert>
      {!data ? <Loading /> : data.length === 0 ? <Empty icon="scale" text={t("empty.receptions")} hint={can("reception.manage") ? t("empty.receptionsHint") : undefined} /> : (
        <div className="list" style={{ marginTop: ".6rem" }}>{data.map((r) => (
          <Link key={r.id} to={`/receptii/${r.id}`} className="listitem">
            <div className="row"><strong><Icon n={r.direction === "out" ? "out" : "in"} /> {r.code}</strong><span className="chips">
              {r.direction === "out" && r.status === "finalized" && !r.docs_done_at && <span className="badge warn">{t("load.docsTodo")}</span>}
              <span className={`badge ${recClass(r.status)}`}>{t(`site.rstatus.${r.status}`)}</span></span></div>
            <div className="small">{r.partner.name} · {r.vehicle_plate ?? "—"} · {fmtKg(r.check.lines_kg, i18n.language)}</div>
            <div className="muted small">{formatDateTime(r.created_at, i18n.language)}{!r.check.ok && <> · <Icon n="alert" /> {t("site.diffOver")}</>}</div>
          </Link>
        ))}</div>
      )}
    </>
  );
}

interface LineForm { category_id: string; kg: string; pieces: string; zone_id: string; container_type: string }
interface RecForm {
  partner_id: string; carrier_id: string; transport_id: string; vehicle_plate: string; driver_name: string; gross_kg: string; tare_kg: string;
  ticket_number: string; notes: string; deductions: { kind: string; kg: string }[]; lines: LineForm[];
}

function recBody(f: RecForm, out = false) {
  const n = (s: string) => (s.trim() ? num(s) : null);
  return {
    partner_id: f.partner_id, carrier_id: f.carrier_id || null, transport_id: f.transport_id || null, vehicle_plate: f.vehicle_plate || null,
    driver_name: f.driver_name || null, gross_kg: n(f.gross_kg), tare_kg: n(f.tare_kg), ticket_number: f.ticket_number || null,
    notes: f.notes || null, deductions: f.deductions.filter((d) => Number(num(d.kg)) > 0).map((d) => ({ kind: d.kind, kg: num(d.kg) })),
    lines: f.lines.filter((l) => l.category_id && Number(num(l.kg)) > 0).map((l) => ({
      category_id: l.category_id, kg: num(l.kg), pieces: l.pieces.trim() ? Number(l.pieces) : null, zone_id: out ? null : l.zone_id,
      container_type: out ? null : l.container_type || null,
    })),
  };
}

function ReceptionForm({ initial, onSaved, direction = "in" }: { initial: ReceptionOut | null; onSaved: (r: ReceptionOut) => void; direction?: "in" | "out" }) {
  const out = (initial?.direction ?? direction) === "out";
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const nav = useNavigate();
  const { data: opt } = useLoad<ReceptionOptions>("/reception-options");
  const [f, setF] = useState<RecForm | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [extraCats, setExtraCats] = useState<CategoryRef[]>([]);
  const [newCatFor, setNewCatFor] = useState<number | null>(null);
  const [extraPartners, setExtraPartners] = useState<{ supplier: Ref[]; carrier: Ref[] }>({ supplier: [], carrier: [] });
  const [newPartner, setNewPartner] = useState<"supplier" | "carrier" | null>(null);
  useEffect(() => {
    if (!opt || f) return;
    const emptyLine = (): LineForm => ({ category_id: "", kg: "", pieces: "", zone_id: opt.default_zone_id ?? opt.zones[0]?.id ?? "", container_type: "" });
    setF(initial ? {
      partner_id: initial.partner.id, carrier_id: initial.carrier?.id ?? "", transport_id: initial.transport?.id ?? "", vehicle_plate: initial.vehicle_plate ?? "",
      driver_name: initial.driver_name ?? "", gross_kg: initial.gross_kg ?? "", tare_kg: initial.tare_kg ?? "",
      ticket_number: initial.ticket_number ?? "", notes: initial.notes ?? "", deductions: initial.deductions,
      lines: initial.lines.length ? initial.lines.map((l) => ({ category_id: l.category.id, kg: l.kg, pieces: l.pieces?.toString() ?? "", zone_id: l.zone?.id ?? "", container_type: l.container_type ?? "" })) : [emptyLine()],
    } : { partner_id: "", carrier_id: "", transport_id: "", vehicle_plate: "", driver_name: "", gross_kg: "", tare_kg: "", ticket_number: "", notes: "", deductions: [], lines: [emptyLine()] });
  }, [opt, initial, f]);
  if (!opt || !f) return <Loading />;
  const set = (patch: Partial<RecForm>) => setF({ ...f, ...patch });
  const setLine = (i: number, patch: Partial<LineForm>) => set({ lines: f.lines.map((l, n) => (n === i ? { ...l, ...patch } : l)) });
  const net = f.gross_kg && f.tare_kg ? Number(num(f.gross_kg)) - Number(num(f.tare_kg)) : null;
  const linesKg = f.lines.reduce((s, l) => s + (Number(num(l.kg)) || 0), 0);
  const dedKg = f.deductions.reduce((s, d) => s + (Number(num(d.kg)) || 0), 0);

  async function save(e: FormEvent, finish = false) {
    e.preventDefault();
    const bad = f!.lines.findIndex((l) => !l.category_id || !(Number(num(l.kg)) > 0));
    if (bad >= 0) {
      const l = f!.lines[bad];
      setError(t(!l.category_id ? "site.category_missing" : "site.kg_missing", { n: bad + 1 }));
      return;
    }
    setBusy(true); setError("");
    try {
      const body = { ...recBody(f!, out), direction: out ? "out" : "in" };
      const r = initial ? await put<ReceptionOut>(`/receptions/${initial.id}`, { ...body, version: initial.version })
        : await post<ReceptionOut>("/receptions", body);
      if (finish && r.blocking.length === 0) {
        // one tap: saved and finished; if finishing fails the saved sheet opens with the reason
        try { onSaved(await post<ReceptionOut>(`/receptions/${r.id}/finalize`, { version: r.version })); return; } catch { /* shown on the sheet */ }
      }
      onSaved(r);
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }

  return (
    <form className="card" onSubmit={save}>
      <label htmlFor="fv">{t("site.plate")}</label>
      <input id="fv" list="recent-plates" autoComplete="off" value={f.vehicle_plate} onChange={(e) => {
        const plate = e.target.value.toUpperCase();
        const known = opt.recent_vehicles.find((v) => v.plate === plate.replace(/[^A-Z0-9]/g, ""));
        // a truck that came before brings back its client/supplier, driver and carrier
        set({ vehicle_plate: plate, ...(known ? {
          partner_id: f.partner_id || known.partner_id || "", driver_name: f.driver_name || known.driver_name || "", carrier_id: f.carrier_id || known.carrier_id || "",
        } : {}) });
      }} />
      <datalist id="recent-plates">{opt.recent_vehicles.map((v) => <option key={v.plate} value={v.plate}>{v.driver_name ?? ""}</option>)}</datalist>
      <label htmlFor="fp">{t(out ? "load.client" : "site.partner")}</label>
      <select id="fp" value={f.partner_id} onChange={(e) => set({ partner_id: e.target.value })} required>
        <option value="">—</option>{[...opt.partners, ...extraPartners.supplier].map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
      {newPartner === "supplier" ? (
        <QuickPartner type="supplier" onClose={() => setNewPartner(null)} onCreated={(p) => {
          setExtraPartners({ ...extraPartners, supplier: [...extraPartners.supplier, p] }); set({ partner_id: p.id }); setNewPartner(null);
        }} />
      ) : <button type="button" className="link small" onClick={() => setNewPartner("supplier")}>＋ {t("site.newSupplier")}</button>}
      <h2>{t("site.weighing")}</h2>
      <div className="grid2">
        <div><label htmlFor="fg">{t("site.gross")}</label><input id="fg" inputMode="decimal" value={f.gross_kg} onChange={(e) => set({ gross_kg: e.target.value })} /></div>
        <div><label htmlFor="fta">{t("site.tare")}</label><input id="fta" inputMode="decimal" value={f.tare_kg} onChange={(e) => set({ tare_kg: e.target.value })} /></div>
      </div>
      <p className="muted small">{t("site.truckNet")}: <strong>{net === null ? "—" : fmtKg(net, i18n.language)}</strong></p>
      {out && <>
      <h2>{t("site.deductions")}</h2>
      {f.deductions.map((d, i) => (
        <div key={i} className="grid2">
          <select aria-label={t("site.deduction")} value={d.kind} onChange={(e) => set({ deductions: f.deductions.map((x, n) => (n === i ? { ...x, kind: e.target.value } : x)) })}>
            {DEDUCTIONS.map((k) => <option key={k} value={k}>{t(`site.ded.${k}`)}</option>)}
          </select>
          <input aria-label="kg" inputMode="decimal" value={d.kg} onChange={(e) => set({ deductions: f.deductions.map((x, n) => (n === i ? { ...x, kg: e.target.value } : x)) })} />
        </div>
      ))}
      {out && <p className="muted small">{t("load.dedHelp")}</p>}
      <button type="button" className="btn small secondary" onClick={() => set({ deductions: [...f.deductions, { kind: out ? "pallets" : "wood", kg: "" }] })}>＋ {t(out ? "load.addDed" : "site.addDeduction")}</button>
      </>}
      <h2>{t(out ? "load.lines" : "site.lines")}</h2>
      {f.lines.map((l, i) => (
        <div key={i} className="card removal-item">
          <label htmlFor={`lc${i}`}>{t("site.category")} {i + 1}</label>
          <select id={`lc${i}`} value={l.category_id} onChange={(e) => setLine(i, { category_id: e.target.value })}>
            <option value="">—</option>
            {[...opt.categories, ...extraCats].map((c) => <option key={c.id} value={c.id}>{c.name}{c.waste_code ? ` (${c.waste_code})` : ""}</option>)}
          </select>
          {newCatFor === i ? (
            <QuickCategory onClose={() => setNewCatFor(null)} onCreated={(c) => { setExtraCats([...extraCats, c]); setLine(i, { category_id: c.id }); setNewCatFor(null); }} />
          ) : (
            <button type="button" className="linkish small" onClick={() => setNewCatFor(i)}>＋ {t("site.newCategory")}</button>
          )}
          <label htmlFor={`lk${i}`}>kg</label><input id={`lk${i}`} inputMode="decimal" value={l.kg} onChange={(e) => setLine(i, { kg: e.target.value })} />
          {out && l.category_id && <p className="muted small">{t("load.inStock", { kg: fmtKg(opt.stock_kg?.[l.category_id] ?? 0, i18n.language) })}</p>}
          <details className="more" open={!!(l.pieces || l.container_type)}>
            <summary>{t("common.more")}</summary>
            <label htmlFor={`lp${i}`}>{t("site.pieces")}</label><input id={`lp${i}`} inputMode="numeric" value={l.pieces} onChange={(e) => setLine(i, { pieces: e.target.value.replace(/\D/g, "") })} />
          {!out && <div className="grid2">
            <div><label htmlFor={`lz${i}`}>{t("site.zone")}</label>
              <select id={`lz${i}`} value={l.zone_id} onChange={(e) => setLine(i, { zone_id: e.target.value })}>
                {!l.zone_id && <option value="">{t("site.chooseZone")}</option>}
                {opt.zones.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
              </select></div>
            <div><label htmlFor={`lt${i}`}>{t("site.container")}</label>
              <select id={`lt${i}`} value={l.container_type} onChange={(e) => setLine(i, { container_type: e.target.value })}>
                <option value="">{t("site.bulk")}</option>{CONTAINERS.map((c) => <option key={c} value={c}>{t(`site.ct.${c}`)}</option>)}
              </select></div>
          </div>}
          </details>
          {f.lines.length > 1 && <button type="button" className="btn small secondary" onClick={() => set({ lines: f.lines.filter((_, n) => n !== i) })}>{t("site.removeLine")}</button>}
        </div>
      ))}
      <button type="button" className="btn small secondary" onClick={() => set({ lines: [...f.lines, { category_id: "", kg: "", pieces: "", zone_id: opt.default_zone_id ?? opt.zones[0]?.id ?? "", container_type: "" }] })}>＋ {t("site.addLine")}</button>
      <div className="card"><div className="row"><span>{t("site.linesPlusDed")}</span><strong>{fmtKg(linesKg + dedKg, i18n.language)}</strong></div>
        {net !== null && <div className="row"><span>{t("site.diff")}</span><strong>{fmtKg(net - linesKg - dedKg, i18n.language)}</strong></div>}</div>
      <details className="more" open={!!(f.driver_name || f.carrier_id || f.transport_id || f.ticket_number || f.notes || (!out && f.deductions.length))}>
        <summary>{t("common.moreDetails")}</summary>
      <label htmlFor="fd">{t("site.driver")}</label><input id="fd" value={f.driver_name} onChange={(e) => set({ driver_name: e.target.value })} />
      <label htmlFor="fc">{t("site.carrier")}</label>
      <select id="fc" value={f.carrier_id} onChange={(e) => set({ carrier_id: e.target.value })}>
        <option value="">{t("site.carrierSame")}</option>
        {[...opt.carriers, ...extraPartners.carrier].map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
      {newPartner === "carrier" ? (
        <QuickPartner type="carrier" onClose={() => setNewPartner(null)} onCreated={(p) => {
          setExtraPartners({ ...extraPartners, carrier: [...extraPartners.carrier, p] }); set({ carrier_id: p.id }); setNewPartner(null);
        }} />
      ) : <button type="button" className="link small" onClick={() => setNewPartner("carrier")}>＋ {t("site.newCarrier")}</button>}
      {!out && opt.transports.length > 0 && <>
        <label htmlFor="ft">{t("site.transport")}</label>
        <select id="ft" value={f.transport_id} onChange={(e) => set({ transport_id: e.target.value })}>
          <option value="">{t("site.noTransport")}</option>{opt.transports.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </>}
      <label htmlFor="ftn">{t("site.ticket")}</label>
      <input id="ftn" value={f.ticket_number} onChange={(e) => set({ ticket_number: e.target.value })} />
      {!out && <>
      <h2>{t("site.deductions")}</h2>
      {f.deductions.map((d, i) => (
        <div key={i} className="grid2">
          <select aria-label={t("site.deduction")} value={d.kind} onChange={(e) => set({ deductions: f.deductions.map((x, n) => (n === i ? { ...x, kind: e.target.value } : x)) })}>
            {DEDUCTIONS.map((k) => <option key={k} value={k}>{t(`site.ded.${k}`)}</option>)}
          </select>
          <input aria-label="kg" inputMode="decimal" value={d.kg} onChange={(e) => set({ deductions: f.deductions.map((x, n) => (n === i ? { ...x, kg: e.target.value } : x)) })} />
        </div>
      ))}
      {out && <p className="muted small">{t("load.dedHelp")}</p>}
      <button type="button" className="btn small secondary" onClick={() => set({ deductions: [...f.deductions, { kind: out ? "pallets" : "wood", kg: "" }] })}>＋ {t(out ? "load.addDed" : "site.addDeduction")}</button>
      </>}
      <label htmlFor="fn">{t("site.notes")}</label>
      <textarea id="fn" rows={2} value={f.notes} onChange={(e) => set({ notes: e.target.value })} />
      </details>
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button type="button" className="btn" disabled={busy} onClick={(e) => { const form = e.currentTarget.form; if (form && !form.reportValidity()) return; void save(e, true); }}><Icon n="check" /> {t(out ? "load.doneOut" : "site.doneIn")}</button>
        <button className="btn secondary" disabled={busy}>{t("site.saveDraft")}</button>
        <button type="button" className="btn secondary" onClick={() => nav(-1)}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}

export function NewReceptionPage() {
  const { t } = useTranslation();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const out = params.get("dir") === "out";
  return (
    <DemoNotice>
      <Back to={out ? "/receptii?dir=out" : "/receptii"} label={t(out ? "load.title" : "site.receptions")} />
      <h1 data-mod={out ? "transport" : "reception"}>{t(out ? "load.new" : "site.newReception")}</h1>
      <p className="muted small">{t(out ? "load.newHelp" : "site.newReceptionHelp")}</p>
      <ReceptionForm initial={null} direction={out ? "out" : "in"} onSaved={(r) => nav(`/receptii/${r.id}`, { replace: true })} />
    </DemoNotice>
  );
}

async function uploadFor(entity: string, id: string, purpose: string, file: File) {
  const form = new FormData();
  form.append("file", file, file.name || "foto.jpg");
  form.append("entity_type", entity);
  form.append("entity_id", id);
  form.append("purpose", purpose);
  return api<AttachmentOut>("POST", "/attachments", form);
}

export function ReceptionDetailPage() {
  return <DemoNotice><ReceptionDetail /></DemoNotice>;
}

function ReceptionDetail() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const { data: r, setData, error, setError, reload } = useLoad<ReceptionOut>(`/receptions/${id}`, [id]);
  const [editing, setEditing] = useState(false);
  const [explanation, setExplanation] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  if (!r) return <><Alert kind="error">{error}</Alert><Loading /></>;
  const act = async (fn: () => Promise<ReceptionOut>) => {
    setBusy(true); setError("");
    try { setData(await fn()); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  };
  if (editing) return <><h1>{r.code}</h1><ReceptionForm initial={r} onSaved={(x) => { setData(x); setEditing(false); }} /></>;
  const c = r.check;
  return (
    <>
      <Back to={r.direction === "out" ? "/receptii?dir=out" : "/receptii"} label={t(r.direction === "out" ? "load.title" : "site.receptions")} />
      <div className="row" data-mod={r.direction === "out" ? "transport" : "reception"}><h1><Icon n={r.direction === "out" ? "out" : "in"} /> {r.code}</h1><span className={`badge ${recClass(r.status)}`}>{t(`site.rstatus.${r.status}`)}</span></div>
      <div className="card printable">
        <div className="print-only"><h2>{t("site.receptionSheet")} {r.code}</h2></div>
        <dl className="kv">
          <dt>{t("site.dayLbl")}</dt><dd>{r.day}</dd>
          <dt>{t(r.direction === "out" ? "load.client" : "site.partner")}</dt><dd>{r.partner.name}</dd>
          {r.carrier && <><dt>{t("site.carrier")}</dt><dd>{r.carrier.name}</dd></>}
          {r.transport && <><dt>{t("site.transport")}</dt><dd><Link to={`/transporturi/${r.transport.id}`}>{r.transport.name}</Link></dd></>}
          <dt>{t("site.plate")}</dt><dd>{r.vehicle_plate ?? "—"}</dd>
          <dt>{t("site.driver")}</dt><dd>{r.driver_name ?? "—"}</dd>
          <dt>{t("site.gross")}</dt><dd>{fmtKg(r.gross_kg, i18n.language)}</dd>
          <dt>{t("site.tare")}</dt><dd>{fmtKg(r.tare_kg, i18n.language)}</dd>
          <dt>{t("site.truckNet")}</dt><dd><strong>{fmtKg(c.truck_net_kg, i18n.language)}</strong></dd>
          <dt>{t("site.ticket")}</dt><dd>{r.ticket_number ?? "—"}</dd>
        </dl>
        <table className="tbl">
          <thead><tr><th>#</th><th>{t("site.category")}</th><th>kg</th><th>{t("site.zone")}</th><th>{t("site.lot")}</th></tr></thead>
          <tbody>
            {r.lines.map((l) => (
              <tr key={l.id}><td>{l.line_no}</td><td><CatName c={l.category} />{l.pieces ? ` · ${l.pieces} buc` : ""}{l.container_type ? ` · ${t(`site.ct.${l.container_type}`)}` : ""}</td>
                <td>{fmtKg(l.kg, i18n.language)}{l.short_kg && <div className="small warn-text"><Icon n="alert" /> {t("load.short", { kg: fmtKg(l.short_kg, i18n.language) })}</div>}</td><td>{l.zone?.name ?? "—"}</td><td>{l.lot ? <Link to={`/stoc/${l.lot.id}`}>{l.lot.name}</Link> : "—"}</td></tr>
            ))}
            {r.deductions.map((d, i) => <tr key={`d${i}`} className="muted"><td /><td>{t("site.deduction")}: {t(`site.ded.${d.kind}`)}</td><td>{fmtKg(d.kg, i18n.language)}</td><td /><td /></tr>)}
          </tbody>
        </table>
        <div className={`row ${c.ok ? "" : "bad"}`}><span>{t("site.diff")}</span>
          <strong>{fmtKg(c.diff_kg, i18n.language)} {c.limit_kg && <span className="muted small">({t("site.limit")} {fmtKg(c.limit_kg, i18n.language)})</span>}</strong></div>
        {r.diff_explanation && <p className="small">{t("site.explanation")}: {r.diff_explanation}</p>}
        {r.notes && <p className="small">{r.notes}</p>}
        <p className="muted small">{t("site.createdBy", { name: r.created_by.name, at: formatDateTime(r.created_at, i18n.language) })}
          {r.finalized_by && <> · {t("site.finalizedBy", { name: r.finalized_by.name, at: formatDateTime(r.finalized_at, i18n.language) })}</>}</p>
        <div className="print-only sign"><span>{t("site.signReceiver")}</span><span>{t("site.signDriver")}</span></div>
      </div>
      {r.direction === "out" && r.status === "finalized" && <DocsCard r={r} onDone={setData} />}
      {r.status !== "cancelled" && <PhotoSlots r={r} onUploaded={reload} />}
      {r.incidents.map((i) => <Link key={i.id} to={`/incidente/${i.id}`} className="listitem row"><span><Icon n="alert" /> {i.code}</span><span className="badge bad">{t(`inc.cat.${i.category}`, { defaultValue: i.category })}</span></Link>)}
      {r.attachments.some((a) => !SLOT_PURPOSES.has(a.purpose)) && <div className="list">{r.attachments.filter((a) => !SLOT_PURPOSES.has(a.purpose)).map((a) => (
        <button key={a.id} className="listitem file" onClick={() => openAttachment(a.id)}><Icon n="clip" /> {a.original_filename ?? a.purpose}</button>
      ))}</div>}
      {r.cancel_reason && <Alert kind="info">{t("site.cancelled")}: {r.cancel_reason}</Alert>}
      <Alert kind="error">{error}</Alert>
      {r.actions.includes("finalize") && (
        <div className="card">
          {r.blocking.map((b) => <div key={b} className="small bad">• {t(`site.block.${b}`)}</div>)}
          {(r.warnings ?? []).filter((w) => w !== "diff_explanation_missing").map((w) => <div key={w} className="small warn-text">• {t(`site.warn.${w}`)}</div>)}
          {!c.ok && <>
            <label htmlFor="fx">{t("site.explainDiff")}</label>
            <textarea id="fx" rows={2} value={explanation} onChange={(e) => setExplanation(e.target.value)} />
          </>}
          <div className="actions">
            <button className="btn" disabled={busy || r.blocking.length > 0}
              onClick={() => act(() => post(`/receptions/${r.id}/finalize`, { version: r.version, diff_explanation: explanation || null }))}>{t("site.finalize")}</button>
            <button className="btn secondary" disabled={busy} onClick={() => setEditing(true)}>{t("site.edit")}</button>
          </div>
          <label htmlFor="fcr">{t("site.cancelReason")}</label>
          <input id="fcr" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn small danger" disabled={busy || reason.trim().length < 3} onClick={() => act(() => post(`/receptions/${r.id}/cancel`, { version: r.version, reason }))}>{t("site.cancel")}</button>
        </div>
      )}
      {r.siatd && <SiatdCard r={r} onDone={reload} />}
      {r.status === "finalized" && <PdfButton path={`/receptions/${r.id}/pdf`} filename={`${r.code}.pdf`} label={t("site.pdf")} />}
    </>
  );
}

const SLOTS = {
  out: [
    { purpose: "load_tare", icon: "scale", many: false },
    { purpose: "load_gross", icon: "scale", many: false },
    { purpose: "plate_photo", icon: "truck", many: false },
    { purpose: "driver_docs", icon: "id", many: true },
    { purpose: "reception_photo", icon: "stock", many: true },
  ],
  in: [
    { purpose: "plate_photo", icon: "truck", many: false },
    { purpose: "seal_photo", icon: "lock", many: true },
    { purpose: "reception_photo", icon: "stock", many: true },
    { purpose: "reception_ticket", icon: "file", many: false },
  ],
} as const;
const SLOT_PURPOSES = new Set<string>([...SLOTS.out, ...SLOTS.in].map((x) => x.purpose));

/** One button per photo the person at the scale takes; what is missing shows in amber. */
function PhotoSlots({ r, onUploaded }: { r: ReceptionOut; onUploaded: () => void }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const slots = SLOTS[r.direction === "out" ? "out" : "in"];
  const canUpload = can("attachment.upload");
  const pick = (purpose: string) => {
    const input = document.createElement("input");
    input.type = "file"; input.accept = "image/*"; input.setAttribute("capture", "environment");
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) return;
      setBusy(purpose); setError("");
      uploadFor("reception", r.id, purpose, file).then(onUploaded).catch((e) => setError(errText(e))).finally(() => setBusy(""));
    };
    input.click();
  };
  return (
    <div className="card photoslots">
      <h2 style={{ marginTop: 0 }}><Icon n="camera" /> {t("load.photos")}</h2>
      <Alert kind="error">{error}</Alert>
      <div className="list">{slots.map((sl) => {
        const have = r.attachments.filter((a) => a.purpose === sl.purpose);
        return (
          <div key={sl.purpose} className={`listitem slot ${have.length ? "done" : "todo"}`}>
            <div className="row-between">
              <span><span aria-hidden><Icon n={sl.icon} /></span> <strong>{t(`load.p.${sl.purpose}`)}</strong> {have.length ? <span className="badge ok"><Icon n="check" /> {have.length}</span> : <span className="badge warn">{t("load.missing")}</span>}</span>
              {canUpload && (sl.many || have.length === 0) && <button type="button" className="btn small" disabled={!!busy} onClick={() => pick(sl.purpose)}>{busy === sl.purpose ? "…" : <><Icon n="camera" /> {have.length ? "＋" : t("load.take")}</>}</button>}
            </div>
            {have.length > 0 && <div className="thumbs">{have.map((a) => a.mime_type.startsWith("image/") ? <AuthImage key={a.id} id={a.id} alt={t(`load.p.${sl.purpose}`)} /> : <button key={a.id} className="linkish small" onClick={() => openAttachment(a.id)}><Icon n="file" /></button>)}</div>}
          </div>
        );
      })}</div>
    </div>
  );
}

/** For the office: everything needed for the transport documents, and a button once they are made. */
function DocsCard({ r, onDone }: { r: ReceptionOut; onDone: (x: ReceptionOut) => void }) {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [error, setError] = useState("");
  const missing = (r.photos_missing ?? []).filter((x) => x === "driver_docs" || x === "plate_photo");
  if (r.docs_done_at) return <div className="alert success"><Icon n="check" /> {t("load.docsDone", { name: r.docs_done_by?.name ?? "", at: formatDateTime(r.docs_done_at, i18n.language) })}</div>;
  return (
    <div className="card docs-todo">
      <h2 style={{ marginTop: 0 }}><Icon n="file" /> {t("load.docsTitle")}</h2>
      <p className="small">{t("load.docsText")}</p>
      {missing.length > 0 && <div className="alert info">{t("load.collectAtOffice", { list: missing.map((m) => t(`load.p.${m}`)).join(", ") })}</div>}
      <Alert kind="error">{error}</Alert>
      {r.actions.includes("docs_done") && <button className="btn block" onClick={() => post<ReceptionOut>(`/receptions/${r.id}/docs-done`).then(onDone).catch((e) => setError(errText(e)))}><Icon n="check" /> {t("load.markDone")}</button>}
    </div>
  );
}

/** How many days are left to confirm this receipt in SIATD, and where to write the code. */
function SiatdCard({ r, onDone }: { r: ReceptionOut; onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const s = r.siatd;
  if (!s) return null;
  const done = !!s.confirmed_at;
  const cls = done ? "ok" : s.days_left < 0 ? "bad" : s.days_left <= 3 ? "bad" : s.days_left <= 7 ? "warn" : "ok";
  return (
    <div className={`card siatd ${done ? "done" : cls}`} id="siatd">
      <div className="row-between">
        <h2 style={{ margin: 0 }}><Icon n="file" /> SIATD · {t(`siatd.flow.${s.flow}`)}</h2>
        <span className={`badge ${cls}`}>{done ? t("siatd.confirmed") : s.days_left < 0 ? t("siatd.late", { n: -s.days_left }) : t("siatd.left", { count: s.days_left })}</span>
      </div>
      {done ? (
        <p>{t("siatd.doneText", { code: s.code, at: formatDateTime(s.confirmed_at, i18n.language) })}</p>
      ) : (
        <>
          <p className="small">{t("siatd.help", { days: s.days, due: s.due.split("-").reverse().join(".") })}</p>
          {can("reception.manage") && <>
            <label htmlFor="siatd-code">{t("siatd.codeLabel")}</label>
            <input id="siatd-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="ex. 123456" />
            <Alert kind="error">{error}</Alert>
            <button className="btn block" style={{ marginTop: ".6rem" }} disabled={busy || code.trim().length < 3}
              onClick={() => { setBusy(true); setError(""); post(`/receptions/${r.id}/siatd`, { code: code.trim() }).then(onDone).catch((e) => setError(errText(e))).finally(() => setBusy(false)); }}>
              <Icon n="check" /> {t("siatd.confirm")}
            </button>
          </>}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- stock

export function StockPage() {
  return <DemoNotice><StockView /></DemoNotice>;
}

type StockTab = "cats" | "lots" | "moves";

function StockView() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const zone = params.get("zone") ?? "";
  const status = params.get("status") ?? "on_site";
  // links that ask for certain lots (blocked, one status) open straight on the lots
  const tab = (params.get("tab") ?? (params.get("status") ? "lots" : "cats")) as StockTab;
  const { data: sum } = useLoad<StockSummary>(`/stock/summary${zone ? `?zone_id=${zone}` : ""}`, [zone]);
  const { data: lots, error } = useLoad<LotOut[]>(tab === "lots" ? `/stock/lots?status=${status}${zone ? `&zone_id=${zone}` : ""}` : null, [zone, status, tab]);
  const [code, setCode] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const setP = (patch: Record<string, string>) => {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) if (v) p.set(k, v); else p.delete(k);
    setParams(p, { replace: true });
  };
  useHead(t("site.stock"), t("site.placeName"));
  const groups = [...(sum?.groups ?? [])].sort((a, b) => Number(b.kg) - Number(a.kg));
  const inStock = groups.filter((g) => Number(g.kg) > 0);
  const slices = inStock.length <= 6 ? inStock.map((g) => ({ name: g.category.name, value: Number(g.kg) }))
    : [...inStock.slice(0, 5).map((g) => ({ name: g.category.name, value: Number(g.kg) })), { name: t("site.otherCats"), value: inStock.slice(5).reduce((s, g) => s + Number(g.kg), 0) }];
  const max = Math.max(1, ...groups.map((g) => Number(g.kg)));
  return (
    <>
      <h1 className="sr-only">{t("site.stock")}</h1>
      {sum && <div className="stock-top">
        <b>{fmtKg(sum.total_kg, lang)}</b>
        <span className="muted">{t("site.availableIn", { n: sum.lots })}</span>
      </div>}
      <div className="seg" role="tablist">{(["cats", "lots", "moves"] as const).map((k) => (
        <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setP({ tab: k, ...(k === "lots" ? {} : { status: "" }) })}>{t(`site.tab.${k}`)}</button>
      ))}</div>
      {sum && tab !== "moves" && <div className="chips zones">
        <button className={`chip ${!zone ? "on" : ""}`} onClick={() => setP({ zone: "" })}>{t("site.allZones")}</button>
        {sum.zones.filter((z) => z.lots > 0 || z.id === zone).map((z) => <button key={z.id} className={`chip ${zone === z.id ? "on" : ""}`} onClick={() => setP({ zone: z.id })}>{z.name}</button>)}
      </div>}

      {tab === "cats" && (!sum ? <Loading /> : <>
        {inStock.length === 0 ? <Empty icon="stock" text={t("site.noStock")} hint={t("empty.lotsHint")} />
          : <div className="card"><Donut items={slices} center={String(inStock.length)} sub={t("site.categoriesN")} /></div>}
        {(Number(sum.blocked_kg) > 0 || Number(sum.estimated_kg ?? 0) > 0) && <div className="tiles">
          {Number(sum.blocked_kg) > 0 && <button className="tile held" onClick={() => setP({ tab: "lots", status: "held" })}><b>{fmtKg(sum.blocked_kg, lang)}</b><span>{t("site.held", { n: sum.blocked_lots })}</span></button>}
          {Number(sum.estimated_kg ?? 0) > 0 && <a className="tile estimated" href="#stoc-existent"><b>{fmtKg(sum.estimated_kg!, lang)}</b><span>{t("cnt.estimatedTile")}</span></a>}
        </div>}
        <div className="cats">{groups.map((g) => {
          const i = inStock.indexOf(g), blocked = Number(g.blocked_kg) + Number(g.in_treatment_kg), isOpen = open === g.category.id;
          return (
            <div key={g.category.id} className="cat">
              <button type="button" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : g.category.id)}>
                <span className="row"><strong>{g.category.name}</strong><b>{fmtKg(g.kg, lang)}</b></span>
                <span className="bar"><i style={{ width: `${(Number(g.kg) / max) * 100}%`, background: sliceColor(i < 0 ? 5 : inStock.length > 6 && i > 4 ? 5 : i) }} /></span>
                {(g.category.waste_code || blocked > 0) && <span className="muted small">{[g.category.waste_code, blocked > 0 && t("site.notFree", { kg: fmtKg(blocked, lang) })].filter(Boolean).join(" · ")}</span>}
              </button>
              {isOpen && <Origin categoryId={g.category.id} zone={zone} />}
            </div>
          );
        })}</div>
      </>)}

      {tab === "lots" && <>
        <form className="row" onSubmit={(e) => { e.preventDefault(); if (code.trim()) nav(`/stoc/cod/${encodeURIComponent(code.trim().toUpperCase())}`); }}>
          <input aria-label={t("site.scan")} placeholder={t("site.scanPh")} value={code} onChange={(e) => setCode(e.target.value)} />
          <button className="btn small">{t("site.find")}</button>
        </form>
        <div className="chips lot-filter">{["on_site", "in_stock", "held", "available", "reserved", "consumed", "shipped"].map((s) => (
          <button key={s} className={`chip ${status === s ? "on" : ""}`} onClick={() => setP({ tab: "lots", status: s === "on_site" ? "" : s })}>{t(`site.lstatus.${s}`)}</button>
        ))}</div>
        <Alert kind="error">{error}</Alert>
        {!lots ? <Loading /> : lots.length === 0 ? <Empty icon="stock" text={t("empty.lots")} hint={t("empty.lotsHint")} /> : (
          <div className="list">{lots.map((l) => <LotItem key={l.id} l={l} />)}</div>
        )}
      </>}

      {tab === "moves" && <StockMoves />}
      {sum && <ExistingStock zones={sum.zones} />}
    </>
  );
}

/** The latest movements of all lots, newest first, under the day they happened. */
function StockMoves() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { data, error } = useLoad<StockMoveLine[]>("/stock/moves");
  if (!data) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  if (data.length === 0) return <Empty icon="stock" text={t("site.noMoves")} />;
  const dayOf = (iso: string) => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Europe/Bucharest" });
  const days = [...new Set(data.map((m) => dayOf(m.at)))];
  return <>{days.map((d) => (
    <Fragment key={d}>
      <h2 className="audit-day">{dayLabel(d, lang)}</h2>
      <ol className="timeline">{data.filter((m) => dayOf(m.at) === d).map((m) => (
        <li key={m.id}><span className="t">{timeOf(m.at, lang)}</span>
          <span>{t(`site.move.${m.action}`, { defaultValue: m.action })} · <strong>{fmtKg(m.kg, lang)}</strong> {m.category}
            <div className="muted small"><Link to={`/stoc/${m.lot_id}`}>{m.lot_code}</Link>{m.ref ? ` · ${m.ref}` : ""} · {m.who}</div></span></li>
      ))}</ol>
    </Fragment>
  ))}</>;
}

/** Stock that was already on site: typed in as an estimate, then corrected by counting one pile at a time. */
function ExistingStock({ zones }: { zones: ZoneOut[] }) {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [cats, setCats] = useState<CategoryOut[]>([]);
  const [mode, setMode] = useState<"" | "opening" | "count">("");
  const [f, setF] = useState({ category_id: "", zone_id: "", kg: "", note: "" });
  const [prev, setPrev] = useState<CountPreview | null>(null);
  const [hist, setHist] = useState<StockCountOut[]>([]);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [busy, setBusy] = useState(false);
  const manage = can("stock.manage");
  const loadHist = useCallback(() => { get<StockCountOut[]>("/stock/counts?limit=10").then(setHist).catch(() => undefined); }, []);
  useEffect(() => {
    loadHist();
    if (manage) get<CategoryOut[]>("/cargo-categories").then((c) => setCats(c.filter((x) => x.active))).catch(() => undefined);
  }, [manage, loadHist]);
  useEffect(() => {
    setPrev(null);
    if (mode === "count" && f.category_id && f.zone_id)
      get<CountPreview>(`/stock/count-preview?zone_id=${f.zone_id}&category_id=${f.category_id}`).then(setPrev).catch(() => undefined);
  }, [mode, f.category_id, f.zone_id]);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setMsg({ error: "", ok: "" });
    try {
      if (mode === "opening") {
        await post("/stock/opening", { category_id: f.category_id, zone_id: f.zone_id, kg: f.kg.replace(",", "."), note: f.note || null, estimated: true });
        setMsg({ error: "", ok: t("cnt.openingDone") });
      } else {
        const c = await post<StockCountOut>("/stock/counts", { category_id: f.category_id, zone_id: f.zone_id, counted_kg: f.kg.replace(",", "."), note: f.note || null });
        setMsg({ error: "", ok: t("cnt.countDone", { diff: fmtKg(c.diff_kg, i18n.language) }) });
        loadHist();
      }
      setF({ ...f, kg: "", note: "" });
      window.setTimeout(() => window.location.reload(), 1200);
    } catch (err) { setMsg({ error: errText(err), ok: "" }); } finally { setBusy(false); }
  };
  if (!manage && hist.length === 0) return null;
  return (
    <div className="card" id="stoc-existent" style={{ marginTop: "1.2rem" }}>
      <h2 style={{ marginTop: 0 }}><Icon n="calc" /> {t("cnt.title")}</h2>
      <p className="muted small">{t("cnt.help")}</p>
      {manage && <div className="gate-big two">
        <button type="button" className={`bigbtn small ${mode === "opening" ? "on" : ""}`} onClick={() => setMode(mode === "opening" ? "" : "opening")}><span><Icon n="inbox" /></span>{t("cnt.opening")}</button>
        <button type="button" className={`bigbtn small ${mode === "count" ? "on" : ""}`} onClick={() => setMode(mode === "count" ? "" : "count")}><span><Icon n="scale" /></span>{t("cnt.count")}</button>
      </div>}
      {mode && (
        <form onSubmit={submit}>
          <p className="small">{t(mode === "opening" ? "cnt.openingHelp" : "cnt.countHelp")}</p>
          <label htmlFor="cc">{t("site.category")}</label>
          <select id="cc" required value={f.category_id} onChange={(e) => setF({ ...f, category_id: e.target.value })}>
            <option value="">—</option>{cats.map((c) => <option key={c.id} value={c.id}>{i18n.language === "en" ? c.name_en : c.name_ro}{c.waste_code ? ` (${c.waste_code})` : ""}</option>)}
          </select>
          <label htmlFor="cz">{t("site.zone")}</label>
          <select id="cz" required value={f.zone_id} onChange={(e) => setF({ ...f, zone_id: e.target.value })}>
            <option value="">—</option>{zones.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
          </select>
          {prev && <div className="alert info">{t("cnt.appSays", { kg: fmtKg(prev.system_kg, i18n.language), n: prev.lots })}{Number(prev.estimated_kg) > 0 ? ` ${t("cnt.ofEstimated", { kg: fmtKg(prev.estimated_kg, i18n.language) })}` : ""}</div>}
          <label htmlFor="ck">{t(mode === "opening" ? "cnt.estimatedKg" : "cnt.countedKg")}</label>
          <input id="ck" className="biginput" inputMode="decimal" required value={f.kg} onChange={(e) => setF({ ...f, kg: e.target.value })} />
          <label htmlFor="cn">{t("cnt.note")}</label>
          <input id="cn" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder={t("cnt.notePh")} />
          <Alert kind="error">{msg.error}</Alert>
          <button className="btn block bignext" disabled={busy || !f.kg || !f.category_id || !f.zone_id}>{t(mode === "opening" ? "cnt.saveOpening" : "cnt.saveCount")}</button>
        </form>
      )}
      <Alert kind="success">{msg.ok}</Alert>
      {hist.length > 0 && <>
        <h3>{t("cnt.history")}</h3>
        <div className="list">{hist.map((h) => {
          const d = Number(h.diff_kg);
          return (
            <div key={h.id} className="listitem">
              <div className="row"><strong>{h.category.name} · {h.zone.name}</strong>
                <span className={`badge ${d === 0 ? "ok" : Math.abs(d) <= Number(h.system_kg) * 0.02 ? "warn" : "bad"}`}>{d > 0 ? "+" : ""}{fmtKg(h.diff_kg, i18n.language)}</span></div>
              <div className="muted small">{t("cnt.histLine", { sys: fmtKg(h.system_kg, i18n.language), found: fmtKg(h.counted_kg, i18n.language), who: h.counted_by.name, at: formatDateTime(h.counted_at, i18n.language) })}{h.note ? ` · ${h.note}` : ""}</div>
            </div>
          );
        })}</div>
      </>}
    </div>
  );
}

/** Where the usable stock of one category came from: each purchase and each treatment. */
function Origin({ categoryId, zone }: { categoryId: string; zone: string }) {
  const { t, i18n } = useTranslation();
  const { data, error } = useLoad<CategoryOrigin>(`/stock/categories/${categoryId}/origin${zone ? `?zone_id=${zone}` : ""}`, [categoryId, zone]);
  if (error) return <Alert kind="error">{error}</Alert>;
  if (!data) return <Loading />;
  const docLink = (l: CategoryOrigin["lines"][number]) =>
    l.source === "reception" && l.doc_id ? `/receptii/${l.doc_id}` : l.source === "treatment" && l.doc_id ? `/tratare/${l.doc_id}` : null;
  return (
    <div className="origin">
      <div className="muted small">{t("site.origin", { kg: fmtKg(data.kg, i18n.language) })}</div>
      {data.lines.map((l, i) => {
        const link = docLink(l);
        const what = l.source === "reception" ? t("site.originBuy", { who: l.label ?? "—" })
          : l.source === "treatment" ? t("site.originTreat", { kind: (l.label ?? "").toLowerCase(), lots: l.input_lots.join(", ") || "—", count: l.input_lots.length })
          : t("site.originOpening");
        return (
          <div key={i} className="row origin-line">
            <span><strong>{fmtKg(l.kg, i18n.language)}</strong> {what}
              {l.code && <> · {link ? <Link to={link}>{l.code}</Link> : l.code}</>}
              {l.day && <span className="muted small"> · {new Date(`${l.day}T12:00:00`).toLocaleDateString(i18n.language === "en" ? "en-GB" : "ro-RO")}</span>}
              <div className="muted small">{t("site.originLots")}: {l.lots.map((x, j) => <Fragment key={x.id}>{j ? ", " : ""}<Link to={`/stoc/${x.id}`}>{x.name}</Link></Fragment>)}</div>
            </span>
          </div>
        );
      })}
    </div>
  );
}

function LotItem({ l }: { l: LotOut }) {
  const { t, i18n } = useTranslation();
  return (
    <Link to={`/stoc/${l.id}`} className="listitem">
      <div className="row"><strong>{l.code}</strong><span className="chips">{l.estimated && <span className="badge warn">{t("cnt.estimatedBadge")}</span>}<span className={`badge ${lotClass(l.status)}`}>{t(`site.lstatus.${l.status}`)}</span></span></div>
      <div className="small"><CatName c={l.category} /> · <strong>{fmtKg(l.kg, i18n.language)}</strong>{l.pieces ? ` · ${l.pieces} buc` : ""}</div>
      <div className="muted small">{l.zone.name}{l.container ? ` · ${l.container.name}` : ""}{l.source_code ? ` · ${l.source_code}` : ""}</div>
    </Link>
  );
}

export function LotByCodePage() {
  const { code } = useParams();
  const { t } = useTranslation();
  const nav = useNavigate();
  const errText = useErrorText();
  const [lots, setLots] = useState<LotOut[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (DEMO) return;
    get<LotOut[]>(`/stock/lookup?code=${encodeURIComponent(code ?? "")}`).then((x) => {
      if (x.length === 1) nav(`/stoc/${x[0].id}`, { replace: true }); else setLots(x);
    }).catch((e) => setError(errText(e)));
  }, [code]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <DemoNotice>
      <Back to="/stoc" label={t("site.stock")} />
      <h1>{code}</h1>
      <Alert kind="error">{error}</Alert>
      {lots && (lots.length === 0 ? <p className="muted">{t("site.emptyContainer")}</p> : <div className="list">{lots.map((l) => <LotItem key={l.id} l={l} />)}</div>)}
    </DemoNotice>
  );
}

export function LotDetailPage() {
  return <DemoNotice><LotDetailView /></DemoNotice>;
}

function QrLabel({ code, title, sub }: { code: string; title: string; sub: string }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    const base = window.location.href.split("#")[0].replace(/\/(stoc|tratare|receptii)\/.*$/, "/");
    const url = `${base.replace(/\/$/, "")}/stoc/cod/${encodeURIComponent(code)}`;
    QRCode.toDataURL(url, { margin: 1, width: 320 }).then(setSrc).catch(() => undefined);
  }, [code]);
  return (
    <div className="label printable">
      {src && <img src={src} alt={code} />}
      <div><strong className="code">{code}</strong><div>{title}</div><div className="muted small">{sub}</div></div>
    </div>
  );
}

function LotDetailView() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const { data: lot, error, setError, reload } = useLoad<LotDetail>(`/stock/lots/${id}`, [id]);
  const { data: zones } = useLoad<ZoneOut[]>("/site-zones");
  const [action, setAction] = useState("");
  const [zone, setZone] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [label, setLabel] = useState(false);
  if (!lot) return <><Alert kind="error">{error}</Alert><Loading /></>;
  const possible = lot.status === "available" ? ["move", "reserve", "block"] : lot.status === "reserved" ? ["move", "release"]
    : lot.status === "blocked" ? ["move", "unblock"] : [];
  async function run(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await post(`/stock/lots/${lot!.id}/action`, { action, zone_id: action === "move" ? zone : null, reason: reason || null, version: lot!.version });
      setAction(""); setReason(""); reload();
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }
  return (
    <>
      <Back to="/stoc" label={t("site.stock")} />
      <div className="row"><h1>{lot.code}</h1><span className={`badge ${lotClass(lot.status)}`}>{t(`site.lstatus.${lot.status}`)}</span></div>
      <div className="card">
        <dl className="kv">
          <dt>{t("site.category")}</dt><dd><CatName c={lot.category} /></dd>
          <dt>kg</dt><dd><strong>{fmtKg(lot.kg, i18n.language)}</strong>{lot.pieces ? ` · ${lot.pieces} buc` : ""}</dd>
          <dt>{t("site.zone")}</dt><dd>{lot.zone.name}</dd>
          <dt>{t("site.container")}</dt><dd>{lot.container?.name ?? t("site.bulk")}</dd>
          <dt>{t("site.source")}</dt><dd>{t(`site.src.${lot.source}`)} {lot.source_code ?? ""}</dd>
          {lot.parent && <><dt>{t("site.parent")}</dt><dd><Link to={`/stoc/${lot.parent.id}`}>{lot.parent.name}</Link></dd></>}
          {lot.children.length > 0 && <><dt>{t("site.children")}</dt><dd>{lot.children.map((c) => <Link key={c.id} to={`/stoc/${c.id}`}>{c.name} </Link>)}</dd></>}
          {lot.status_note && <><dt>{t("site.note")}</dt><dd>{lot.status_note}</dd></>}
        </dl>
      </div>
      <button className="btn secondary small noprint" onClick={() => setLabel(!label)}><Icon n="tag" /> {t("site.label")}</button>
      {label && <><QrLabel code={lot.container?.name ?? lot.code} title={lot.category.name} sub={`${fmtKg(lot.kg, i18n.language)} · ${lot.zone.name}`} />
        <PdfButton className="btn small" path={`/stock/lots/${lot.id}/label.pdf`} filename={`eticheta-${lot.container?.name ?? lot.code}.pdf`} label={t("site.labelPdf")} /></>}
      <Alert kind="error">{error}</Alert>
      {can("stock.manage") && possible.length > 0 && (
        <form className="card noprint" onSubmit={run}>
          <div className="chips">{possible.map((a) => <button type="button" key={a} className={`chip ${action === a ? "on" : ""}`} onClick={() => setAction(a)}>{t(`site.act.${a}`)}</button>)}</div>
          {lot.container && action && <p className="muted small">{t("site.wholeContainer", { code: lot.container.name })}</p>}
          {action === "move" && zones && (
            <><label htmlFor="mz">{t("site.zone")}</label>
              <select id="mz" value={zone} onChange={(e) => setZone(e.target.value)}><option value="">—</option>
                {zones.filter((z) => z.id !== lot.zone.id).map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}</select></>
          )}
          {action && <><label htmlFor="mr">{t(action === "reserve" ? "site.reserveFor" : "site.reason")}</label>
            <input id="mr" value={reason} onChange={(e) => setReason(e.target.value)} /></>}
          {action && <div className="actions"><button className="btn" disabled={busy || (action === "move" && !zone) || ((action === "reserve" || action === "block") && reason.trim().length < 2)}>{t("site.confirm")}</button></div>}
        </form>
      )}
      <h2>{t("site.history")}</h2>
      <div className="list">{lot.moves.map((m, i) => (
        <div key={i} className="listitem small">
          <div className="row"><strong>{t(`site.move.${m.action}`, { defaultValue: m.action })}</strong><span className="muted">{formatDateTime(m.at, i18n.language)}</span></div>
          <div>{m.user.name}{m.ref ? ` · ${m.ref}` : ""}{m.to_zone ? ` · → ${m.to_zone}` : ""}{m.kg_after && m.kg_before ? ` · ${fmtKg(m.kg_before, i18n.language)} → ${fmtKg(m.kg_after, i18n.language)}` : ""}</div>
          {m.reason && <div className="muted">{m.reason}</div>}
        </div>
      ))}</div>
    </>
  );
}

// ---------------------------------------------------------------- treatment

export function TreatmentPage() {
  return <DemoNotice><TreatmentList /></DemoNotice>;
}

const opClass = (s: string) => (s === "closed" ? "ok" : s === "cancelled" ? "bad" : "warn");

function TreatmentList() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const nav = useNavigate();
  const errText = useErrorText();
  const [scope, setScope] = useState<"today" | "open" | "recent">("today");
  const { data, error, setError } = useLoad<TreatmentOpOut[]>(`/treatment-ops?scope=${scope}`, [scope]);
  const [kind, setKind] = useState("dismantling");
  const [busy, setBusy] = useState(false);
  async function create() {
    setBusy(true);
    try { const op = await post<TreatmentOpOut>("/treatment-ops", { kind }); nav(`/tratare/${op.id}`); }
    catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }
  return (
    <>
      <Back to="/amplasament" label={t("site.title")} />
      <h1>{t("site.treatment")}</h1>
      <p className="muted small">{t("site.treatmentHelp")}</p>
      {can("treatment.operate") && (
        <div className="card">
          <label htmlFor="tk">{t("site.newOp")}</label>
          <div className="row">
            <select id="tk" value={kind} onChange={(e) => setKind(e.target.value)}>
              {["dismantling", "retreatment", "sorting"].map((k) => <option key={k} value={k}>{t(`site.kind.${k}`)}</option>)}
            </select>
            <button className="btn small" disabled={busy} onClick={create}>{t("site.start")}</button>
          </div>
          <p className="muted small">{t(`site.kindHelp.${kind}`)}</p>
        </div>
      )}
      <div className="chips">{(["today", "open", "recent"] as const).map((s) => (
        <button key={s} className={`chip ${scope === s ? "on" : ""}`} onClick={() => setScope(s)}>{t(`site.tscope.${s}`)}</button>
      ))}</div>
      <Alert kind="error">{error}</Alert>
      {!data ? <Loading /> : data.length === 0 ? <Empty icon="wrench" text={t("empty.treatment")} hint={t("empty.treatmentHint")} /> : (
        <div className="list" style={{ marginTop: ".5rem" }}>{data.map((op) => (
          <Link key={op.id} to={`/tratare/${op.id}`} className="listitem">
            <div className="row"><strong>{op.code}</strong><span className={`badge ${opClass(op.status)}`}>{t(`site.ostatus.${op.status}`)}</span></div>
            <div className="small">{t(`site.kind.${op.kind}`)} · {fmtKg(op.balance.in_kg, i18n.language)} → {fmtKg(op.balance.out_kg, i18n.language)}</div>
            <div className="muted small">{op.day} · {op.created_by.name}</div>
          </Link>
        ))}</div>
      )}
    </>
  );
}

export function TreatmentOpPage() {
  return <DemoNotice><TreatmentOpView /></DemoNotice>;
}

function TreatmentOpView() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const { data: op, setData, error, setError } = useLoad<TreatmentOpOut>(`/treatment-ops/${id}`, [id]);
  const [optKey, setOptKey] = useState(0);
  const { data: opt } = useLoad<TreatmentOptions>(op?.actions.includes("add_input") ? "/treatment-options" : null, [op?.actions.length, optKey]);
  const [inLot, setInLot] = useState("");
  const [inMode, setInMode] = useState<"lot" | "category">("lot");
  const [inCat, setInCat] = useState("");
  const [inKg, setInKg] = useState("");
  const [inPcs, setInPcs] = useState("");
  const [outCat, setOutCat] = useState("");
  const [outKg, setOutKg] = useState("");
  const [outZone, setOutZone] = useState("");
  const [outCt, setOutCt] = useState("bigbag");
  const [reason, setReason] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  if (!op) return <><Alert kind="error">{error}</Alert><Loading /></>;
  const act = async (fn: () => Promise<TreatmentOpOut>) => {
    setBusy(true); setError("");
    try { setData(await fn()); setOptKey((k) => k + 1); return true; } catch (e) { setError(errText(e)); return false; } finally { setBusy(false); }
  };
  const b = op.balance;
  const pct = Number(b.in_kg) > 0 ? Math.min(100, (Number(b.out_kg) / Number(b.in_kg)) * 100) : 0;
  const lotSel = opt?.input_lots.find((l) => l.id === inLot);
  return (
    <>
      <Back to="/tratare" label={t("site.treatment")} />
      <div className="row"><h1>{op.code}</h1><span className={`badge ${opClass(op.status)}`}>{t(`site.ostatus.${op.status}`)}</span></div>
      <p className="muted small">{t(`site.kind.${op.kind}`)} · {op.zone.name} · {op.day}</p>
      <div className={`card balance ${b.ok ? "ok" : ""}`}>
        <div className="row"><span>{t("site.in")}</span><strong>{fmtKg(b.in_kg, i18n.language)}</strong></div>
        <div className="row"><span>{t("site.out")}</span><strong>{fmtKg(b.out_kg, i18n.language)}</strong></div>
        <div className={`fill ${b.ok ? "" : Number(b.rest_kg) < 0 ? "bad" : "warn"}`}><span style={{ width: `${pct}%` }} /></div>
        <div className="row"><span>{t("site.rest")}</span><strong className={b.ok ? "" : "bad"}>{fmtKg(b.rest_kg, i18n.language)}</strong></div>
        {b.ok ? <div className="small"><Icon n="done" /> {t("site.balanceOk")}</div> : op.status === "open" && <div className="small">{t("site.balanceHelp")}</div>}
      </div>
      <Alert kind="error">{error}</Alert>

      <h2>{t("site.inputs")}</h2>
      <div className="list">{op.inputs.map((i) => (
        <div key={i.id} className="listitem row">
          <span><Link to={`/stoc/${i.lot.id}`}>{i.lot.name}</Link> · <CatName c={i.category} />{i.source_lot.id !== i.lot.id ? <span className="muted small"> ({t("site.fromLot")} {i.source_lot.name})</span> : null}</span>
          <span>{fmtKg(i.kg, i18n.language)}{op.status === "open" && <button className="link" disabled={busy} aria-label={t("site.remove")} onClick={() => act(() => post(`/treatment-ops/${op.id}/inputs/${i.id}/remove`, { version: op.version }))}> <Icon n="close" /></button>}</span>
        </div>
      ))}</div>
      {op.actions.includes("add_input") && opt && (
        <form className="card" onSubmit={async (e) => {
          e.preventDefault();
          const body = inMode === "lot" ? { lot_id: inLot, kg: inKg ? num(inKg) : null, pieces: inPcs ? Number(inPcs) : null, version: op.version }
            : { category_id: inCat, kg: num(inKg), version: op.version };
          if (await act(() => post(`/treatment-ops/${op.id}/inputs`, body))) { setInLot(""); setInCat(""); setInKg(""); setInPcs(""); }
        }}>
          <div className="chips">{(["lot", "category"] as const).map((m) => (
            <button type="button" key={m} className={`chip ${inMode === m ? "on" : ""}`} onClick={() => { setInMode(m); setInKg(""); }}>{t(`site.inMode.${m}`)}</button>
          ))}</div>
          {inMode === "category" ? <>
            <label htmlFor="icat">{t("site.addInputCat")}</label>
            <select id="icat" value={inCat} onChange={(e) => setInCat(e.target.value)}>
              <option value="">—</option>
              {opt.input_categories.map((c) => <option key={c.category.id} value={c.category.id}>{c.category.name} · {fmtKg(c.kg, i18n.language)} ({c.lots})</option>)}
            </select>
            <label htmlFor="ick">kg</label>
            <input id="ick" inputMode="decimal" value={inKg} onChange={(e) => setInKg(e.target.value)} />
            <p className="muted small">{t("site.fifoHelp")}</p>
            <button className="btn small" disabled={busy || !inCat || !(Number(num(inKg)) > 0)}>{t("site.add")}</button>
          </> : <>
          <label htmlFor="il">{t("site.addInput")}</label>
          <select id="il" value={inLot} onChange={(e) => setInLot(e.target.value)}>
            <option value="">—</option>
            {opt.input_lots.map((l) => <option key={l.id} value={l.id}>{l.code} · {l.category.name} · {fmtKg(l.kg, i18n.language)}{l.container ? ` · ${l.container.name}` : ""}</option>)}
          </select>
          {lotSel && <div className="grid2">
            <div><label htmlFor="ik">{t("site.takeKg")}</label><input id="ik" inputMode="decimal" placeholder={lotSel.kg} value={inKg} onChange={(e) => setInKg(e.target.value)} /></div>
            {lotSel.pieces ? <div><label htmlFor="ip">{t("site.pieces")}</label><input id="ip" inputMode="numeric" placeholder={String(lotSel.pieces)} value={inPcs} onChange={(e) => setInPcs(e.target.value.replace(/\D/g, ""))} /></div> : <div />}
          </div>}
          {lotSel && <p className="muted small">{t("site.takeHelp")}</p>}
          <button className="btn small" disabled={busy || !inLot}>{t("site.add")}</button>
          </>}
        </form>
      )}

      <h2>{t("site.outputs")}</h2>
      <div className="list">{op.outputs.map((o) => (
        <div key={o.id} className="listitem row">
          <span><CatName c={o.category} /> <span className="muted small">· {o.zone.name}{o.container_type ? ` · ${t(`site.ct.${o.container_type}`)}` : ""}{o.lot ? ` · ${o.lot.name}` : ""}</span></span>
          <span>{fmtKg(o.kg, i18n.language)} <span className="muted small">{o.pct}%</span>
            {op.status === "open" && <button className="link" disabled={busy} aria-label={t("site.remove")} onClick={() => act(() => post(`/treatment-ops/${op.id}/outputs/${o.id}/remove`, { version: op.version }))}> <Icon n="close" /></button>}</span>
        </div>
      ))}</div>
      {op.actions.includes("add_output") && opt && (
        <form className="card" onSubmit={async (e) => { e.preventDefault(); if (await act(() => post(`/treatment-ops/${op.id}/outputs`, { category_id: outCat, kg: num(outKg), zone_id: outZone || opt.treatment_zone_id || opt.zones[0]?.id, container_type: outCt || null, version: op.version }))) { setOutKg(""); } }}>
          <label htmlFor="oc">{t("site.addOutput")}</label>
          <select id="oc" value={outCat} onChange={(e) => setOutCat(e.target.value)}>
            <option value="">—</option>
            {opt.fractions.map((c) => <option key={c.id} value={c.id}>{c.name}{c.kind === "fraction" ? "" : ` (${t(`site.ckind.${c.kind}`)})`}</option>)}
          </select>
          <div className="grid2">
            <div><label htmlFor="ok">kg</label><input id="ok" inputMode="decimal" value={outKg} onChange={(e) => setOutKg(e.target.value)} /></div>
            <div><label htmlFor="ot">{t("site.container")}</label>
              <select id="ot" value={outCt} onChange={(e) => setOutCt(e.target.value)}><option value="">{t("site.bulk")}</option>
                {CONTAINERS.map((c) => <option key={c} value={c}>{t(`site.ct.${c}`)}</option>)}</select></div>
          </div>
          <label htmlFor="oz">{t("site.zone")}</label>
          <select id="oz" value={outZone} onChange={(e) => setOutZone(e.target.value)}>
            <option value="">{opt.zones.find((z) => z.id === opt.treatment_zone_id)?.name ?? "—"}</option>
            {opt.zones.filter((z) => z.id !== opt.treatment_zone_id).map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
          </select>
          {Number(b.rest_kg) > 0 && <button type="button" className="btn small secondary" onClick={() => setOutKg(b.rest_kg)}>{t("site.fillRest", { kg: fmtKg(b.rest_kg, i18n.language) })}</button>}
          <button className="btn small" disabled={busy || !outCat || !(Number(num(outKg)) > 0)}>{t("site.add")}</button>
        </form>
      )}
      {op.status === "open" && (
        <div className="card">
          {op.blocking.map((x) => <div key={x} className="small bad">• {t(`site.block.${x}`)}</div>)}
          {(op.warnings ?? []).map((x) => <div key={x} className="small warn-text">• {t(`site.warn.${x}`, { kg: fmtKg(b.rest_kg.replace("-", ""), i18n.language) })}</div>)}
          <h2>{t("site.photo")}</h2>
          <PhotoInput value={photo} onChange={setPhoto} label={t("site.takePhoto")} />
          {photo && <button className="btn small secondary" disabled={busy} onClick={() => { setBusy(true); uploadFor("treatment", op.id, "treatment_photo", photo).then(() => setPhoto(null)).catch((e) => setError(errText(e))).finally(() => setBusy(false)); }}>{t("site.upload")}</button>}
          <div className="actions">
            <button className="btn" disabled={busy || op.blocking.length > 0} onClick={() => act(() => post(`/treatment-ops/${op.id}/close`, { version: op.version }))}>{t("site.closeOp")}</button>
          </div>
          <label htmlFor="ocr">{t("site.cancelReason")}</label>
          <input id="ocr" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn small danger" disabled={busy || reason.trim().length < 3} onClick={() => act(() => post(`/treatment-ops/${op.id}/cancel`, { version: op.version, reason }))}>{t("site.cancelOp")}</button>
        </div>
      )}
      {op.status === "closed" && <>
        <p className="muted small">{t("site.closedBy", { name: op.closed_by?.name, at: formatDateTime(op.closed_at, i18n.language) })}</p>
        <PdfButton path={`/treatment-ops/${op.id}/pdf`} filename={`${op.code}.pdf`} label={t("site.pdfReport")} />
      </>}
      {op.cancel_reason && <Alert kind="info">{t("site.cancelled")}: {op.cancel_reason}</Alert>}
    </>
  );
}

// ---------------------------------------------------------------- journal, alerts, day

const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Bucharest" });
const shift = (d: string, n: number) => { const x = new Date(`${d}T12:00:00Z`); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
const KINDS = ["gate", "security", "transport", "reception", "stock", "treatment", "incident", "day"];
const KIND_ICON: Record<string, IconName> = { gate: "door", security: "gate", transport: "truck", reception: "scale", stock: "stock", treatment: "wrench", incident: "alert", day: "done" };

export function entityLink(e: { entity_type: string | null; entity_id: string | null }): string | null {
  if (!e.entity_id) return null;
  const map: Record<string, string> = { transport: "/transporturi/", reception: "/receptii/", lot: "/stoc/", treatment: "/tratare/", incident: "/incidente/", removal: "/iesiri/" };
  const base = e.entity_type ? map[e.entity_type] : undefined;
  return base ? base + e.entity_id : null;
}

/** What happened, in words; a transport names the stage it reached. */
export const eventText = (t: TFunction, e: JournalEntry): string =>
  e.action === "transport.status_changed" && typeof e.details?.status === "string"
    ? t(`tr.status.${e.details.status}`, { defaultValue: t("site.ev.transport_status_changed") })
    : t(`site.ev.${e.action.replaceAll(".", "_")}`, { defaultValue: e.action });

export function JournalPage() {
  return <DemoNotice><JournalView /></DemoNotice>;
}

function JournalView() {
  const { t, i18n } = useTranslation();
  const [day, setDay] = useState(today());
  const [kind, setKind] = useState("");
  const { data, error } = useLoad<JournalEntry[]>(`/site/journal?day=${day}${kind ? `&kind=${kind}` : ""}`, [day, kind]);
  return (
    <>
      <Back to="/amplasament" label={t("site.title")} />
      <h1>{t("site.journal")}</h1>
      <div className="row daynav">
        <button className="btn small secondary" onClick={() => setDay(shift(day, -1))}>←</button>
        <strong>{dayLabel(day, i18n.language)}</strong>
        <button className="btn small secondary" disabled={day >= today()} onClick={() => setDay(shift(day, 1))}>→</button>
      </div>
      <div className="chips">
        <button className={`chip ${!kind ? "on" : ""}`} onClick={() => setKind("")}>{t("site.all")}</button>
        {KINDS.map((k) => <button key={k} className={`chip ${kind === k ? "on" : ""}`} onClick={() => setKind(k)}><Icon n={KIND_ICON[k]} /> {t(`site.jkind.${k}`)}</button>)}
      </div>
      <Alert kind="error">{error}</Alert>
      {!data ? <Loading /> : data.length === 0 ? <p className="muted">{t("site.journalEmpty")}</p> : (
        <ol className="timeline">{data.map((e, i) => {
          const link = entityLink(e);
          const text = <>{eventText(t, e)}{e.code ? <> · <strong>{e.code}</strong></> : null}</>;
          return (
            <li key={i}><span className="t">{timeOf(e.at, i18n.language)}</span>
              <span><Icon n={KIND_ICON[e.kind]} /> {link ? <Link to={link}>{text}</Link> : text}<div className="muted small">{e.who ?? t("site.system")}</div></span></li>
          );
        })}</ol>
      )}
    </>
  );
}

function alertLink(a: SiteAlert): string {
  if (a.kind === "incidents_open") return "/incidente";
  if (a.kind === "shift_gap") return "/ture";
  if (a.kind === "price_expiring") return "/preturi";
  if (a.kind === "day_not_closed") return "/ziua";
  if (a.kind === "lots_old") return "/stoc";
  if (a.kind === "siatd_due") return `/receptii/${a.entity_id}#siatd`;
  if (a.kind === "zone_full") return `/stoc?zone=${a.entity_id}`;
  return entityLink(a) ?? "/amplasament";
}

// ---------------------------------------------------------------- live central board

export function LivePage() {
  return <DemoNotice><LiveView /></DemoNotice>;
}

const LIVE_EVERY_MS = 10000;
const ENTRY_ICON: Record<string, IconName> = { visitor: "user", employee: "worker", truck: "truck" };

function LiveView() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { data, error, reload } = useLoad<SiteLive>("/site/live");
  const [seen, setSeen] = useState<string | null>(null);
  const [fresh, setFresh] = useState<string | null>(null);
  useEffect(() => {
    const id = window.setInterval(() => { if (document.visibilityState === "visible") reload(); }, LIVE_EVERY_MS);
    return () => window.clearInterval(id);
  }, [reload]);
  // what came in since the previous refresh is highlighted for one round
  useEffect(() => {
    if (!data) return;
    const newest = data.feed[0]?.at ?? null;
    setFresh(seen);
    setSeen(newest);
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return <><h1>{t("live.title")}</h1><Alert kind="error">{error}</Alert>{!error && <Loading />}</>;
  const { now, today: d } = data;
  // photos are listed with their visit or document; on the board they would only push real events down
  const feed = data.feed.filter((e) => e.action !== "attachment.uploaded");
  return (
    <>
      <div className="row"><h1>{t("live.title")}</h1><span className="live-dot small" title={t("live.auto")}>● {timeOf(now.at, lang)}</span></div>
      <Alert kind="error">{error}</Alert>
      {now.day_closed && <Alert kind="info">{t("site.dayClosedToday")}</Alert>}
      <h2>{t("live.nowOnSite")}</h2>
      <div className="tiles live">
        <Link to="/poarta" className="tile"><b>{now.visitors.length}</b><span>{t("live.people")}</span></Link>
        <Link to="/transporturi" className="tile"><b>{now.transports.length}</b><span>{t("live.trucks")}</span></Link>
        <Link to="/stoc?status=in_stock" className="tile"><b>{fmtKg(now.stock_kg, lang)}</b><span>{t("site.total")}</span></Link>
        <Link to="/stoc?status=held" className={`tile ${Number(data.held_kg) > 0 ? "held" : ""}`}><b>{fmtKg(data.held_kg, lang)}</b><span>{t("site.lstatus.held")}</span></Link>
        <Link to="/incidente" className={`tile ${now.incidents.length ? "bad" : ""}`}><b>{now.incidents.length}</b><span>{t("site.tIncidents")}</span></Link>
        <div className={`tile ${now.shift ? "" : "bad"}`}><b>{now.shift ? "gate" : "!"}</b><span>{now.shift ? now.shift.guard : t("site.noGuard")}</span></div>
      </div>
      <h2>{t("live.todayNumbers")}</h2>
      <div className="list">
        <Link to="/receptii" className="listitem"><div className="row"><span><Icon n="scale" /> {t("live.received", { n: d.receptions })}</span><strong>{fmtKg(d.received_kg, lang)}</strong></div></Link>
        <Link to="/tratare" className="listitem"><div className="row"><span><Icon n="wrench" /> {t("live.treated", { n: d.treatment_ops })}</span><strong>{fmtKg(d.treated_kg, lang)}</strong></div></Link>
        <Link to="/transporturi" className="listitem"><div className="row"><span><Icon n="truck" /> {t("live.shipped", { n: d.trucks_out })}</span><strong>{fmtKg(d.shipped_kg, lang)}</strong></div></Link>
        <div className="listitem"><div className="row"><span><Icon n="door" /> {t("live.visits")}</span><strong>{d.visits}</strong></div></div>
      </div>
      <h2>{t("live.entries", { n: data.entries.length })}</h2>
      {data.entries.length === 0 ? <p className="muted">{t("live.noEntries")}</p> : (
        <div className="list entries">{data.entries.map((e) => (
          <div key={e.id} className={`listitem ${e.exit_at ? "left" : ""}`}>
            <div className="row">
              <span><Icon n={ENTRY_ICON[e.kind] ?? "user"} /> <strong>{e.name}</strong>{e.company ? <span className="muted small"> · {e.company}</span> : null}</span>
              <span className="small nowrap">{timeOf(e.entry_at, lang)} → {e.exit_at ? timeOf(e.exit_at, lang) : <span className="badge ok">{t("live.inside")}</span>}</span>
            </div>
            <div className="muted small">
              {e.plate && <><Icon n="car" /> {e.plate} · </>}{e.kind === "visitor" ? t(`gate.purpose.${e.purpose}`) : t(`live.kind.${e.kind}`)}
              {e.host ? ` · ${t("gate.visits", { name: e.host })}` : ""}{e.guard && <> · <Icon n="gate" /> {e.guard}</>}
            </div>
          </div>
        ))}</div>
      )}
      <h2>{t("live.todo")}</h2>
      {data.alerts.length === 0 && now.open_ops.length === 0 && now.draft_receptions.length === 0
        ? <div className="alert success"><Icon n="done" /> {t("site.nothingToDo")}</div>
        : (
          <div className="list">
            {data.alerts.map((a, i) => (
              <Link key={`a${i}`} to={alertLink(a)} className={`listitem alertitem ${a.severity}`}>
                <strong>{t(`site.al.${a.kind}`, { title: a.title })}</strong>
              </Link>
            ))}
            {now.open_ops.map((o) => (
              <Link key={o.id} to={`/tratare/${o.id}`} className="listitem row"><span><Icon n="wrench" /> <strong>{o.code}</strong> {t(`site.kind.${o.kind}`)} · {t("live.running")}</span>
                <span className="small">{fmtKg(o.in_kg, lang)}</span></Link>
            ))}
            {now.draft_receptions.map((r) => (
              <Link key={r.id} to={`/receptii/${r.id}`} className="listitem row"><span><Icon n="scale" /> <strong>{r.name}</strong></span><span className="badge warn">{t("site.rstatus.draft")}</span></Link>
            ))}
          </div>
        )}
      <div className="row"><h2>{t("live.feed")}</h2><Link to="/jurnal" className="small">{t("live.allDay")}</Link></div>
      {feed.length === 0 ? <p className="muted">{t("site.journalEmpty")}</p> : (
        <ol className="timeline">{feed.map((e, i) => {
          const link = entityLink(e);
          const isNew = fresh !== null && e.at > fresh;
          const text = <>{eventText(t, e)}{e.code ? <> · <strong>{e.code}</strong></> : null}</>;
          return (
            <li key={`${e.at}-${i}`} className={isNew ? "new" : ""}><span className="t">{timeOf(e.at, lang)}</span>
              <span><Icon n={KIND_ICON[e.kind]} /> {link ? <Link to={link}>{text}</Link> : text}<div className="muted small">{e.who ?? t("site.system")}</div></span></li>
          );
        })}</ol>
      )}
      <p className="muted small">{t("live.auto")}</p>
    </>
  );
}

export function AlertsPage() {
  return <DemoNotice><AlertsView /></DemoNotice>;
}

function AlertsView() {
  const { t, i18n } = useTranslation();
  const { data, error } = useLoad<SiteAlert[]>("/site/alerts");
  const link = alertLink;
  return (
    <>
      <Back to="/amplasament" label={t("site.title")} />
      <h1>{t("site.alerts")}</h1>
      <p className="muted small">{t("site.alertsHelp")}</p>
      <Alert kind="error">{error}</Alert>
      {!data ? <Loading /> : data.length === 0 ? <div className="alert success"><Icon n="done" /> {t("site.nothingToDo")}</div> : (
        <div className="list">{data.map((a, i) => (
          <Link key={i} to={link(a)} className={`listitem alertitem ${a.severity}`}>
            <div className="row"><strong>{t(`site.al.${a.kind}`, { title: a.title })}</strong>
              {a.days_left !== null && (a.days_left < 0
                ? <span className="badge bad">{t("siatd.late", { n: -a.days_left })}</span>
                : <span className="badge warn">{t("site.daysLeft", { n: a.days_left })}</span>)}</div>
            {a.due && <div className="muted small">{dayLabel(a.due, i18n.language)}</div>}
          </Link>
        ))}</div>
      )}
    </>
  );
}

export function DayPage() {
  return <DemoNotice><DayView /></DemoNotice>;
}

function DayView() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [day, setDay] = useState(today());
  const { data: d, setData, error, setError } = useLoad<DayStatus>(`/site/day?day=${day}`, [day]);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const s = (d?.summary ?? {}) as Record<string, unknown>;
  const fractions = (s.fractions ?? {}) as Record<string, string>;
  const byZone = (s.stock_by_zone ?? {}) as Record<string, string>;
  return (
    <>
      <Back to="/amplasament" label={t("site.title")} />
      <h1>{t("site.day")}</h1>
      <div className="row daynav">
        <button className="btn small secondary" onClick={() => setDay(shift(day, -1))}>←</button>
        <strong>{dayLabel(day, i18n.language)}</strong>
        <button className="btn small secondary" disabled={day >= today()} onClick={() => setDay(shift(day, 1))}>→</button>
      </div>
      <Alert kind="error">{error}</Alert>
      {!d ? <Loading /> : (
        <>
          {d.closed ? <Alert kind="success">{t("site.dayClosedBy", { name: d.closed_by?.name, at: formatDateTime(d.closed_at, i18n.language) })}</Alert>
            : d.blocking.length ? <div className="card">{d.blocking.map((b) => {
              const [k, code] = b.split(":");
              return <div key={b} className="small bad">• {t(`site.dblock.${k}`, { code })}</div>;
            })}</div> : <Alert kind="info">{t("site.dayReady")}</Alert>}
          <div className="card printable">
            <div className="print-only"><h2>{t("site.day")} · {day}</h2></div>
            <dl className="kv">
              <dt>{t("site.receptions")}</dt><dd>{String(s.receptions ?? 0)} · {fmtKg(String(s.received_kg ?? 0), i18n.language)}</dd>
              <dt>{t("site.treatment")}</dt><dd>{String(s.treatment_ops ?? 0)} · {fmtKg(String(s.treated_kg ?? 0), i18n.language)}</dd>
              <dt>{t("site.tVisitors")}</dt><dd>{String(s.visits ?? 0)}</dd>
              <dt>{t("site.tIncidents")}</dt><dd>{String(s.incidents ?? 0)}</dd>
              <dt>{t("site.tStock")}</dt><dd>{fmtKg(String(s.stock_kg ?? 0), i18n.language)}</dd>
            </dl>
            {Object.keys(fractions).length > 0 && <><h2>{t("site.fractionsOut")}</h2>
              <table className="tbl"><tbody>{Object.entries(fractions).map(([k, v]) => <tr key={k}><td>{k}</td><td>{fmtKg(v, i18n.language)}</td></tr>)}</tbody></table></>}
            {Object.keys(byZone).length > 0 && <><h2>{t("site.zones")}</h2>
              <table className="tbl"><tbody>{Object.entries(byZone).map(([k, v]) => <tr key={k}><td>{k}</td><td>{fmtKg(v, i18n.language)}</td></tr>)}</tbody></table></>}
            {d.notes && <p className="small">{d.notes}</p>}
          </div>
          {!d.closed && can("day.close") && d.blocking.length === 0 && (
            <div className="card noprint">
              <label htmlFor="dn">{t("site.dayNotes")}</label>
              <textarea id="dn" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
              <button className="btn block" disabled={busy} onClick={async () => {
                setBusy(true); setError("");
                try { setData(await post<DayStatus>(`/site/day/${day}/close`, { notes: notes || null })); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
              }}>{t("site.closeDay")}</button>
              <p className="muted small">{t("site.closeDayHelp")}</p>
            </div>
          )}
          <PdfButton path={`/site/day/${day}/pdf`} filename={`ziua-${day}.pdf`} label={t("site.pdfDay")} />
        </>
      )}
    </>
  );
}

