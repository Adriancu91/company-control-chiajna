import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { DEMO, get, post, put } from "../api/client";
import type { CategoryOut, CompanySettings, LocationOut, PartnerOut, VehicleOut, ZoneOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, useErrorText } from "../components/ui";
import { Icon } from "../components/Icon";

export default function AdminPage() {
  const { t } = useTranslation();
  const { can } = useAuth();
  return (
    <>
      <h1>{t("nav.admin")}</h1>
      <div className="list">
        {can("user.read") && <Link className="listitem" to="/admin/utilizatori"><Icon n="users" /> {t("nav.users")}</Link>}
        {can("role.manage") && <Link className="listitem" to="/admin/roluri"><Icon n="key" /> {t("nav.roles")}</Link>}
        {!DEMO && can("settings.manage") && <Link className="listitem" to="/admin/etape"><Icon n="cone" /> {t("feat.title")}</Link>}
        {!DEMO && can("settings.manage") && <Link className="listitem" to="/admin/firma"><Icon n="building" /> {t("co.title")}</Link>}
        {can("nomenclature.manage") && <Link className="listitem" to="/admin/nomenclatoare"><Icon n="factory" /> {t("nom.title")}</Link>}
        {can("audit.read") && <Link className="listitem" to="/audit"><Icon n="list" /> {t("nav.audit")}</Link>}
        <Link className="listitem" to="/sincronizare"><Icon n="sync" /> {t("sync.title")}</Link>
      </div>
    </>
  );
}

