import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api, get, post } from "../api/client";
import type { AttachmentOut, TransportDetail } from "../api/types";
import { AuthImage, PhotoInput, openAttachment } from "../components/Photo";
import { Alert, Loading, formatDateTime, useErrorText, useOnline } from "../components/ui";
import { submit as queueSubmit } from "../offline/queue";
import { statusClass, steps } from "./transportUtil";

const ICON: Record<string, string> = { done: "✔", current: "⏳", todo: "○", bad: "⚠", off: "–" };

async function uploadNow(transportId: string, purpose: string, file: File): Promise<AttachmentOut> {
  const form = new FormData();
  form.append("file", file, file.name || "foto.jpg");
  form.append("entity_type", "transport");
  form.append("entity_id", transportId);
  form.append("purpose", purpose);
  return api<AttachmentOut>("POST", "/attachments", form);
}

function Panel({ title, children, tone }: { title: string; children: ReactNode; tone?: "warn" | "bad" }) {
  return (
    <div className={`card action-panel ${tone ?? ""}`}>
      <h2>{title}</h2>
      {children}
    </div>
  );
}

export default function TransportDetailPage() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const online = useOnline();
  const [x, setX] = useState<TransportDetail | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    get<TransportDetail>(`/transports/${id}`).then(setX).catch((e) => setError(errText(e)));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);

  async function run(fn: () => Promise<unknown>, ok?: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const r = await fn();
      if (r && typeof r === "object" && "code" in r && "actions" in r) setX(r as TransportDetail);
      else load();
      if (ok) setNotice(ok);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  if (!x) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const can = (a: string) => x.actions.includes(a as never);
  const docs = x.attachments.filter((a) => a.purpose === "document");
  const fmt = (iso: string | null) => formatDateTime(iso, i18n.language);

  return (
    <>
      <Link to="/transporturi" className="muted small">← {t("tr.title")}</Link>
      <div className="row" style={{ marginTop: ".3rem" }}>
        <h1 style={{ margin: 0 }}>{x.code}</h1>
        <span className={`badge ${statusClass(x.status)}`}>{t(`tr.status.${x.status}`)}</span>
      </div>
      <div className="card">
        <div><strong>{x.partner ?? "—"}</strong>{x.destination ? ` · ${x.destination}` : ""}</div>
        <div className="muted small">{fmt(x.scheduled_at)}</div>
        <div className="small">🚚 {x.truck ?? "—"}{x.trailer ? ` / ${x.trailer}` : ""} · 👤 {x.driver?.name ?? "—"}</div>
        <div className="muted small">
          {t("tr.f.responsible")}: {x.responsible?.name ?? "—"} · {t("tr.f.delivery_rep")}: {x.delivery_rep?.name ?? "—"}
        </div>
        {x.notes && <div className="small" style={{ marginTop: ".4rem" }}>{x.notes}</div>}
        {can("edit") && <Link className="btn small secondary" style={{ marginTop: ".6rem" }} to={`/transporturi/${x.id}/editare`}>{t("common.edit")}</Link>}
      </div>

      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      {x.incidents.some((i) => i.status !== "closed") && (
        <div className="alert error">
          ⚠ {t("tr.incidentBanner")}{" "}
          {x.incidents.filter((i) => i.status !== "closed").map((i) => (
            <Link key={i.id} to={`/incidente/${i.id}`}><strong>{i.code}</strong> ({t(`inc.cat.${i.category}`)}) </Link>
          ))}
        </div>
      )}

      <ol className="steps">
        {steps(x).map((s) => (
          <li key={s.key} className={s.state}>
            <span className="ic">{ICON[s.state]}</span>
            {t(`tr.step.${s.key}`)}
            {s.key === "prices" && <span className="muted small"> · {t("tr.pricesPhase3")}</span>}
            {s.extra && <span className="muted small"> · {s.extra}</span>}
          </li>
        ))}
      </ol>

      {/* ---------------- actions for the current user ---------------- */}
      {can("assign") && (
        <Panel title={t("tr.a.assign")}>
          <p className="muted small">{t("tr.a.assignHelp")}</p>
          <button className="btn block" disabled={busy} onClick={() => run(() => post(`/transports/${x.id}/assign`))}>{t("tr.a.assign")}</button>
        </Panel>
      )}
      {(can("upload_document") || can("submit_documentation")) && (
        <DocumentsPanel x={x} busy={busy} run={run} />
      )}
      {can("decide_documentation") && (
        <DecisionPanel title={t("tr.a.decideDocs")} help={t("tr.a.decideDocsHelp")} online={online} busy={busy}
          onDecide={(decision, comment) => run(() => post(`/transports/${x.id}/documentation-decision`, { decision, comment }))} />
      )}
      {can("register_seal") && <SealWizard x={x} onDone={(r) => { setNotice(r === "queued" ? t("tr.seal.queued") : t("tr.seal.sent")); load(); }} />}
      {can("verify_seal_origin") && <VerifyOrigin x={x} busy={busy} run={run} />}
      {can("decide_departure") && (
        <DecisionPanel title={t("tr.a.decideDeparture")} help={t("tr.a.decideDepartureHelp")} online={online} busy={busy}
          onDecide={(decision, comment) => run(() => post(`/transports/${x.id}/departure-decision`, { decision, comment }))} />
      )}
      {can("gate_exit") && <GateExit x={x} busy={busy} online={online} run={run} />}
      {can("announce_delivery") && (
        <Panel title={t("tr.a.announce")}>
          <p className="muted small">{t("tr.a.announceHelp")}</p>
          <button className="btn secondary block" disabled={busy} onClick={() => run(() => post(`/transports/${x.id}/delivery`, {}), t("tr.a.announced"))}>{t("tr.a.announce")}</button>
        </Panel>
      )}
      {can("confirm_arrival") && (
        <Panel title={t("tr.a.arrive")}>
          {!x.delivery && <p className="muted small">{t("tr.a.notAnnounced")}</p>}
          <button className="btn block" disabled={busy || !x.delivery} onClick={() => run(() => post(`/transports/${x.id}/arrive`))}>{t("tr.a.arrive")}</button>
        </Panel>
      )}
      {can("verify_destination") && <VerifyDestination x={x} online={online} onResult={setX} />}

      {/* ---------------- record ---------------- */}
      {x.seals.length > 0 && (
        <div className="card">
          <h2>{t("tr.seals")}</h2>
          {x.seals.map((s) => (
            <div key={s.id} className="seal">
              <div className="row">
                <strong>{s.seal_number ?? t("tr.seal.hidden")}</strong>
                <span className={`badge ${s.status.startsWith("verified") ? "ok" : s.status === "installed" ? "warn" : "bad"}`}>{t(`tr.sealStatus.${s.status}`)}</span>
              </div>
              <div className="muted small">{t("tr.seal.installedBy", { name: s.installed_by.name })} · {fmt(s.installed_at)}</div>
              <div className="thumbs"><AuthImage id={s.photo_attachment_id} alt={t("tr.seal.photo")} />
                {s.verifications.filter((v) => v.photo_attachment_id).map((v) => <AuthImage key={v.verified_at} id={v.photo_attachment_id as string} alt="" />)}
              </div>
              {s.verifications.map((v) => (
                <div key={v.verified_at} className="small">
                  {v.number_matches && v.integrity === "intact" ? "✔" : "⚠"} {t(`tr.seal.stage.${v.stage}`)}: {v.verified_by.name} · {fmt(v.verified_at)}
                  {!v.number_matches && ` · ${t("tr.seal.numberDiffers")}`}{v.integrity === "damaged" && ` · ${t("tr.seal.damaged")}`}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}

      {x.attachments.length > 0 && (
        <div className="card">
          <h2>{t("tr.files", { n: x.attachments.length })}</h2>
          <div className="list">
            {x.attachments.map((a) => (
              <button key={a.id} className="listitem file" onClick={() => void openAttachment(a.id).catch((e) => setError(errText(e)))}>
                <span>{a.mime_type.startsWith("image/") ? "🖼" : "📄"} {t(`tr.purpose.${a.purpose}`)}</span>
                <span className="muted small">{a.uploaded_by_name} · {fmt(a.uploaded_at)}</span>
              </button>
            ))}
          </div>
          {docs.length === 0 && null}
        </div>
      )}

      {x.approvals.length > 0 && (
        <div className="card">
          <h2>{t("tr.approvals")}</h2>
          {x.approvals.map((a) => (
            <div key={a.id} className="small">
              <span className={`badge ${a.decision === "approved" ? "ok" : a.decision === "rejected" ? "bad" : "warn"}`}>{t(`tr.decision.${a.decision}`)}</span>{" "}
              {t(`tr.approvalType.${a.approval_type}`)} · {a.decided_by?.name ?? a.requested_by?.name ?? ""} · {fmt(a.decided_at ?? a.requested_at)}
              {a.comment && <div className="muted">„{a.comment}”</div>}
            </div>
          ))}
        </div>
      )}

      <details className="card">
        <summary><strong>{t("tr.history")}</strong></summary>
        {x.history.map((h, i) => (
          <div key={i} className="small hist">
            <strong>{t(`tr.status.${h.to_status}`)}</strong> · {h.changed_by?.name ?? "—"} · {fmt(h.changed_at)}
            {h.reason && <div className="muted">{h.reason}</div>}
          </div>
        ))}
      </details>

      <div className="actions">
        {can("report_incident") && <Link className="btn secondary small" to={`/incidente/nou?transport=${x.id}`}>⚠ {t("inc.report")}</Link>}
        {can("cancel") && <CancelButton x={x} busy={busy} run={run} />}
      </div>
    </>
  );
}

// ---------------------------------------------------------------- panels

type Run = (fn: () => Promise<unknown>, ok?: string) => Promise<void>;

function DocumentsPanel({ x, busy, run }: { x: TransportDetail; busy: boolean; run: Run }) {
  const { t } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const docs = x.attachments.filter((a) => a.purpose === "document");
  const can = (a: string) => x.actions.includes(a as never);
  return (
    <Panel title={t("tr.a.documents")}>
      <p className="muted small">{t("tr.a.documentsHelp")}</p>
      {docs.length > 0 && <div className="small">📄 {t("tr.a.docsAttached", { n: docs.length })}</div>}
      {can("upload_document") && (
        <>
          <PhotoInput value={file} onChange={setFile} label={t("tr.a.addDocument")} accept="image/*,application/pdf" />
          {file && (
            <button className="btn secondary block" disabled={busy} onClick={() => run(async () => {
              const r = await queueSubmit({ kind: "upload", label: `${x.code} · ${t("tr.purpose.document")}`, transportId: x.id, purpose: "document", file, filename: file.name, capturedAt: new Date().toISOString() });
              setFile(null);
              return r;
            }, t("tr.a.docUploaded"))}>⬆ {t("tr.a.upload")}</button>
          )}
        </>
      )}
      {can("submit_documentation") && (
        <button className="btn block" style={{ marginTop: ".6rem" }} disabled={busy || docs.length === 0}
          onClick={() => run(() => post(`/transports/${x.id}/submit-documentation`))}>{t("tr.a.submitDocs")} ▸</button>
      )}
    </Panel>
  );
}

function DecisionPanel({ title, help, online, busy, onDecide }: {
  title: string; help: string; online: boolean; busy: boolean;
  onDecide: (d: "approved" | "rejected", comment: string | null) => void;
}) {
  const { t } = useTranslation();
  const [comment, setComment] = useState("");
  const [rejecting, setRejecting] = useState(false);
  return (
    <Panel title={title} tone="warn">
      <p className="muted small">{help}</p>
      {!online && <div className="alert error">{t("tr.onlineOnly")}</div>}
      {rejecting && (
        <>
          <label htmlFor="cm">{t("tr.a.rejectReason")}</label>
          <textarea id="cm" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
        </>
      )}
      <div className="actions">
        {!rejecting && <button className="btn" disabled={busy || !online} onClick={() => onDecide("approved", comment || null)}>✔ {t("tr.a.approve")}</button>}
        {rejecting
          ? <button className="btn danger" disabled={busy || !online || comment.trim().length < 3} onClick={() => onDecide("rejected", comment)}>{t("tr.a.confirmReject")}</button>
          : <button className="btn secondary" disabled={busy || !online} onClick={() => setRejecting(true)}>{t("tr.a.reject")}</button>}
      </div>
    </Panel>
  );
}

/** W4: three steps for the driver – number, photo, check and send (works offline). */
function SealWizard({ x, onDone }: { x: TransportDetail; onDone: (r: unknown) => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [step, setStep] = useState(1);
  const [number, setNumber] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const previous = x.seals.find((s) => ["mismatch", "damaged", "replaced"].includes(s.status));
  return (
    <Panel title={`${t("tr.seal.title")} · ${t("tr.seal.step", { n: step })}`} tone="warn">
      {previous && step === 1 && <div className="alert info">{t("tr.seal.newNeeded")}</div>}
      {step === 1 && (
        <>
          <label htmlFor="sn">{t("tr.seal.number")}</label>
          <input id="sn" inputMode="text" autoCapitalize="characters" value={number} onChange={(e) => setNumber(e.target.value.toUpperCase())} />
          <button className="btn block" disabled={number.trim().length < 3} onClick={() => setStep(2)}>{t("tr.seal.continue")}</button>
        </>
      )}
      {step === 2 && (
        <>
          <p className="muted small">{t("tr.seal.photoHelp")}</p>
          <PhotoInput value={photo} onChange={setPhoto} label={t("tr.seal.takePhoto")} />
          <div className="actions">
            <button className="btn secondary" onClick={() => setStep(1)}>← {t("common.back")}</button>
            <button className="btn" disabled={!photo} onClick={() => setStep(3)}>{t("tr.seal.continue")}</button>
          </div>
        </>
      )}
      {step === 3 && photo && (
        <>
          <div className="seal-confirm"><strong>{number}</strong><img src={URL.createObjectURL(photo)} alt="" className="thumb" /></div>
          <p className="muted small">{t("tr.seal.serverTime")}</p>
          <Alert kind="error">{error}</Alert>
          <div className="actions">
            <button className="btn secondary" onClick={() => setStep(2)}>← {t("common.back")}</button>
            <button className="btn" disabled={busy} onClick={async () => {
              setBusy(true);
              setError("");
              try {
                const r = await queueSubmit({ kind: "seal", label: `${x.code} · ${t("tr.seal.title")} ${number}`, transportId: x.id, sealNumber: number, file: photo, filename: photo.name, capturedAt: new Date().toISOString() });
                onDone(r);
              } catch (e) {
                setError(errText(e));
              } finally {
                setBusy(false);
              }
            }}>{t("tr.seal.send")}</button>
          </div>
        </>
      )}
    </Panel>
  );
}

function VerifyOrigin({ x, busy, run }: { x: TransportDetail; busy: boolean; run: Run }) {
  const { t } = useTranslation();
  const seal = x.seals.find((s) => s.status === "installed");
  const [observed, setObserved] = useState("");
  const [integrity, setIntegrity] = useState<"intact" | "damaged">("intact");
  const [photo, setPhoto] = useState<File | null>(null);
  if (!seal) return null;
  return (
    <Panel title={t("tr.verify.originTitle")} tone="warn">
      <p className="muted small">{t("tr.verify.originHelp", { name: seal.installed_by.name })}</p>
      <label htmlFor="ob">{t("tr.verify.readNumber")}</label>
      <input id="ob" autoCapitalize="characters" value={observed} onChange={(e) => setObserved(e.target.value.toUpperCase())} />
      <Integrity value={integrity} onChange={setIntegrity} />
      <PhotoInput value={photo} onChange={setPhoto} label={t("tr.verify.photoOptional")} />
      <button className="btn block" style={{ marginTop: ".6rem" }} disabled={busy || observed.trim().length < 1}
        onClick={() => run(async () => {
          const ph = photo ? await uploadNow(x.id, "seal_origin", photo) : null;
          return post(`/seals/${seal.id}/verify-origin`, { observed_number: observed, integrity, photo_attachment_id: ph?.id ?? null });
        })}>{t("tr.verify.confirm")}</button>
    </Panel>
  );
}

function Integrity({ value, onChange }: { value: string; onChange: (v: "intact" | "damaged") => void }) {
  const { t } = useTranslation();
  return (
    <div className="radio-row" role="radiogroup">
      {(["intact", "damaged"] as const).map((v) => (
        <label key={v} className={`radio ${value === v ? "on" : ""}`}>
          <input type="radio" name="integrity" checked={value === v} onChange={() => onChange(v)} /> {t(`tr.verify.${v}`)}
        </label>
      ))}
    </div>
  );
}

function GateExit({ x, busy, online, run }: { x: TransportDetail; busy: boolean; online: boolean; run: Run }) {
  const { t } = useTranslation();
  const [reg, setReg] = useState("");
  return (
    <Panel title={`🚚 ${t("tr.gate.title")}`} tone="warn">
      <p className="muted small">{t("tr.gate.help", { driver: x.driver?.name ?? "—" })}</p>
      {!online && <div className="alert error">{t("tr.onlineOnly")}</div>}
      <label htmlFor="rg">{t("tr.gate.registration")}</label>
      <input id="rg" autoCapitalize="characters" value={reg} onChange={(e) => setReg(e.target.value.toUpperCase())} placeholder="B-01-TST" />
      <button className="btn block" disabled={busy || !online || reg.length < 4} onClick={() => run(() => post(`/transports/${x.id}/gate-exit`, { registration: reg }))}>{t("tr.gate.confirm")}</button>
    </Panel>
  );
}

/** W7: the representative types the seal number they read; the original is not shown. */
function VerifyDestination({ x, online, onResult }: { x: TransportDetail; online: boolean; onResult: (t: TransportDetail) => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [observed, setObserved] = useState("");
  const [integrity, setIntegrity] = useState<"intact" | "damaged">("intact");
  const [photo, setPhoto] = useState<File | null>(null);
  const [qty, setQty] = useState<boolean | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<TransportDetail | null>(null);
  if (result && result.status === "incident_reported") {
    return (
      <div className="card alarm">
        <h2>⚠ {t("tr.dest.incidentTitle")}</h2>
        {result.incidents.map((i) => <div key={i.id}><Link to={`/incidente/${i.id}`}><strong>{i.code}</strong></Link> · {t(`inc.cat.${i.category}`)}</div>)}
        <p>{t("tr.dest.managementNotified")}</p>
        <button className="btn secondary" onClick={() => onResult(result)}>{t("common.close")}</button>
      </div>
    );
  }
  return (
    <Panel title={t("tr.dest.title")} tone="warn">
      {!online && <div className="alert error">{t("tr.onlineOnly")}</div>}
      <label htmlFor="ds">1. {t("tr.dest.readNumber")}</label>
      <input id="ds" autoCapitalize="characters" value={observed} onChange={(e) => setObserved(e.target.value.toUpperCase())} />
      <div className="muted small">{t("tr.dest.notShown")}</div>
      <label>2. {t("tr.dest.integrity")}</label>
      <Integrity value={integrity} onChange={setIntegrity} />
      <label>3. {t("tr.dest.photo")}</label>
      <PhotoInput value={photo} onChange={setPhoto} label={t("tr.seal.takePhoto")} />
      <label>4. {t("tr.dest.quantities")}</label>
      <div className="radio-row">
        <label className={`radio ${qty === true ? "on" : ""}`}><input type="radio" name="q" checked={qty === true} onChange={() => setQty(true)} /> {t("tr.dest.qtyOk")}</label>
        <label className={`radio ${qty === false ? "on" : ""}`}><input type="radio" name="q" checked={qty === false} onChange={() => setQty(false)} /> {t("tr.dest.qtyBad")}</label>
      </div>
      <div className="muted small">{t("tr.dest.qtyPhase3")}</div>
      <label htmlFor="dn">{t("tr.dest.notes")}</label>
      <textarea id="dn" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      <Alert kind="error">{error}</Alert>
      <button className="btn block" disabled={busy || !online || !observed || !photo || qty === null} onClick={async () => {
        setBusy(true);
        setError("");
        try {
          const ph = await uploadNow(x.id, "seal_destination", photo as File);
          const r = await post<TransportDetail>(`/transports/${x.id}/destination-verification`, {
            observed_seal_number: observed, integrity, photo_attachment_id: ph.id, quantities_ok: qty, notes: notes || null,
          });
          if (r.status === "incident_reported") setResult(r);
          else onResult(r);
        } catch (e) {
          setError(errText(e));
        } finally {
          setBusy(false);
        }
      }}>{t("tr.dest.confirm")}</button>
    </Panel>
  );
}

function CancelButton({ x, busy, run }: { x: TransportDetail; busy: boolean; run: Run }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!open) return <button className="btn danger small" onClick={() => setOpen(true)}>{t("tr.cancel")}</button>;
  return (
    <div className="card" style={{ width: "100%" }}>
      <label htmlFor="cr">{t("tr.cancelReason")}</label>
      <textarea id="cr" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="actions">
        <button className="btn danger" disabled={busy || reason.trim().length < 3} onClick={() => run(() => post(`/transports/${x.id}/cancel`, { reason }))}>{t("tr.cancelConfirm")}</button>
        <button className="btn secondary" onClick={() => setOpen(false)}>{t("common.back")}</button>
      </div>
    </div>
  );
}
