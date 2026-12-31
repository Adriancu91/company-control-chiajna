import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, get, post } from "../api/client";
import type { AttachmentOut, RemovalItem, RemovalOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthImage, PhotoInput } from "../components/Photo";
import { Alert, Loading, formatDateTime, useErrorText, Empty } from "../components/ui";
import { Icon } from "../components/Icon";

export const removalClass = (s: string) =>
  s === "completed" ? "ok" : s === "rejected" || s === "cancelled" ? "bad" : s === "approved" ? "" : "warn";

async function uploadRemovalPhoto(id: string, purpose: string, file: File): Promise<AttachmentOut> {
  const form = new FormData();
  form.append("file", file, file.name || "foto.jpg");
  form.append("entity_type", "removal");
  form.append("entity_id", id);
  form.append("purpose", purpose);
  return api<AttachmentOut>("POST", "/attachments", form);
}

type Scope = "all" | "mine" | "pending" | "gate";

export default function RemovalsPage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const { can } = useAuth();
  const [params] = useSearchParams();
  const [scope, setScope] = useState<Scope>((params.get("scope") as Scope) || (can("removal.gate_check") ? "gate" : can("removal.approve") ? "pending" : "all"));
  const [items, setItems] = useState<RemovalOut[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setItems(null);
    get<RemovalOut[]>(`/removals?scope=${scope}`).then(setItems).catch((e) => setError(errText(e)));
  }, [scope]); // eslint-disable-line react-hooks/exhaustive-deps
  const scopes: Scope[] = ["all", "mine", ...(can("removal.approve") ? ["pending" as Scope] : []), ...(can("removal.gate_check") ? ["gate" as Scope] : [])];
  return (
    <>
      <Link to="/paza" className="muted small">← {t("sec.title")}</Link>
      <div className="row">
        <h1>{t("sec.removals")}</h1>
        {can("removal.request") && <Link className="btn small" to="/iesiri/nou">＋ {t("rem.new")}</Link>}
      </div>
      <p className="muted small">{t("rem.help")}</p>
      <div className="chips">
        {scopes.map((s) => <button key={s} className={`chip ${scope === s ? "on" : ""}`} onClick={() => setScope(s)}>{t(`rem.scope.${s}`)}</button>)}
      </div>
      <Alert kind="error">{error}</Alert>
      {!items ? <Loading /> : items.length === 0 ? <Empty icon="stock" text={t("rem.none")} /> : (
        <div className="list" style={{ marginTop: ".6rem" }}>
          {items.map((r) => (
            <Link key={r.id} to={`/iesiri/${r.id}`} className="listitem removal">
              <div className="row"><strong>{r.code}</strong><span className={`badge ${removalClass(r.status)}`}>{t(`rem.status.${r.status}`)}</span></div>
              <div className="small">{r.items.map((i) => `${Number(i.quantity)} ${i.unit} ${i.description}`).join(", ")}</div>
              <div className="muted small">{r.requested_by.name} · {formatDateTime(r.created_at, i18n.language)}</div>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

const emptyItem = (): RemovalItem => ({ description: "", quantity: "1", unit: "buc" });

export function NewRemovalPage() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const nav = useNavigate();
  const [reason, setReason] = useState("");
  const [destination, setDestination] = useState("");
  const [items, setItems] = useState<RemovalItem[]>([emptyItem()]);
  const [photo, setPhoto] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const valid = reason.trim().length >= 5 && photo && items.every((i) => i.description.trim().length >= 2 && Number(i.quantity) > 0);
  const setItem = (n: number, patch: Partial<RemovalItem>) => setItems(items.map((it, i) => (i === n ? { ...it, ...patch } : it)));

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!photo) return;
    setBusy(true);
    setError("");
    let created: RemovalOut | null = null;
    try {
      created = await post<RemovalOut>("/removals", { reason, destination: destination || null, items });
      await uploadRemovalPhoto(created.id, "removal_before", photo);
      await post(`/removals/${created.id}/submit`, { version: created.version });
      nav(`/iesiri/${created.id}?sent=1`, { replace: true });
    } catch (err) {
      setError(errText(err));
      if (created) nav(`/iesiri/${created.id}`, { replace: true }); // the draft is kept, nothing is lost
    } finally { setBusy(false); }
  }

  return (
    <form className="card" onSubmit={save}>
      <h1>{t("rem.new")}</h1>
      <p className="muted small">{t("rem.newHelp")}</p>
      <label htmlFor="rr">{t("rem.reason")}</label>
      <textarea id="rr" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
      <label htmlFor="rd">{t("rem.destination")}</label>
      <input id="rd" value={destination} onChange={(e) => setDestination(e.target.value)} />
      <h2>{t("rem.items")}</h2>
      {items.map((it, n) => (
        <div key={n} className="card removal-item">
          <label htmlFor={`ri${n}`}>{t("rem.item")} {n + 1}</label>
          <input id={`ri${n}`} value={it.description} onChange={(e) => setItem(n, { description: e.target.value })} />
          <div className="grid2">
            <div><label htmlFor={`rq${n}`}>{t("rem.qty")}</label>
              <input id={`rq${n}`} inputMode="decimal" value={it.quantity} onChange={(e) => setItem(n, { quantity: e.target.value.replace(",", ".") })} /></div>
            <div><label htmlFor={`ru${n}`}>{t("rem.unit")}</label>
              <select id={`ru${n}`} value={it.unit} onChange={(e) => setItem(n, { unit: e.target.value })}>
                {["buc", "kg", "m", "l", "set"].map((u) => <option key={u} value={u}>{u}</option>)}
              </select></div>
          </div>
          {items.length > 1 && <button type="button" className="btn small secondary" onClick={() => setItems(items.filter((_, i) => i !== n))}>{t("rem.removeItem")}</button>}
        </div>
      ))}
      <button type="button" className="btn secondary small" onClick={() => setItems([...items, emptyItem()])}>＋ {t("rem.addItem")}</button>
      <h2>{t("rem.photoBefore")}</h2>
      <PhotoInput value={photo} onChange={setPhoto} label={t("rem.takePhoto")} />
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={busy || !valid}>{t("rem.send")}</button>
        <button type="button" className="btn secondary" onClick={() => nav(-1)}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}

export function RemovalDetailPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [x, setX] = useState<RemovalOut | null>(null);
  const [notice, setNotice] = useState(params.get("sent") ? t("rem.sent") : "");
  const [error, setError] = useState("");
  const load = useCallback(() => {
    get<RemovalOut>(`/removals/${id}`).then(setX).catch((e) => setError(errText(e)));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  if (!x) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const fmt = (s: string | null) => formatDateTime(s, i18n.language);
  const act = async (fn: () => Promise<RemovalOut>, msg: string) => {
    setError(""); setNotice("");
    try { setX(await fn()); setNotice(msg); } catch (e) { setError(errText(e)); load(); }
  };
  return (
    <>
      <Link to="/iesiri" className="muted small">← {t("sec.removals")}</Link>
      <div className="row"><h1>{x.code}</h1><span className={`badge ${removalClass(x.status)}`}>{t(`rem.status.${x.status}`)}</span></div>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      <div className="card">
        <p>{x.reason}</p>
        {x.destination && <div className="small"><Icon n="pin" /> {x.destination}</div>}
        <ul className="items">{x.items.map((i) => <li key={i.id}><strong>{Number(i.quantity)} {i.unit}</strong> {i.description}</li>)}</ul>
        <div className="muted small">{t("rem.requestedBy", { name: x.requested_by.name })} · {fmt(x.created_at)}</div>
        {x.approved_at && <div className="muted small"><Icon n="check" /> {t("rem.approvedBy", { name: x.approved_by?.name ?? t("common.auto") })} · {fmt(x.approved_at)}</div>}
        {x.decision_comment && <div className="small"><Icon n="chat" /> {x.decision_comment}</div>}
        {x.gate_checked_by && <div className="muted small"><Icon n="gate" /> {t("rem.checkedBy", { name: x.gate_checked_by.name })} · {fmt(x.gate_checked_at)}</div>}
        {x.gate_notes && <div className="small"><Icon n="gate" /> {x.gate_notes}</div>}
        {x.attachments.length > 0 && <div className="thumbs">{x.attachments.map((a) => <AuthImage key={a.id} id={a.id} alt={t(`rem.purpose.${a.purpose}`, { defaultValue: "" })} />)}</div>}
        {x.incidents.length > 0 && <div className="small"><Icon n="alert" /> {x.incidents.map((i) => <Link key={i.id} to={`/incidente/${i.id}`}>{i.code} </Link>)}</div>}
      </div>
      {x.actions.includes("submit") && <SubmitDraft x={x} onDone={(r) => { setX(r); setNotice(t("rem.sent")); }} />}
      {x.actions.includes("decide") && <DecideRemoval x={x} act={act} />}
      {x.actions.includes("gate_check") && <GateCheck x={x} act={act} />}
      {x.actions.includes("cancel") && (
        <button className="btn secondary block" onClick={() => act(() => post<RemovalOut>(`/removals/${x.id}/cancel`, { version: x.version }), t("rem.cancelled"))}>{t("rem.cancel")}</button>
      )}
    </>
  );
}

function SubmitDraft({ x, onDone }: { x: RemovalOut; onDone: (r: RemovalOut) => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [photo, setPhoto] = useState<File | null>(null);
  const [error, setError] = useState("");
  const has = x.attachments.some((a) => a.purpose === "removal_before");
  return (
    <div className="card action-panel warn">
      <h2>{t("rem.send")}</h2>
      {!has && <PhotoInput value={photo} onChange={setPhoto} label={t("rem.takePhoto")} />}
      <Alert kind="error">{error}</Alert>
      <button className="btn block" onClick={async () => {
        setError("");
        try {
          if (!has && photo) await uploadRemovalPhoto(x.id, "removal_before", photo);
          onDone(await post<RemovalOut>(`/removals/${x.id}/submit`, { version: x.version }));
        } catch (e) { setError(errText(e)); }
      }}>{t("rem.send")}</button>
    </div>
  );
}

function DecideRemoval({ x, act }: { x: RemovalOut; act: (fn: () => Promise<RemovalOut>, msg: string) => void }) {
  const { t } = useTranslation();
  const [comment, setComment] = useState("");
  const send = (decision: "approved" | "rejected") =>
    act(() => post<RemovalOut>(`/removals/${x.id}/decision`, { decision, comment: comment || null, version: x.version }), t(`rem.decided.${decision}`));
  return (
    <div className="card action-panel warn">
      <h2>{t("rem.decide")}</h2>
      <p className="muted small">{t("rem.decideHelp")}</p>
      <label htmlFor="rc">{t("tr.comment")}</label>
      <textarea id="rc" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
      <div className="actions">
        <button className="btn" onClick={() => send("approved")}>{t("rem.approve")}</button>
        <button className="btn secondary" disabled={comment.trim().length < 3} onClick={() => send("rejected")}>{t("rem.reject")}</button>
      </div>
    </div>
  );
}

function GateCheck({ x, act }: { x: RemovalOut; act: (fn: () => Promise<RemovalOut>, msg: string) => void }) {
  const { t } = useTranslation();
  const [photo, setPhoto] = useState<File | null>(null);
  const [matches, setMatches] = useState<boolean | null>(null);
  const [notes, setNotes] = useState("");
  const valid = matches !== null && (matches || notes.trim().length >= 5);
  return (
    <div className="card action-panel warn">
      <h2>{t("rem.gateCheck")}</h2>
      <p className="muted small">{t("rem.gateHelp")}</p>
      <PhotoInput value={photo} onChange={setPhoto} label={t("rem.takeGatePhoto")} />
      <div className="radio-row">
        <label className={`radio ${matches === true ? "on" : ""}`}><input type="radio" name="m" checked={matches === true} onChange={() => setMatches(true)} /> {t("rem.matches")}</label>
        <label className={`radio ${matches === false ? "on" : ""}`}><input type="radio" name="m" checked={matches === false} onChange={() => setMatches(false)} /> {t("rem.mismatch")}</label>
      </div>
      {matches === false && <><label htmlFor="gn">{t("rem.whatDiffers")}</label>
        <textarea id="gn" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></>}
      <button className="btn block" disabled={!valid} onClick={() => act(async () => {
        const a = photo ? await uploadRemovalPhoto(x.id, "removal_gate", photo) : null;
        return post<RemovalOut>(`/removals/${x.id}/gate-check`, { matches, notes: notes || null, gate_photo_id: a?.id ?? null, version: x.version });
      }, matches ? t("rem.letOut") : t("rem.incidentRaised"))}>{t("rem.confirmCheck")}</button>
    </div>
  );
}
