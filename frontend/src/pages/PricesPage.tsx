import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { get, post } from "../api/client";
import type { CategoryOut, PartnerOut, PriceSheetOut, PriceVersionOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, formatDateTime, useErrorText, useOnline } from "../components/ui";
import { Icon } from "../components/Icon";

const today = () => new Date().toISOString().slice(0, 10);

/** Module D: price sheets per partner and category, with versions and approval. */
export default function PricesPage() {
  const { t, i18n } = useTranslation();
  const { can, user } = useAuth();
  const errText = useErrorText();
  const online = useOnline();
  const [sheets, setSheets] = useState<PriceSheetOut[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [proposing, setProposing] = useState<{ partner?: string; category?: string } | null>(null);
  const [filter, setFilter] = useState<"all" | "pending" | "expiring">("all");

  const load = useCallback(() => {
    get<PriceSheetOut[]>("/prices").then(setSheets).catch((e) => setError(errText(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);

  if (!sheets) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const pending = sheets.filter((s) => s.versions.some((v) => v.status === "pending_approval"));
  const expiring = sheets.filter((s) => s.current?.expiring);
  const shown = filter === "pending" ? pending : filter === "expiring" ? expiring : sheets;
  const name = (c: CategoryOut) => (i18n.language === "en" ? c.name_en : c.name_ro);

  async function decide(v: PriceVersionOut, decision: "approved" | "rejected", comment: string | null) {
    setError("");
    setNotice("");
    try {
      await post(`/price-versions/${v.id}/decision`, { decision, comment });
      setNotice(t(decision === "approved" ? "price.approvedMsg" : "price.rejectedMsg"));
      load();
    } catch (e) {
      setError(errText(e));
    }
  }

  return (
    <>
      <div className="row">
        <h1 style={{ margin: 0 }}>{t("price.title")}</h1>
        {can("price.propose") && !proposing && <button className="btn small" onClick={() => setProposing({})}>＋ {t("price.new")}</button>}
      </div>
      <p className="muted small">{t("price.help")}</p>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      {expiring.length > 0 && <div className="alert info"><Icon n="clock" /> {t("price.expiringBanner", { n: expiring.length })}</div>}
      {proposing && (
        <ProposeForm initial={proposing} onCancel={() => setProposing(null)}
          onDone={() => { setProposing(null); setNotice(t("price.proposedMsg")); load(); }} />
      )}
      <div className="chips">
        {(["all", "pending", "expiring"] as const).map((f) => (
          <button key={f} className={`chip ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>
            {t(`price.filter.${f}`)}{f === "pending" ? ` (${pending.length})` : f === "expiring" ? ` (${expiring.length})` : ""}
          </button>
        ))}
      </div>
      {shown.length === 0 && <p className="muted">{t("price.none")}</p>}
      {shown.map((s) => (
        <div key={s.id} className="card price-sheet">
          <div className="row">
            <div>
              <strong>{s.partner.name}</strong> · {name(s.category)}
            </div>
            {s.current
              ? <span className={`badge ${s.current.expiring ? "warn" : "ok"}`}>{Number(s.current.price)} {s.current.currency}/{s.current.unit}</span>
              : <span className="badge bad">{t("price.noCurrent")}</span>}
          </div>
          {s.current && (
            <div className="muted small">
              {t("price.validRange", { from: s.current.valid_from, to: s.current.valid_to ?? t("price.openEnded") })}
              {s.current.expiring && <strong className="bad-text"> · {t("price.expiringSoon")}</strong>}
            </div>
          )}
          {s.versions.filter((v) => v.status === "pending_approval").map((v) => (
            <PendingVersion key={v.id} v={v} canDecide={s.actions.includes("decide") && v.negotiator.id !== user?.id}
              online={online} onDecide={(d, c) => decide(v, d, c)} />
          ))}
          <details>
            <summary className="small">{t("price.history", { n: s.versions.length })}</summary>
            {s.versions.map((v) => (
              <div key={v.id} className="small hist">
                <strong>v{v.version_no}</strong> · {Number(v.price)} {v.currency}/{v.unit} · {v.valid_from} → {v.valid_to ?? "…"}{" "}
                <span className={`badge ${v.status === "approved" ? "ok" : v.status === "rejected" ? "bad" : v.status === "superseded" ? "" : "warn"}`}>{t(`price.status.${v.status}`)}</span>
                <div className="muted">
                  {t("price.negotiatedBy", { name: v.negotiator.name, date: v.negotiated_at })}
                  {v.approved_at && ` · ${t("price.approvedBy", { name: v.approved_by?.name ?? t("common.auto"), date: formatDateTime(v.approved_at, i18n.language) })}`}
                  {v.decision_comment && ` · „${v.decision_comment}”`}
                </div>
              </div>
            ))}
          </details>
          {s.actions.includes("propose") && !proposing && (
            <button className="btn small secondary" onClick={() => setProposing({ partner: s.partner.id, category: s.category.id })}>{t("price.newVersion")}</button>
          )}
        </div>
      ))}
    </>
  );
}

function PendingVersion({ v, canDecide, online, onDecide }: {
  v: PriceVersionOut; canDecide: boolean; online: boolean; onDecide: (d: "approved" | "rejected", c: string | null) => void;
}) {
  const { t } = useTranslation();
  const [rejecting, setRejecting] = useState(false);
  const [comment, setComment] = useState("");
  return (
    <div className="pending-version">
      <div className="small">
        <Icon n="wait" /> <strong>v{v.version_no}: {Number(v.price)} {v.currency}/{v.unit}</strong> · {v.valid_from} → {v.valid_to ?? "…"} · {t("price.negotiatedBy", { name: v.negotiator.name, date: v.negotiated_at })}
      </div>
      {v.notes && <div className="muted small">„{v.notes}”</div>}
      {!canDecide && <div className="muted small">{t("price.waitingApproval")}</div>}
      {canDecide && (
        <>
          {!online && <div className="alert error">{t("tr.onlineOnly")}</div>}
          {rejecting && (
            <>
              <label htmlFor={`rc-${v.id}`}>{t("tr.a.rejectReason")}</label>
              <textarea id={`rc-${v.id}`} rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
            </>
          )}
          <div className="actions">
            {!rejecting && <button className="btn small" disabled={!online} onClick={() => onDecide("approved", null)}><Icon n="check" /> {t("tr.a.approve")}</button>}
            {rejecting
              ? <button className="btn small danger" disabled={!online || comment.trim().length < 3} onClick={() => onDecide("rejected", comment)}>{t("tr.a.confirmReject")}</button>
              : <button className="btn small secondary" disabled={!online} onClick={() => setRejecting(true)}>{t("tr.a.reject")}</button>}
          </div>
        </>
      )}
    </div>
  );
}

function ProposeForm({ initial, onCancel, onDone }: {
  initial: { partner?: string; category?: string }; onCancel: () => void; onDone: () => void;
}) {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [partners, setPartners] = useState<PartnerOut[]>([]);
  const [cats, setCats] = useState<CategoryOut[]>([]);
  const [f, setF] = useState({
    partner_id: initial.partner ?? "", category_id: initial.category ?? "", price: "", currency: "RON", unit: "kg",
    negotiated_at: today(), valid_from: today(), valid_to: "", notes: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    get<PartnerOut[]>("/partners").then(setPartners).catch(() => undefined);
    get<CategoryOut[]>("/cargo-categories").then(setCats).catch(() => undefined);
  }, []);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const valid = f.partner_id && f.category_id && /^\d{1,7}(\.\d{1,4})?$/.test(f.price) && Number(f.price) > 0 && f.valid_from;
  return (
    <form className="card action-panel warn" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      setError("");
      try {
        await post("/price-versions", { ...f, valid_to: f.valid_to || null, notes: f.notes || null });
        onDone();
      } catch (err) {
        setError(errText(err));
      } finally {
        setBusy(false);
      }
    }}>
      <h2>{t("price.new")}</h2>
      <p className="muted small">{t("price.proposeHelp")}</p>
      <label htmlFor="pp">{t("tr.f.partner")}</label>
      <select id="pp" value={f.partner_id} onChange={set("partner_id")} required>
        <option value="">—</option>
        {partners.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
      <label htmlFor="pk">{t("tr.cargo.category")}</label>
      <select id="pk" value={f.category_id} onChange={set("category_id")} required>
        <option value="">—</option>
        {cats.map((c) => <option key={c.id} value={c.id}>{i18n.language === "en" ? c.name_en : c.name_ro}</option>)}
      </select>
      <div className="grid2">
        <div>
          <label htmlFor="pv">{t("tr.price.price")}</label>
          <input id="pv" inputMode="decimal" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value.replace(",", ".") })} required />
        </div>
        <div>
          <label htmlFor="pu">{t("price.unit")}</label>
          <select id="pu" value={`${f.currency}/${f.unit}`} onChange={(e) => { const [currency, unit] = e.target.value.split("/"); setF({ ...f, currency, unit }); }}>
            {["RON/kg", "RON/t", "EUR/kg", "EUR/t"].map((u) => <option key={u} value={u}>{u}</option>)}
          </select>
        </div>
      </div>
      <div className="grid2">
        <div>
          <label htmlFor="pf">{t("price.validFrom")}</label>
          <input id="pf" type="date" value={f.valid_from} onChange={set("valid_from")} required />
        </div>
        <div>
          <label htmlFor="pt">{t("price.validTo")}</label>
          <input id="pt" type="date" value={f.valid_to} onChange={set("valid_to")} />
        </div>
      </div>
      <label htmlFor="pn">{t("price.negotiatedAt")}</label>
      <input id="pn" type="date" value={f.negotiated_at} onChange={set("negotiated_at")} required />
      <label htmlFor="pno">{t("tr.f.notes")}</label>
      <textarea id="pno" rows={2} value={f.notes} onChange={set("notes")} />
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={busy || !valid}>{t("price.submit")}</button>
        <button type="button" className="btn secondary" onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