export function NomenclaturePage() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [partners, setPartners] = useState<PartnerOut[]>([]);
  const [vehicles, setVehicles] = useState<VehicleOut[]>([]);
  const [p, setP] = useState({ name: "", type: "recycler", city: "", country: "RO", location: "", address: "" });
  const [v, setV] = useState({ registration: "", kind: "truck" });
  const [cats, setCats] = useState<CategoryOut[]>([]);
  const [c, setC] = useState({ code: "", name_ro: "", name_en: "", waste_code: "", product_code: "", ref_lot: "" });
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [open, setOpen] = useState("");
  const load = () => {
    get<PartnerOut[]>("/partners").then(setPartners).catch(() => undefined);
    get<VehicleOut[]>("/vehicles").then(setVehicles).catch(() => undefined);
    get<CategoryOut[]>("/cargo-categories").then(setCats).catch(() => undefined);
  };
  useEffect(load, []);
  const wrap = (fn: () => Promise<unknown>) => async (e: FormEvent) => {
    e.preventDefault();
    setMsg({ error: "", ok: "" });
    try { await fn(); setMsg({ error: "", ok: t("users.saved") }); load(); } catch (err) { setMsg({ error: errText(err), ok: "" }); }
  };
  return (
    <>
      <h1>{t("nom.title")}</h1>
      <p className="muted small">{t("nom.fictional")}</p>
      <Alert kind="success">{msg.ok}</Alert>
      <Alert kind="error">{msg.error}</Alert>
      <h2>{t("nom.partners")}</h2>
      <div className="list">
        {partners.map((x) => (
          <div key={x.id} className="listitem">
            <button type="button" className="linkbtn" onClick={() => setOpen(open === x.id ? "" : x.id)}>
              <strong>{x.name}</strong> {x.country && x.country !== "RO" && <span className="badge warn">{x.country}</span>} <span className="badge">{t(`nom.ptype.${x.type}`)}</span>
            </button>
            <div className="muted small">{x.city ?? ""} · {x.locations.map((l) => l.name).join(", ") || "—"}{(!x.address || !x.env_permit) && <> · <Icon n="alert" /> {t("nom.incomplete")}</>}</div>
            {open === x.id && <PartnerEdit partner={x} onSaved={() => { setMsg({ error: "", ok: t("users.saved") }); load(); }} onError={(e) => setMsg({ error: errText(e), ok: "" })} />}
          </div>
        ))}
      </div>
      <form className="card" onSubmit={wrap(() => post("/partners", { name: p.name, type: p.type, city: p.city || null, country: (p.country || "RO").toUpperCase(), locations: p.location ? [{ name: p.location, address: p.address || null }] : [] }).then(() => setP({ name: "", type: "recycler", city: "", country: "RO", location: "", address: "" })))}>
        <h3>{t("nom.newPartner")}</h3>
        <label htmlFor="pn">{t("nom.name")}</label><input id="pn" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} required />
        <label htmlFor="pt">{t("nom.ptypeLabel")}</label>
        <select id="pt" value={p.type} onChange={(e) => setP({ ...p, type: e.target.value })}>
          {PTYPES.map((k) => <option key={k} value={k}>{t(`nom.ptype.${k}`)}</option>)}
        </select>
        <label htmlFor="pc">{t("nom.city")}</label><input id="pc" value={p.city} onChange={(e) => setP({ ...p, city: e.target.value })} />
        <label htmlFor="pco">{t("nom.country")}</label><input id="pco" value={p.country} maxLength={2} autoCapitalize="characters" onChange={(e) => setP({ ...p, country: e.target.value.toUpperCase() })} />
        <label htmlFor="pl">{t("nom.location")}</label><input id="pl" value={p.location} onChange={(e) => setP({ ...p, location: e.target.value })} />
        <label htmlFor="pa">{t("nom.address")}</label><input id="pa" value={p.address} onChange={(e) => setP({ ...p, address: e.target.value })} />
        <button className="btn">{t("common.create")}</button>
      </form>
      {!DEMO && <ZonesAdmin onError={(e) => setMsg({ error: errText(e), ok: "" })} onSaved={() => setMsg({ error: "", ok: t("users.saved") })} />}
      <h2>{t("nom.vehicles")}</h2>
      <div className="chips">{vehicles.map((x) => <span key={x.id} className="badge">{x.registration} · {t(`nom.kind.${x.kind}`)}</span>)}</div>
      <form className="card" onSubmit={wrap(() => post("/vehicles", v).then(() => setV({ registration: "", kind: "truck" })))}>
        <h3>{t("nom.newVehicle")}</h3>
        <label htmlFor="vr">{t("nom.registration")}</label><input id="vr" value={v.registration} autoCapitalize="characters" onChange={(e) => setV({ ...v, registration: e.target.value.toUpperCase() })} required />
        <label htmlFor="vk">{t("nom.kindLabel")}</label>
        <select id="vk" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>
          {["truck", "trailer", "van"].map((k) => <option key={k} value={k}>{t(`nom.kind.${k}`)}</option>)}
        </select>
        <button className="btn">{t("common.create")}</button>
      </form>
      <h2>{t("nom.categories")}</h2>
      <div className="chips">{cats.map((x) => <span key={x.id} className="badge">{x.name_ro}{x.waste_code ? ` · ${x.waste_code}` : ""}{x.product_code ? ` · ${x.product_code}` : ""}</span>)}</div>
      <form className="card" onSubmit={wrap(() => post("/cargo-categories", { ...c, code: c.code || c.name_ro.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, ""), name_en: c.name_en || c.name_ro, waste_code: c.waste_code || null, product_code: c.product_code || null, ref_lot: c.ref_lot || null }).then(() => setC({ code: "", name_ro: "", name_en: "", waste_code: "", product_code: "", ref_lot: "" })))}>
        <h3>{t("nom.newCategory")}</h3>
        <label htmlFor="cr">{t("nom.name")}</label><input id="cr" value={c.name_ro} onChange={(e) => setC({ ...c, name_ro: e.target.value })} required />
        <label htmlFor="ce">{t("nom.nameEn")}</label><input id="ce" value={c.name_en} onChange={(e) => setC({ ...c, name_en: e.target.value })} />
        <label htmlFor="cw">{t("nom.wasteCode")}</label><input id="cw" value={c.waste_code} onChange={(e) => setC({ ...c, waste_code: e.target.value })} />
        <label htmlFor="cpc">{t("site.productCode")}</label><input id="cpc" value={c.product_code} onChange={(e) => setC({ ...c, product_code: e.target.value })} />
        <label htmlFor="crl">{t("site.refLot")}</label><input id="crl" value={c.ref_lot} onChange={(e) => setC({ ...c, ref_lot: e.target.value })} />
        <button className="btn">{t("common.create")}</button>
      </form>
    </>
  );
}

