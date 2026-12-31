import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { DEMO, api, del, get, patch, post } from "../api/client";
import type { AttachmentOut, CargoItemOut, CategoryOut, DocKind, TransportDetail, TransportDocs } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { PdfButton } from "../components/Pdf";
import { AuthImage, PhotoInput, openAttachment } from "../components/Photo";
import { Alert, Loading, formatDateTime, useErrorText, useOnline } from "../components/ui";
import { submit as queueSubmit } from "../offline/queue";
import { statusClass, steps, type StepState } from "./transportUtil";
import { useHead } from "../components/Head";
import { Icon, type IconName } from "../components/Icon";

const STEP_ICON: Partial<Record<StepState, IconName>> = { done: "check", bad: "alert", off: "close" };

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

  useHead(x?.code, x ? [x.partner, x.destination].filter(Boolean).join(" · ") || undefined : undefined);
  if (!x) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const can = (a: string) => x.actions.includes(a as never);
  const docs = x.attachments.filter((a) => a.purpose === "document");
  const all = steps(x);
  const doneN = all.filter((s) => s.state === "done").length;
  const pct = Math.round((doneN / all.length) * 100);
  const fmt = (iso: string | null) => formatDateTime(iso, i18n.language);

  return (
    <>
      <Link to="/transporturi" className="muted small">← {t("tr.title")}</Link>
      <h1 className="sr-only">{x.code}</h1>
      <div className="card trip">
        <div className="trip-top">
          <span className="trip-ic"><Icon n="truck" /></span>
          <div><strong>{x.truck ?? "—"}{x.trailer ? ` / ${x.trailer}` : ""}</strong>
            <div className="muted small">{[t("tr.driverIs", { name: x.driver?.name ?? "—" }), x.cargo.length > 0 && t("tr.linesN", { count: x.cargo.length })].filter(Boolean).join(" · ")}</div></div>
        </div>
        <span className={`badge ${statusClass(x.status)}`}>{t(`tr.status.${x.status}`)}</span>
        <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct}%` }} /></div>
        <div className="row small"><span className="muted">{t("tr.stepsOf", { n: doneN, of: all.length })}</span><b className="pct">{pct}%</b></div>
        <div className="muted small">{fmt(x.scheduled_at)}</div>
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
          <Icon n="alert" /> {t("tr.incidentBanner")}{" "}
          {x.incidents.filter((i) => i.status !== "closed").map((i) => (
            <Link key={i.id} to={`/incidente/${i.id}`}><strong>{i.code}</strong> ({t(`inc.cat.${i.category}`)}) </Link>
          ))}
        </div>
      )}

      <h2>{t("tr.stepsTitle")}</h2>
      <ol className="steps">
        {all.map((s) => (
          <li key={s.key} className={s.state}>
            <span className="ic">{STEP_ICON[s.state] && <Icon n={STEP_ICON[s.state]!} />}</span>
            <span>{t(`tr.step.${s.key}`)}
            {s.key === "documents" && x.cargo.length > 0 && <span className="muted small"> · {t("tr.netOf", { kg: kg(x.net_weight_total, i18n.language) })}</span>}
            {s.key === "prices" && x.price_status === "blocked" && <span className="small bad-text"> · {t("tr.price.blockedShort")}</span>}
            {s.extra && <span className="muted small"> · {s.extra}</span>}</span>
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
      {can("edit_cargo") && <CargoPanel x={x} busy={busy} run={run} />}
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

      {!DEMO && x.direction === "outgoing" && x.status !== "cancelled" && <DeliveryDocsCard x={x} />}

      {/* ---------------- record ---------------- */}
      {x.prices.length > 0 && <PricesCard x={x} busy={busy} run={run} />}
      {x.cargo.length > 0 && !can("edit_cargo") && <CargoCard x={x} onError={(e) => setError(errText(e))} />}
      {x.delivery?.verification && <DestinationCard x={x} />}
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
                  <Icon n={v.number_matches && v.integrity === "intact" ? "check" : "alert"} /> {t(`tr.seal.stage.${v.stage}`)}: {v.verified_by.name} · {fmt(v.verified_at)}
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
                <span><Icon n={a.mime_type.startsWith("image/") ? "image" : "file"} /> {t(`tr.purpose.${a.purpose}`)}</span>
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
              {t(`tr.approvalType.${a.approval_type}`)} · {a.decided_by?.name ?? (a.decided_at ? t("common.auto") : a.requested_by?.name ?? "")} · {fmt(a.decided_at ?? a.requested_at)}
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
        {can("report_incident") && <Link className="btn secondary small" to={`/incidente/nou?transport=${x.id}`}><Icon n="alert" /> {t("inc.report")}</Link>}
        {can("cancel") && <CancelButton x={x} busy={busy} run={run} />}
      </div>
    </>
  );
}

// ---------------------------------------------------------------- panels

type Run = (fn: () => Promise<unknown>, ok?: string) => Promise<void>;

const missKey = (m: string) => `docs.miss.${m.replace(/\./g, "_")}`;

/** Papers that leave with the truck: which ones depends on the destination country. */
function DeliveryDocsCard({ x }: { x: TransportDetail }) {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [docs, setDocs] = useState<TransportDocs | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<DocKind | "">("");
  const load = useCallback(() => {
    get<TransportDocs>(`/transports/${x.id}/documents`).then(setDocs).catch((e) => setError(errText(e)));
  }, [x.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load, x.version]);
  if (!docs) return error ? <Alert kind="error">{error}</Alert> : null;
  const issued = docs.documents.filter((d) => d.number);
  const issue = async (kind: DocKind) => {
    setBusy(kind); setError("");
    try { await post(`/transports/${x.id}/documents/${kind}`); load(); } catch (e) { setError(errText(e)); } finally { setBusy(""); }
  };
  return (
    <div className="card" id="documente-livrare">
      <h2><Icon n="file" /> {t("docs.title")}</h2>
      <p className="muted small">{docs.abroad ? t("docs.abroad", { country: docs.destination_country }) : t("docs.domestic")}</p>
      {docs.missing_company.length > 0 && (
        <Alert kind="info">
          {t("docs.companyMissing", { list: docs.missing_company.map((k) => t(`co.f.${k}`)).join(", ") })}
          {can("settings.manage") && <> <Link to="/admin/firma">{t("docs.fillCompany")}</Link></>}
        </Alert>
      )}
      <div className="doclist">
        {docs.documents.map((d) => (
          <div key={d.kind} className="doc">
            <div>
              <strong>{t(`docs.kind.${d.kind}`)}</strong>
              <div className="muted small">
                {d.number ? <>Nr. {d.number}{d.version && d.version > 1 ? ` · v${d.version}` : ""} · {formatDateTime(d.issued_at, i18n.language)}{d.issued_by ? ` · ${d.issued_by}` : ""}</> : t("docs.notIssued")}
              </div>
              {d.missing.filter((m) => !m.startsWith("company.")).length > 0 && (
                <div className="small warn-text"><Icon n="alert" /> {d.missing.filter((m) => !m.startsWith("company.")).map((m) => t(missKey(m))).join(" · ")}</div>
              )}
            </div>
            <div className="acts">
              {docs.can_issue && (
                <button type="button" className={`btn small ${d.number ? "secondary" : ""}`} disabled={busy !== ""} onClick={() => issue(d.kind)}>
                  {busy === d.kind ? "…" : d.number ? t("docs.reissue") : t("docs.issue")}
                </button>
              )}
              {d.number && <PdfButton className="btn small secondary" path={`/transports/${x.id}/documents/${d.kind}/pdf`} filename={`${d.number.replace(/\s+/g, "-")}.pdf`} label="PDF" />}
            </div>
          </div>
        ))}
      </div>
      {docs.can_issue && issued.length < docs.documents.length && (
        <button type="button" className="btn block" disabled={busy !== ""} onClick={async () => {
          for (const d of docs.documents.filter((y) => !y.number)) { await issue(d.kind); }
        }}>{t("docs.issueAll")}</button>
      )}
      {issued.length > 0 && <PdfButton path={`/transports/${x.id}/documents-pack.pdf`} filename={`documente-${x.code}.pdf`} label={t("docs.downloadAll")} />}
      <p className="muted small">{t("docs.versionHelp")}</p>
      <Alert kind="error">{error}</Alert>
    </div>
  );
}

function DocumentsPanel({ x, busy, run }: { x: TransportDetail; busy: boolean; run: Run }) {
  const { t } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const docs = x.attachments.filter((a) => a.purpose === "document");
  const can = (a: string) => x.actions.includes(a as never);
  return (
    <Panel title={t("tr.a.documents")}>
      <p className="muted small">{t("tr.a.documentsHelp")}</p>
      {docs.length > 0 && <div className="small"><Icon n="file" /> {t("tr.a.docsAttached", { n: docs.length })}</div>}
      {can("upload_document") && (
        <>
          <PhotoInput value={file} onChange={setFile} label={t("tr.a.addDocument")} accept="image/*,application/pdf" />
          {file && (
            <button className="btn secondary block" disabled={busy} onClick={() => run(async () => {
              const r = await queueSubmit({ kind: "upload", label: `${x.code} · ${t("tr.purpose.document")}`, transportId: x.id, purpose: "document", file, filename: file.name, capturedAt: new Date().toISOString() });
              setFile(null);
              return r;
            }, t("tr.a.docUploaded"))}><Icon n="out" /> {t("tr.a.upload")}</button>
          )}
        </>
      )}
      {can("submit_documentation") && (
        <>
          {x.cargo.length === 0 && <div className="muted small">{t("tr.cargo.needLine")}</div>}
          <button className="btn block" style={{ marginTop: ".6rem" }} disabled={busy || docs.length === 0 || x.cargo.length === 0}
            onClick={() => run(() => post(`/transports/${x.id}/submit-documentation`))}>{t("tr.a.submitDocs")} ▸</button>
        </>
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
        {!rejecting && <button className="btn" disabled={busy || !online} onClick={() => onDecide("approved", comment || null)}><Icon n="check" /> {t("tr.a.approve")}</button>}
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
    <Panel title={t("tr.gate.title")} tone="warn">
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
  const [received, setReceived] = useState("");
  const [ticket, setTicket] = useState<File | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<TransportDetail | null>(null);
  if (result && result.status === "incident_reported") {
    return (
      <div className="card alarm">
        <h2><Icon n="alert" /> {t("tr.dest.incidentTitle")}</h2>
        {result.incidents.map((i) => <div key={i.id}><Link to={`/incidente/${i.id}`}><strong>{i.code}</strong></Link> · {t(`inc.cat.${i.category}`)}</div>)}
        {result.delivery?.verification && !result.delivery.verification.quantities_ok && <WeightLine x={result} />}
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
      <label htmlFor="rw">4. {t("tr.dest.receivedWeight")}</label>
      <input id="rw" inputMode="decimal" value={received} onChange={(e) => setReceived(e.target.value.replace(",", "."))} placeholder="0" />
      <div className="muted small">{t("tr.dest.weightHelp")}</div>
      <label>5. {t("tr.dest.ticket")}</label>
      <PhotoInput value={ticket} onChange={setTicket} label={t("tr.cargo.addTicket")} accept="image/*,application/pdf,.xlsx" />
      <label htmlFor="dn">{t("tr.dest.notes")}</label>
      <textarea id="dn" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      <Alert kind="error">{error}</Alert>
      <button className="btn block" disabled={busy || !online || !observed || !isKg(received)} onClick={async () => {
        setBusy(true);
        setError("");
        try {
          const ph = photo ? await uploadNow(x.id, "seal_destination", photo) : null;
          const tk = ticket ? await uploadNow(x.id, "ticket_destination", ticket) : null;
          const r = await post<TransportDetail>(`/transports/${x.id}/destination-verification`, {
            observed_seal_number: observed, integrity, photo_attachment_id: ph?.id ?? null, received_net_weight: received,
            ticket_attachment_id: tk?.id ?? null, notes: notes || null,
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

// ---------------------------------------------------------------- Phase 3: cargo and prices

const isKg = (v: string) => /^\d{1,7}(\.\d{1,2})?$/.test(v.trim());
const kg = (v: string | null | undefined, lang = "ro") =>
  v == null ? "—" : `${Number(v).toLocaleString(lang === "en" ? "en-GB" : "ro-RO", { maximumFractionDigits: 2 })} kg`;
const money = (v: string | null | undefined, cur: string | null | undefined, lang = "ro") =>
  v == null ? "—" : `${Number(v).toLocaleString(lang === "en" ? "en-GB" : "ro-RO", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${cur ?? ""}`;

function useCategories() {
  const [cats, setCats] = useState<CategoryOut[]>([]);
  useEffect(() => { get<CategoryOut[]>("/cargo-categories").then((c) => setCats(c.filter((x) => x.active))).catch(() => setCats([])); }, []);
  return cats;
}

/** W5: the receptionist enters cargo lines with gross / tare and the scale ticket. */
function CargoPanel({ x, busy, run }: { x: TransportDetail; busy: boolean; run: Run }) {
  const { t, i18n } = useTranslation();
  const [editing, setEditing] = useState<CargoItemOut | "new" | null>(x.cargo.length === 0 ? "new" : null);
  return (
    <Panel title={`${t("tr.cargo.title")}${x.cargo.length ? ` · ${kg(x.net_weight_total, i18n.language)}` : ""}`} tone="warn">
      <p className="muted small">{t("tr.cargo.help")}</p>
      <CargoLines x={x} onEdit={(c) => setEditing(c)} />
      {editing ? (
        <CargoForm key={editing === "new" ? "new" : editing.id} x={x} line={editing === "new" ? null : editing} busy={busy}
          onCancel={() => setEditing(null)}
          onSave={(fn) => run(async () => { const r = await fn(); setEditing(null); return r; }, t("tr.cargo.saved"))} />
      ) : (
        <button className="btn secondary block" onClick={() => setEditing("new")}>＋ {t("tr.cargo.add")}</button>
      )}
    </Panel>
  );
}

function CargoLines({ x, onEdit, onError }: { x: TransportDetail; onEdit?: (c: CargoItemOut) => void; onError?: (e: unknown) => void }) {
  const { t, i18n } = useTranslation();
  if (x.cargo.length === 0) return null;
  return (
    <div className="list cargo-lines">
      {x.cargo.map((c) => (
        <div key={c.id} className="listitem cargo-line">
          <div>
            <strong>{c.line_no}. {i18n.language === "en" ? c.category.name_en : c.category.name_ro}</strong>
            {c.description && <span className="muted small"> · {c.description}</span>}
            <div className="small">
              {t("tr.cargo.gross")} {kg(c.gross_weight, i18n.language)} − {t("tr.cargo.tare")} {kg(c.tare_weight, i18n.language)} = <strong>{kg(c.net_weight, i18n.language)}</strong>
            </div>
            <div className="muted small">
              {c.ticket_attachment_id
                ? <button className="linkish" onClick={() => void openAttachment(c.ticket_attachment_id as string).catch(onError)}><Icon n="file" /> {t("tr.cargo.ticket")} {c.ticket_number ?? ""}</button>
                : <span className="bad-text"><Icon n="alert" /> {t("tr.cargo.noTicket")}</span>}
              {" · "}{c.responsible.name}
            </div>
          </div>
          {onEdit && <button className="btn small secondary" onClick={() => onEdit(c)}>{t("common.edit")}</button>}
        </div>
      ))}
    </div>
  );
}

function CargoCard({ x, onError }: { x: TransportDetail; onError: (e: unknown) => void }) {
  const { t, i18n } = useTranslation();
  return (
    <div className="card">
      <h2>{t("tr.cargo.title")} · {kg(x.net_weight_total, i18n.language)}</h2>
      <CargoLines x={x} onError={onError} />
    </div>
  );
}

function CargoForm({ x, line, busy, onSave, onCancel }: {
  x: TransportDetail; line: CargoItemOut | null; busy: boolean;
  onSave: (fn: () => Promise<unknown>) => void; onCancel: () => void;
}) {
  const { t, i18n } = useTranslation();
  const cats = useCategories();
  const [category, setCategory] = useState(line?.category.id ?? "");
  const [description, setDescription] = useState(line?.description ?? "");
  const [gross, setGross] = useState(line?.gross_weight ? String(Number(line.gross_weight)) : "");
  const [tare, setTare] = useState(line?.tare_weight ? String(Number(line.tare_weight)) : "");
  const [ticketNo, setTicketNo] = useState(line?.ticket_number ?? "");
  const [ticket, setTicket] = useState<File | null>(null);
  const net = isKg(gross) && isKg(tare) ? Number(gross) - Number(tare) : null;
  const valid = category && isKg(gross) && isKg(tare) && net !== null && net > 0 && (ticket || line?.ticket_attachment_id);
  return (
    <div className="cargo-form">
      <h3>{line ? t("tr.cargo.editLine", { n: line.line_no }) : t("tr.cargo.newLine")}</h3>
      <label htmlFor="cat">{t("tr.cargo.category")}</label>
      <select id="cat" value={category} onChange={(e) => setCategory(e.target.value)}>
        <option value="">—</option>
        {cats.map((c) => <option key={c.id} value={c.id}>{i18n.language === "en" ? c.name_en : c.name_ro}</option>)}
      </select>
      <label htmlFor="desc">{t("tr.cargo.description")}</label>
      <input id="desc" value={description} onChange={(e) => setDescription(e.target.value)} />
      <div className="grid2">
        <div>
          <label htmlFor="gross">{t("tr.cargo.grossKg")}</label>
          <input id="gross" inputMode="decimal" value={gross} onChange={(e) => setGross(e.target.value.replace(",", "."))} />
        </div>
        <div>
          <label htmlFor="tare">{t("tr.cargo.tareKg")}</label>
          <input id="tare" inputMode="decimal" value={tare} onChange={(e) => setTare(e.target.value.replace(",", "."))} />
        </div>
      </div>
      <div className={`net ${net !== null && net <= 0 ? "bad-text" : ""}`}>
        {t("tr.cargo.net")}: <strong>{net === null ? "—" : kg(String(net), i18n.language)}</strong> <span className="muted small">({t("tr.cargo.computed")})</span>
      </div>
      <label htmlFor="tno">{t("tr.cargo.ticketNumber")}</label>
      <input id="tno" value={ticketNo} onChange={(e) => setTicketNo(e.target.value)} />
      {line?.ticket_attachment_id && !ticket && <div className="small"><Icon n="file" /> {t("tr.cargo.ticketAttached")}</div>}
      <PhotoInput value={ticket} onChange={setTicket} label={t("tr.cargo.addTicket")} accept="image/*,application/pdf,.xlsx" />
      <div className="muted small">{t("tr.cargo.scaleNote")}</div>
      <div className="actions">
        <button className="btn" disabled={busy || !valid} onClick={() => onSave(async () => {
          const att = ticket ? await uploadNow(x.id, "ticket_origin", ticket) : null;
          const body = {
            category_id: category, description: description || null, unit: "kg",
            gross_weight: gross, tare_weight: tare, ticket_number: ticketNo || null,
            ticket_attachment_id: att?.id ?? line?.ticket_attachment_id ?? null,
          };
          return line ? patch(`/cargo/${line.id}`, { ...body, version: line.version }) : post(`/transports/${x.id}/cargo`, body);
        })}>{t("common.save")}</button>
        <button className="btn secondary" onClick={onCancel}>{t("common.cancel")}</button>
        {line && line.weighings.length === 0 && (
          <button className="btn danger small" disabled={busy} onClick={() => onSave(() => del(`/cargo/${line.id}`))}>{t("tr.cargo.delete")}</button>
        )}
      </div>
    </div>
  );
}

function PricesCard({ x, busy, run }: { x: TransportDetail; busy: boolean; run: Run }) {
  const { t, i18n } = useTranslation();
  const can = (a: string) => x.actions.includes(a as never);
  const blocked = x.price_status === "blocked";
  const showPrice = x.prices.some((p) => p.price !== null);
  const showValue = x.prices.some((p) => p.estimated_value !== null);
  return (
    <div className={`card ${blocked ? "action-panel bad" : ""}`}>
      <h2>{t("tr.price.title")}</h2>
      {blocked && <div className="alert error"><Icon n="alert" /> {t("tr.price.blocked")}</div>}
      <table className="tbl">
        <thead>
          <tr><th>{t("tr.cargo.category")}</th><th>{t("tr.cargo.net")}</th>{showPrice && <th>{t("tr.price.price")}</th>}{showValue && <th>{t("tr.price.value")}</th>}<th></th></tr>
        </thead>
        <tbody>
          {x.prices.map((p) => (
            <tr key={p.cargo_item_id}>
              <td>{p.line_no}. {p.category}</td>
              <td>{kg(p.net_weight, i18n.language)}</td>
              {showPrice && <td>{p.price ? `${Number(p.price)} ${p.currency}/${p.unit}` : "—"}{p.price_version_no ? <span className="muted small"> v{p.price_version_no}</span> : null}</td>}
              {showValue && <td>{money(p.estimated_value, p.currency, i18n.language)}</td>}
              <td><span className={`badge ${p.flag === "ok" ? "ok" : "bad"}`}>{t(`tr.price.flag.${p.flag}`)}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
      {x.estimated_value && (
        <div className="total">{t("tr.price.total")}: <strong>{money(x.estimated_value, x.currency, i18n.language)}</strong></div>
      )}
      <div className="actions">
        {can("fix_prices") && <Link className="btn small" to="/preturi">{t("tr.price.goFix")}</Link>}
        {can("recompute_prices") && <button className="btn small secondary" disabled={busy} onClick={() => run(() => post(`/transports/${x.id}/recompute-prices`))}>↻ {t("tr.price.recompute")}</button>}
      </div>
    </div>
  );
}

function WeightLine({ x }: { x: TransportDetail }) {
  const { t, i18n } = useTranslation();
  const v = x.delivery?.verification;
  if (!v || v.received_net_weight == null) return null;
  return (
    <div className={`small weight-line ${v.quantities_ok ? "" : "bad-text"}`}>
      {t("tr.dest.loaded")}: <strong>{kg(v.expected_net_weight, i18n.language)}</strong> · {t("tr.dest.received")}: <strong>{kg(v.received_net_weight, i18n.language)}</strong>
      {v.difference_kg != null && <> · {t("tr.dest.difference")}: <strong>{kg(v.difference_kg, i18n.language)}{v.difference_pct != null ? ` (${Number(v.difference_pct).toLocaleString(i18n.language === "en" ? "en-GB" : "ro-RO")}%)` : ""}</strong></>}
    </div>
  );
}

function DestinationCard({ x }: { x: TransportDetail }) {
  const { t } = useTranslation();
  const v = x.delivery?.verification;
  if (!v) return null;
  return (
    <div className={`card ${v.quantities_ok ? "" : "action-panel bad"}`}>
      <h2>{t("tr.dest.resultTitle")}</h2>
      <div className="small"><Icon n={v.seal_ok ? "check" : "alert"} /> {t(v.seal_ok ? "tr.dest.sealOk" : "tr.dest.sealBad")}</div>
      <div className="small"><Icon n={v.quantities_ok ? "check" : "alert"} /> {t(v.quantities_ok ? "tr.dest.weightOk" : "tr.dest.weightBad")}</div>
      <WeightLine x={x} />
      <div className="muted small">{v.verified_by.name}</div>
      {v.notes && <div className="muted small">„{v.notes}”</div>}
    </div>
  );
}
