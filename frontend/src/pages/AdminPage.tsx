import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import type { CategoryOut, PartnerOut, VehicleOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, useErrorText } from "../components/ui";

export default function AdminPage() {
  const { t } = useTranslation();
  const { can } = useAuth();
  return (
    <>
      <h1>{t("nav.admin")}</h1>
      <div className="list">
        {can("user.read") && <Link className="listitem" to="/admin/utilizatori">👥 {t("nav.users")}</Link>}
        {can("role.manage") && <Link className="listitem" to="/admin/roluri">🔑 {t("nav.roles")}</Link>}
        {can("nomenclature.manage") && <Link className="listitem" to="/admin/nomenclatoare">🏭 {t("nom.title")}</Link>}
        {can("audit.read") && <Link className="listitem" to="/audit">📜 {t("nav.audit")}</Link>}
        <Link className="listitem" to="/sincronizare">◐ {t("sync.title")}</Link>
      </div>
    </>
  );
}

export function NomenclaturePage() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [partners, setPartners] = useState<PartnerOut[]>([]);
  const [vehicles, setVehicles] = useState<VehicleOut[]>([]);
  const [p, setP] = useState({ name: "", city: "", location: "", address: "" });
  const [v, setV] = useState({ registration: "", kind: "truck" });
  const [cats, setCats] = useState<CategoryOut[]>([]);
  const [c, setC] = useState({ code: "", name_ro: "", name_en: "", waste_code: "", product_code: "", ref_lot: "" });
  const [msg, setMsg] = useState({ error: "", ok: "" });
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
          <div key={x.id} className="listitem"><strong>{x.name}</strong>
            <div className="muted small">{x.city ?? ""} · {x.locations.map((l) => l.name).join(", ") || "—"}</div></div>
        ))}
      </div>
      <form className="card" onSubmit={wrap(() => post("/partners", { name: p.name, city: p.city || null, locations: p.location ? [{ name: p.location, address: p.address || null }] : [] }).then(() => setP({ name: "", city: "", location: "", address: "" })))}>
        <h3>{t("nom.newPartner")}</h3>
        <label htmlFor="pn">{t("nom.name")}</label><input id="pn" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} required />
        <label htmlFor="pc">{t("nom.city")}</label><input id="pc" value={p.city} onChange={(e) => setP({ ...p, city: e.target.value })} />
        <label htmlFor="pl">{t("nom.location")}</label><input id="pl" value={p.location} onChange={(e) => setP({ ...p, location: e.target.value })} />
        <label htmlFor="pa">{t("nom.address")}</label><input id="pa" value={p.address} onChange={(e) => setP({ ...p, address: e.target.value })} />
        <button className="btn">{t("common.create")}</button>
      </form>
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