const PTYPES = ["recycler", "supplier", "carrier", "other"];
const opt = (v: string) => (v.trim() ? v.trim() : null);

/** Partner details printed on delivery documents; a location in another country means CMR + Anexa VII. */
function PartnerEdit({ partner, onSaved, onError }: { partner: PartnerOut; onSaved: () => void; onError: (e: unknown) => void }) {
  const { t } = useTranslation();
  const [f, setF] = useState({
    name: partner.name, type: partner.type, tax_id: partner.tax_id ?? "", city: partner.city ?? "", address: partner.address ?? "",
    country: partner.country ?? "RO", reg_com: partner.reg_com ?? "", env_permit: partner.env_permit ?? "", contact: partner.contact ?? "",
  });
  const [nl, setNl] = useState({ name: "", address: "", country: "", recovery_operation: "" });
  const field = (k: keyof typeof f, label: string, extra: Record<string, unknown> = {}) => (
    <><label htmlFor={`pe-${k}`}>{label}</label><input id={`pe-${k}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: k === "country" ? e.target.value.toUpperCase() : e.target.value })} {...extra} /></>
  );
  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await put(`/partners/${partner.id}`, {
        name: f.name.trim(), type: f.type, tax_id: opt(f.tax_id), city: opt(f.city), address: opt(f.address),
        country: (f.country || "RO").toUpperCase(), reg_com: opt(f.reg_com), env_permit: opt(f.env_permit), contact: opt(f.contact), active: partner.active,
      });
      onSaved();
    } catch (err) { onError(err); }
  };
  const addLoc = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await post(`/partners/${partner.id}/locations`, { name: nl.name, address: opt(nl.address), country: opt(nl.country.toUpperCase()), recovery_operation: opt(nl.recovery_operation) });
      setNl({ name: "", address: "", country: "", recovery_operation: "" }); onSaved();
    } catch (err) { onError(err); }
  };
  return (
    <div className="stack">
      <form className="card" onSubmit={save}>
        <h3>{t("nom.editPartner")}</h3>
        <p className="muted small">{t("nom.docsHelp")}</p>
        {field("name", t("nom.name"), { required: true })}
        <label htmlFor="pe-type">{t("nom.ptypeLabel")}</label>
        <select id="pe-type" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
          {PTYPES.map((k) => <option key={k} value={k}>{t(`nom.ptype.${k}`)}</option>)}
        </select>
        {field("tax_id", t("nom.taxId"))}
        {field("reg_com", t("nom.regCom"))}
        {field("address", t("nom.address"))}
        {field("city", t("nom.city"))}
        {field("country", t("nom.country"), { maxLength: 2 })}
        {field("env_permit", t("nom.envPermit"))}
        {field("contact", t("nom.contact"))}
        <button className="btn">{t("common.save")}</button>
      </form>
      {partner.locations.map((l) => <LocationEdit key={l.id} partnerId={partner.id} loc={l} onSaved={onSaved} onError={onError} />)}
      <form className="card" onSubmit={addLoc}>
        <h3>{t("nom.newLocation")}</h3>
        <label htmlFor="nl-n">{t("nom.location")}</label><input id="nl-n" value={nl.name} onChange={(e) => setNl({ ...nl, name: e.target.value })} required />
        <label htmlFor="nl-a">{t("nom.address")}</label><input id="nl-a" value={nl.address} onChange={(e) => setNl({ ...nl, address: e.target.value })} />
        <label htmlFor="nl-c">{t("nom.locCountry")}</label><input id="nl-c" value={nl.country} maxLength={2} onChange={(e) => setNl({ ...nl, country: e.target.value.toUpperCase() })} />
        <label htmlFor="nl-r">{t("nom.recovery")}</label><input id="nl-r" value={nl.recovery_operation} placeholder="R4" onChange={(e) => setNl({ ...nl, recovery_operation: e.target.value.toUpperCase() })} />
        <button className="btn secondary">{t("common.create")}</button>
      </form>
    </div>
  );
}

function LocationEdit({ partnerId, loc, onSaved, onError }: { partnerId: string; loc: LocationOut; onSaved: () => void; onError: (e: unknown) => void }) {
  const { t } = useTranslation();
  const [f, setF] = useState({ name: loc.name, address: loc.address ?? "", country: loc.country ?? "", recovery_operation: loc.recovery_operation ?? "" });
  return (
    <form className="card" onSubmit={async (e) => {
      e.preventDefault();
      try {
        await put(`/partners/${partnerId}/locations/${loc.id}`, { name: f.name.trim(), address: opt(f.address), country: opt(f.country.toUpperCase()), recovery_operation: opt(f.recovery_operation.toUpperCase()) });
        onSaved();
      } catch (err) { onError(err); }
    }}>
      <h3><Icon n="pin" /> {loc.name}</h3>
      <label htmlFor={`l-n-${loc.id}`}>{t("nom.location")}</label><input id={`l-n-${loc.id}`} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
      <label htmlFor={`l-a-${loc.id}`}>{t("nom.address")}</label><input id={`l-a-${loc.id}`} value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />
      <label htmlFor={`l-c-${loc.id}`}>{t("nom.locCountry")}</label><input id={`l-c-${loc.id}`} value={f.country} maxLength={2} onChange={(e) => setF({ ...f, country: e.target.value.toUpperCase() })} />
      <label htmlFor={`l-r-${loc.id}`}>{t("nom.recovery")}</label><input id={`l-r-${loc.id}`} value={f.recovery_operation} placeholder="R4" onChange={(e) => setF({ ...f, recovery_operation: e.target.value.toUpperCase() })} />
      <button className="btn secondary">{t("common.save")}</button>
    </form>
  );
}

const CO_FIELDS: { key: keyof CompanySettings; required?: boolean; max?: number }[] = [
  { key: "name", required: true }, { key: "tax_id", required: true }, { key: "reg_com" }, { key: "address", required: true },
  { key: "country", max: 2 }, { key: "site_name" }, { key: "site_address", required: true }, { key: "env_permit", required: true },
  { key: "phone" }, { key: "email" }, { key: "contact_person" }, { key: "aviz_series", max: 10 }, { key: "default_recovery_operation", max: 8 },
];

/** Company and work point details, typed on the server: they never live in the code. */
export function CompanyPage() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [f, setF] = useState<Record<string, string> | null>(null);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  useEffect(() => {
    get<CompanySettings>("/settings/company").then((c) => setF(Object.fromEntries(CO_FIELDS.map(({ key }) => [key, (c[key] as string | null) ?? ""]))))
      .catch((e) => setMsg({ error: errText(e), ok: "" }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!f) return msg.error ? <Alert kind="error">{msg.error}</Alert> : <p className="muted">…</p>;
  const missing = CO_FIELDS.filter((x) => x.required && !f[x.key].trim());
  return (
    <form className="card" onSubmit={async (e) => {
      e.preventDefault(); setMsg({ error: "", ok: "" });
      try {
        const body = Object.fromEntries(CO_FIELDS.map(({ key }) => [key, key === "country" ? (f[key] || "RO").toUpperCase() : opt(f[key])]));
        await put("/settings/company", body);
        setMsg({ error: "", ok: t("users.saved") });
      } catch (err) { setMsg({ error: errText(err), ok: "" }); }
    }}>
      <h1><Icon n="building" /> {t("co.title")}</h1>
      <p className="muted small">{t("co.help")}</p>
      {missing.length > 0 && <Alert kind="info">{t("co.missing", { list: missing.map((x) => t(`co.f.${x.key}`)).join(", ") })}</Alert>}
      {CO_FIELDS.map(({ key, required, max }) => (
        <div key={key}>
          <label htmlFor={`co-${key}`}>{t(`co.f.${key}`)}{required ? " *" : ""}</label>
          <input id={`co-${key}`} value={f[key]} maxLength={max} onChange={(e) => setF({ ...f, [key]: key === "country" || key === "default_recovery_operation" ? e.target.value.toUpperCase() : e.target.value })} />
        </div>
      ))}
      <Alert kind="success">{msg.ok}</Alert>
      <Alert kind="error">{msg.error}</Alert>
      <button className="btn block">{t("common.save")}</button>
    </form>
  );
}

const ZKINDS = ["gate", "scale", "warehouse", "containers", "treatment", "office", "parking", "other"];
type ZoneForm = { code: string; name: string; kind: string; capacity_kg: string; sort: string; active: boolean };
const zoneForm = (z?: ZoneOut): ZoneForm => ({
  code: z?.code ?? "", name: z?.name ?? "", kind: z?.kind ?? "warehouse", capacity_kg: z?.capacity_kg ?? "", sort: String(z?.sort ?? 0), active: z?.active ?? true,
});
const zoneBody = (f: ZoneForm) => ({
  code: f.code.trim().toUpperCase(), name: f.name.trim(), kind: f.kind, capacity_kg: f.capacity_kg.trim() ? f.capacity_kg.replace(",", ".").trim() : null,
  sort: Number.parseInt(f.sort, 10) || 0, active: f.active,
});

/** The physical site: gate, scale, warehouses, container areas, treatment hall… with fill level. */
function ZonesAdmin({ onSaved, onError }: { onSaved: () => void; onError: (e: unknown) => void }) {
  const { t } = useTranslation();
  const [zones, setZones] = useState<ZoneOut[]>([]);
  const [edit, setEdit] = useState<string>("");
  const [f, setF] = useState<ZoneForm>(zoneForm());
  const load = () => { get<ZoneOut[]>("/site-zones?all=true").then(setZones).catch(onError); };
  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps
  const startEdit = (z?: ZoneOut) => { setEdit(z ? z.id : "new"); setF(zoneForm(z)); };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      if (edit === "new") await post("/site-zones", zoneBody(f)); else await put(`/site-zones/${edit}`, zoneBody(f));
      setEdit(""); load(); onSaved();
    } catch (err) { onError(err); }
  };
  const form = (
    <form className="card" onSubmit={save}>
      <h3>{edit === "new" ? t("zadm.new") : t("zadm.edit")}</h3>
      <label htmlFor="z-name">{t("zadm.name")}</label><input id="z-name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
      <label htmlFor="z-code">{t("zadm.code")}</label><input id="z-code" value={f.code} maxLength={20} placeholder="DEP-A" onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, "") })} required />
      <label htmlFor="z-kind">{t("zadm.kind")}</label>
      <select id="z-kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
        {ZKINDS.map((k) => <option key={k} value={k}>{t(`zadm.k.${k}`)}</option>)}
      </select>
      <label htmlFor="z-cap">{t("zadm.capacity")}</label><input id="z-cap" inputMode="decimal" value={f.capacity_kg} onChange={(e) => setF({ ...f, capacity_kg: e.target.value })} />
      <label htmlFor="z-sort">{t("zadm.sort")}</label><input id="z-sort" inputMode="numeric" value={f.sort} onChange={(e) => setF({ ...f, sort: e.target.value })} />
      <label className="check"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> {t("zadm.active")}</label>
      <div className="actions">
        <button className="btn">{t("common.save")}</button>
        <button type="button" className="btn secondary" onClick={() => setEdit("")}>{t("common.cancel")}</button>
      </div>
    </form>
  );
  return (
    <>
      <h2>{t("zadm.title")}</h2>
      <p className="muted small">{t("zadm.help")}</p>
      <div className="list">
        {zones.map((z) => {
          const cap = z.capacity_kg ? Number(z.capacity_kg) : 0;
          const pct = cap ? Math.round((Number(z.kg) / cap) * 100) : null;
          return (
            <div key={z.id} className="listitem">
              <button type="button" className="linkbtn" onClick={() => (edit === z.id ? setEdit("") : startEdit(z))}>
                <div className="row-between">
                  <strong>{z.name} <span className="muted small">{z.code}</span></strong>
                  <span>
                    {!z.active && <span className="badge">{t("zadm.inactive")}</span>}{" "}
                    {pct !== null && <span className={`badge ${pct >= 90 ? "bad" : pct >= 70 ? "warn" : "ok"}`}>{pct}%</span>}
                  </span>
                </div>
                <div className="muted small">{t(`zadm.k.${z.kind}`)} · {t("zadm.contents", { lots: z.lots, kg: Number(z.kg).toLocaleString("ro-RO") })}{cap ? ` / ${cap.toLocaleString("ro-RO")} kg` : ""}</div>
              </button>
              {edit === z.id && form}
            </div>
          );
        })}
      </div>
      {edit === "new" ? form : <button type="button" className="btn secondary block" onClick={() => startEdit()}>＋ {t("zadm.new")}</button>}
    </>
  );
}

const AREAS = [
  { key: "gate", icon: "gate", mod: "gate" },
  { key: "reception", icon: "scale", mod: "reception" },
  { key: "treatment", icon: "wrench", mod: "treatment" },
  { key: "stock", icon: "stock", mod: "stock" },
  { key: "transport", icon: "truck", mod: "transport" },
  { key: "price", icon: "tag", mod: "price" },
  { key: "incident", icon: "alert", mod: "incident" },
] as const;
type Features = Record<(typeof AREAS)[number]["key"], boolean> & { approvals: boolean };

/** Gradual rollout: switch parts of the app on one at a time, so people learn one thing at once. */
export function FeaturesPage() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [f, setF] = useState<Features | null>(null);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  useEffect(() => { get<Features>("/settings/features").then(setF).catch((e) => setMsg({ error: errText(e), ok: "" })); }, [errText]);
  const save = (next: Features) => {
    setF(next);
    put<Features>("/settings/features", next).then((x) => { setF(x); setMsg({ error: "", ok: t("feat.saved") }); }).catch((e) => setMsg({ error: errText(e), ok: "" }));
  };
  return (
    <>
      <Link to="/admin" className="muted small">← {t("nav.admin")}</Link>
      <h1>{t("feat.title")}</h1>
      <p className="muted">{t("feat.help")}</p>
      <Alert kind="error">{msg.error}</Alert>
      <Alert kind="success">{msg.ok}</Alert>
      {f && <div className="list">
        {AREAS.map((a) => (
          <label key={a.key} className={`listitem row feat ${f[a.key] ? "on" : ""}`} data-mod={a.mod}>
            <span><span className="feat-ic" aria-hidden><Icon n={a.icon} /></span> <strong>{t(`feat.area.${a.key}`)}</strong>
              <div className="muted small">{t(`feat.desc.${a.key}`)}</div></span>
            <input type="checkbox" className="switch" checked={f[a.key]} onChange={(e) => save({ ...f, [a.key]: e.target.checked })} />
          </label>
        ))}
      </div>}
      {f && <>
        <h2>{t("feat.approvalsTitle")}</h2>
        <label className={`listitem row feat ${f.approvals ? "on" : ""}`} data-mod="admin">
          <span><span className="feat-ic" aria-hidden><Icon n="hand" /></span> <strong>{t("feat.approvals")}</strong>
            <div className="muted small">{t("feat.approvalsDesc")}</div></span>
          <input type="checkbox" className="switch" checked={f.approvals} onChange={(e) => save({ ...f, approvals: e.target.checked })} />
        </label>
      </>}
      <div className="alert info">{t("feat.note")}</div>
    </>
  );
}
