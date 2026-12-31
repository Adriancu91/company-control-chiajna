import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { get, post } from "../api/client";
import type { IncidentOut, Ref, TransportDetail } from "../api/types";
import { AuthImage } from "../components/Photo";
import { Alert, Loading, formatDateTime, useErrorText, Empty } from "../components/ui";
import { Icon } from "../components/Icon";

const sevClass = (s: string) => (s === "high" ? "bad" : s === "medium" ? "warn" : "");

export default function IncidentsPage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [filter, setFilter] = useState<"open" | "closed" | "">("open");
  const [items, setItems] = useState<IncidentOut[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    get<IncidentOut[]>(`/incidents${filter ? `?status=${filter}` : ""}`).then(setItems).catch((e) => setError(errText(e)));
  }, [filter]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <div className="row">
        <h1>{t("inc.title")}</h1>
        <Link className="btn small" to="/incidente/nou">+ {t("inc.report")}</Link>
      </div>
      <div className="chips">
        {(["open", "closed", ""] as const).map((f) => (
          <button key={f || "all"} className={`chip ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>{t(`inc.filter.${f || "all"}`)}</button>
        ))}
      </div>
      <Alert kind="error">{error}</Alert>
      {!items ? <Loading /> : items.length === 0 ? <Empty icon="done" text={t("inc.empty")} hint={t("empty.incidentsHint")} /> : (
        <div className="list" style={{ marginTop: ".8rem" }}>
          {items.map((i) => (
            <Link key={i.id} to={`/incidente/${i.id}`} className="listitem">
              <div className="row">
                <strong>{i.code}</strong>
                <span className={`badge ${i.status === "closed" ? "ok" : "bad"}`}>{t(`inc.status.${i.status}`)}</span>
              </div>
              <div className="small"><span className={`badge ${sevClass(i.severity)}`}>{t(`inc.sev.${i.severity}`)}</span> {t(`inc.cat.${i.category}`)}{i.source_code ? ` · ${i.source_code}` : ""}</div>
              <div className="muted small">{formatDateTime(i.created_at, i18n.language)} · {i.auto_generated || !i.reported_by ? t("inc.auto") : i.reported_by.name}</div>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

export function IncidentDetailPage() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [x, setX] = useState<IncidentOut | null>(null);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    get<IncidentOut>(`/incidents/${id}`).then(setX).catch((e) => setError(errText(e)));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!x) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const fmt = (s: string | null) => formatDateTime(s, i18n.language);
  return (
    <>
      <Link to="/incidente" className="muted small">← {t("inc.title")}</Link>
      <div className="row"><h1>{x.code}</h1><span className={`badge ${x.status === "closed" ? "ok" : "bad"}`}>{t(`inc.status.${x.status}`)}</span></div>
      <div className="card">
        <div><span className={`badge ${sevClass(x.severity)}`}>{t(`inc.sev.${x.severity}`)}</span> <strong>{t(`inc.cat.${x.category}`)}</strong></div>
        <p>{x.description}</p>
        {x.source_code && <SourceLink x={x} />}
        <div className="muted small">{x.auto_generated || !x.reported_by ? t("inc.auto") : t("inc.reportedBy", { name: x.reported_by.name })} · {fmt(x.created_at)}</div>
        {x.responsible && <div className="muted small">{t("inc.responsible", { name: x.responsible.name })}</div>}
        {x.investigator && <div className="muted small"><Icon n="search" /> {t("inc.investigator", { name: x.investigator.name })}</div>}
        {x.attachments.length > 0 && <div className="thumbs">{x.attachments.map((a) => <AuthImage key={a.id} id={a.id} alt="" />)}</div>}
      </div>
      {x.status === "awaiting_approval" && x.resolution_notes && (
        <div className="card"><h2>{t("inc.proposed")}</h2><p>{x.resolution_notes}</p></div>
      )}
      <Workflow x={x} onChange={setX} />
      {x.status === "closed" && (
        <div className="card"><h2>{t("inc.resolution")}</h2><p>{x.resolution_notes}</p>
          <div className="muted small">{x.closed_by?.name} · {fmt(x.closed_at)}</div></div>
      )}
      {x.actions.includes("close") && (
        <div className="card action-panel warn">
          <h2>{t("inc.close")}</h2>
          <p className="muted small">{t("inc.closeHelp")}</p>
          <label htmlFor="rn">{t("inc.resolution")}</label>
          <textarea id="rn" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
          <Alert kind="error">{error}</Alert>
          <button className="btn block" disabled={busy || notes.trim().length < 5} onClick={async () => {
            setBusy(true);
            setError("");
            try {
              setX(await post<IncidentOut>(`/incidents/${x.id}/close`, { resolution_notes: notes, version: x.version }));
            } catch (e) { setError(errText(e)); } finally { setBusy(false); }
          }}>{t("inc.close")}</button>
        </div>
      )}
      <details className="card"><summary><strong>{t("tr.history")}</strong></summary>
        {x.history.map((h, i) => (
          <div key={i} className="small hist"><strong>{t(`inc.status.${h.to_status}`)}</strong> · {h.changed_by?.name ?? "—"} · {fmt(h.changed_at)}{h.note && <div className="muted">{h.note}</div>}</div>
        ))}
      </details>
    </>
  );
}

const CATS = ["other", "seal_damaged", "seal_mismatch", "missing_documents", "unauthorized_vehicle", "unauthorized_visitor", "unapproved_removal", "weight_discrepancy", "missing_shift"];

function SourceLink({ x }: { x: IncidentOut }) {
  const to = {
    transport: `/transporturi/${x.source_entity_id}`,
    removal: `/iesiri/${x.source_entity_id}`,
    visit: "/poarta",
    shift: "/ture",
  }[x.source_entity_type ?? ""];
  const icon = { transport: "truck", removal: "stock", visit: "gate", shift: "clock" }[x.source_entity_type ?? ""] ?? "link";
  return <div className="small">{icon} {to ? <Link to={to}>{x.source_code}</Link> : x.source_code}</div>;
}

function Workflow({ x, onChange }: { x: IncidentOut; onChange: (i: IncidentOut) => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [people, setPeople] = useState<Ref[]>([]);
  const [who, setWho] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const canAssign = x.actions.includes("assign");
  useEffect(() => {
    if (canAssign) get<Ref[]>("/incident-investigators").then(setPeople).catch(() => undefined);
  }, [canAssign]);
  const run = async (path: string, body: Record<string, unknown>) => {
    setBusy(true); setError("");
    try { onChange(await post<IncidentOut>(`/incidents/${x.id}/${path}`, { ...body, version: x.version })); setText(""); }
    catch (e) { setError(errText(e)); } finally { setBusy(false); }
  };
  const blocked = [x.reported_by?.id, x.responsible?.id];
  return (
    <>
      {canAssign && (
        <div className="card action-panel">
          <h2>{t("inc.assign")}</h2>
          <p className="muted small">{t("inc.assignHelp")}</p>
          <label htmlFor="inv">{t("inc.investigatorLabel")}</label>
          <select id="inv" value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">—</option>
            {people.filter((p) => !blocked.includes(p.id)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <Alert kind="error">{error}</Alert>
          <button className="btn block" disabled={busy || !who} onClick={() => run("assign", { investigator_user_id: who })}>{t("inc.assign")}</button>
        </div>
      )}
      {x.actions.includes("propose") && (
        <div className="card action-panel warn">
          <h2>{t("inc.propose")}</h2>
          <label htmlFor="pr">{t("inc.resolution")}</label>
          <textarea id="pr" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          <Alert kind="error">{error}</Alert>
          <button className="btn block" disabled={busy || text.trim().length < 5} onClick={() => run("propose", { resolution_notes: text })}>{t("inc.propose")}</button>
        </div>
      )}
      {x.actions.includes("decide") && (
        <div className="card action-panel warn">
          <h2>{t("inc.decide")}</h2>
          <label htmlFor="dc">{t("tr.comment")}</label>
          <textarea id="dc" rows={2} value={text} onChange={(e) => setText(e.target.value)} />
          <Alert kind="error">{error}</Alert>
          <div className="actions">
            <button className="btn" disabled={busy} onClick={() => run("decision", { decision: "approved", comment: text || null })}>{t("inc.approveClose")}</button>
            <button className="btn secondary" disabled={busy || text.trim().length < 3} onClick={() => run("decision", { decision: "rejected", comment: text })}>{t("inc.sendBack")}</button>
          </div>
        </div>
      )}
    </>
  );
}

export function NewIncidentPage() {
  const { t } = useTranslation();
  const errText = useErrorText();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const transportId = params.get("transport");
  const sourceType = params.get("source_type");
  const sourceId = params.get("source_id");
  const [transport, setTransport] = useState<TransportDetail | null>(null);
  const [form, setForm] = useState({
    category: params.get("category") ?? "other",
    severity: "medium",
    description: params.get("text") ? `${params.get("text")}: ` : "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (transportId) get<TransportDetail>(`/transports/${transportId}`).then(setTransport).catch(() => undefined);
  }, [transportId]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const inc = await post<IncidentOut>("/incidents", sourceType
        ? { ...form, source_type: sourceType, source_id: sourceId }
        : { ...form, transport_id: transportId });
      nav(`/incidente/${inc.id}`, { replace: true });
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }
  return (
    <form className="card" onSubmit={submit}>
      <h1>{t("inc.report")}</h1>
      {transport && <div className="small"><Icon n="truck" /> {transport.code} · {transport.partner}</div>}
      {sourceType && <div className="small">{t(`inc.source.${sourceType}`)}</div>}
      <label htmlFor="cat">{t("inc.category")}</label>
      <select id="cat" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
        {CATS.map((c) => <option key={c} value={c}>{t(`inc.cat.${c}`)}</option>)}
      </select>
      <label htmlFor="sev">{t("inc.severity")}</label>
      <select id="sev" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
        {["low", "medium", "high"].map((s) => <option key={s} value={s}>{t(`inc.sev.${s}`)}</option>)}
      </select>
      <label htmlFor="desc">{t("inc.description")}</label>
      <textarea id="desc" rows={4} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} required />
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={busy || form.description.trim().length < 5}>{t("inc.send")}</button>
        <button type="button" className="btn secondary" onClick={() => nav(-1)}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
