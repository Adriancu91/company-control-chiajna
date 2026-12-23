import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import type { CoverageOut, ShiftOptions, ShiftOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, formatDateTime, useErrorText } from "../components/ui";
import { submit as queueSubmit } from "../offline/queue";

export const shiftClass = (s: string) =>
  s === "active" || s === "completed" ? "ok" : s === "missed" ? "bad" : s === "cancelled" ? "" : "warn";

const hhmm = (iso: string, lang: string) =>
  new Date(iso).toLocaleTimeString(lang === "en" ? "en-GB" : "ro-RO", { hour: "2-digit", minute: "2-digit" });
const dayKey = (iso: string) => new Date(iso).toLocaleDateString("sv-SE");
const dayLabel = (key: string, lang: string) =>
  new Date(`${key}T12:00:00`).toLocaleDateString(lang === "en" ? "en-GB" : "ro-RO", { weekday: "long", day: "numeric", month: "short" });

export default function ShiftsPage() {
  const { t } = useTranslation();
  const { can } = useAuth();
  return (
    <>
      <Link to="/paza" className="muted small">← {t("sec.title")}</Link>
      <h1>{t("shift.title")}</h1>
      {can("shift.start_end") && <MyShift />}
      {can("shift.read") && <Planning />}
    </>
  );
}

function MyShift() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [x, setX] = useState<ShiftOut | null | undefined>(undefined);
  const [ack, setAck] = useState(false);
  const [log, setLog] = useState({ kind: "round", text: "" });
  const [handover, setHandover] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    get<ShiftOut | null>("/shifts/current").then(setX).catch((e) => { setError(errText(e)); setX(null); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  if (x === undefined) return <Loading />;
  const fmt = (s: string | null) => formatDateTime(s, i18n.language);
  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setBusy(true); setError(""); setNotice("");
    try { const r = await fn(); setNotice(typeof r === "string" ? r : msg); load(); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  };
  return (
    <div className="card my-shift">
      <h2>🕒 {t("sec.myShift")}</h2>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      {!x ? <p className="muted">{t("shift.noneSoon")}</p> : (
        <>
          <div className="row"><strong>{x.post.name}</strong><span className={`badge ${shiftClass(x.status)}`}>{t(`shift.status.${x.status}`)}</span></div>
          <div className="small">{t("shift.planned")}: {fmt(x.planned_start)} → {hhmm(x.planned_end, i18n.language)}</div>
          {x.actual_start && <div className="small">{t("shift.startedAt", { time: fmt(x.actual_start) })}</div>}
          {x.incidents.length > 0 && <div className="small">⚠ {x.incidents.map((i) => <Link key={i.id} to={`/incidente/${i.id}`}>{i.code} </Link>)}</div>}

          {x.can_start && (
            <>
              {x.previous_handover && (
                <div className="alert info handover">
                  <strong>{t("shift.handoverFrom", { name: x.previous_guard?.name ?? "—" })}</strong>
                  <div>{x.previous_handover}</div>
                  <label className="check"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> {t("shift.ack")}</label>
                </div>
              )}
              <button className="btn block" disabled={busy || (!!x.previous_handover && !ack)}
                onClick={() => run(() => post(`/shifts/${x.id}/start`, { handover_ack: ack }), t("shift.started"))}>{t("shift.start")}</button>
            </>
          )}
          {!x.can_start && x.status !== "active" && <p className="muted small">{t("shift.notYet", { time: hhmm(x.planned_start, i18n.language) })}</p>}

          {x.can_log && (
            <div className="log-form">
              <h3>{t("shift.journal")}</h3>
              <div className="chips">
                {["round", "observation", "gate_event", "other"].map((k) => (
                  <button key={k} type="button" className={`chip ${log.kind === k ? "on" : ""}`} onClick={() => setLog({ ...log, kind: k })}>{t(`shift.kind.${k}`)}</button>
                ))}
              </div>
              <label htmlFor="lt">{t("shift.entry")}</label>
              <textarea id="lt" rows={2} value={log.text} onChange={(e) => setLog({ ...log, text: e.target.value })} />
              <button className="btn secondary" disabled={busy || log.text.trim().length < 2} onClick={() => run(async () => {
                const r = await queueSubmit({ kind: "request", label: t("shift.journal"), path: `/shifts/${x.id}/logs`, body: log });
                setLog({ ...log, text: "" });
                return r === "queued" ? t("gate.queued") : undefined;
              }, t("shift.logged"))}>{t("shift.addEntry")}</button>
            </div>
          )}
          {x.logs.length > 0 && (
            <div className="logs">
              {x.logs.map((l) => (
                <div key={l.id} className="small hist"><strong>{t(`shift.kind.${l.kind}`)}</strong> · {hhmm(l.client_logged_at ?? l.logged_at, i18n.language)}<div>{l.text}</div></div>
              ))}
            </div>
          )}
          {x.can_end && (
            <div className="handover-form">
              <h3>{t("shift.end")}</h3>
              <label htmlFor="ho">{t("shift.handoverNotes")}</label>
              <textarea id="ho" rows={3} value={handover} onChange={(e) => setHandover(e.target.value)} placeholder={t("shift.handoverHint")} />
              <button className="btn block" disabled={busy || handover.trim().length < 3}
                onClick={() => run(() => post(`/shifts/${x.id}/end`, { handover_notes: handover, version: x.version }), t("shift.ended"))}>{t("shift.end")}</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Planning() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const { can } = useAuth();
  const [shifts, setShifts] = useState<ShiftOut[] | null>(null);
  const [cov, setCov] = useState<CoverageOut | null>(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const start = (() => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - 3); return d.toISOString(); })();
  const load = useCallback(() => {
    get<ShiftOut[]>(`/shifts?start=${encodeURIComponent(start)}&days=10`).then(setShifts).catch((e) => setError(errText(e)));
    get<CoverageOut>(`/shifts/coverage?start=${encodeURIComponent(start)}&days=10`).then(setCov).catch(() => undefined);
  }, [start]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  if (!shifts) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const days = new Map<string, ShiftOut[]>();
  shifts.forEach((s) => days.set(dayKey(s.planned_start), [...(days.get(dayKey(s.planned_start)) ?? []), s]));
  const now = Date.now();
  const futureGaps = (cov?.gaps ?? []).filter((g) => new Date(g.end).getTime() > now);
  return (
    <>
      <h2>📅 {t("shift.planning")}</h2>
      {cov && (
        <div className="card coverage">
          <strong>{t("shift.coverage")}</strong>
          <div className="small">{t("shift.coverageLine", { planned: cov.planned_pct, actual: cov.actual_pct, hours: cov.actual_hours, total: cov.total_hours })}</div>
          <div className="bars">
            {cov.days.map((d) => (
              <div key={d.day} className="bar" title={`${d.day}: ${d.actual_hours}h / ${d.planned_hours}h`}>
                <span style={{ height: `${Math.min(100, (d.planned_hours / 24) * 100)}%` }} className="planned" />
                <span style={{ height: `${Math.min(100, (d.actual_hours / 24) * 100)}%` }} className="actual" />
                <small>{new Date(`${d.day}T12:00:00`).getDate()}</small>
              </div>
            ))}
          </div>
          <div className="muted small">▮ {t("shift.legendPlanned")} ▮ {t("shift.legendActual")} · {t("shift.threeGuards")}</div>
        </div>
      )}
      {futureGaps.length > 0 && (
        <div className="card alarm gaps">
          <strong>⚠ {t("shift.gaps", { n: futureGaps.length })}</strong>
          {futureGaps.map((g, i) => <div key={i} className="small">{g.post.name}: {formatDateTime(g.start, i18n.language)} → {formatDateTime(g.end, i18n.language)} ({g.hours} h)</div>)}
        </div>
      )}
      {can("shift.manage") && (adding ? <AddShift onDone={() => { setAdding(false); load(); }} onCancel={() => setAdding(false)} />
        : <button className="btn block" onClick={() => setAdding(true)}>＋ {t("shift.add")}</button>)}
      {[...days.entries()].map(([d, list]) => (
        <div key={d} className="card">
          <strong>{dayLabel(d, i18n.language)}</strong>
          {list.map((s) => (
            <div key={s.id} className="row shift-row">
              <span className="small">{hhmm(s.planned_start, i18n.language)}–{hhmm(s.planned_end, i18n.language)} · {s.planned_user.name}
                {s.actual_start && <span className="muted"> ({t("shift.real")} {hhmm(s.actual_start, i18n.language)}{s.actual_end ? `–${hhmm(s.actual_end, i18n.language)}` : ""})</span>}</span>
              <span>
                <span className={`badge ${shiftClass(s.status)}`}>{t(`shift.status.${s.status}`)}</span>
                {s.can_cancel && <button className="btn small secondary" onClick={async () => {
                  try { await post(`/shifts/${s.id}/cancel`); load(); } catch (e) { setError(errText(e)); }
                }}>✕</button>}
              </span>
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

function AddShift({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [opts, setOpts] = useState<ShiftOptions | null>(null);
  const [f, setF] = useState({ post_id: "", planned_user_id: "", day: new Date().toLocaleDateString("sv-SE"), preset: "day" });
  const [error, setError] = useState("");
  useEffect(() => {
    get<ShiftOptions>("/shift-options").then((o) => { setOpts(o); setF((x) => ({ ...x, post_id: o.posts[0]?.id ?? "" })); }).catch((e) => setError(errText(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!opts) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <form className="card action-panel" onSubmit={async (e) => {
      e.preventDefault();
      setError("");
      const [h, len] = f.preset === "day" ? [7, 12] : f.preset === "night" ? [19, 12] : [7, 8];
      const s = new Date(`${f.day}T00:00:00`);
      s.setHours(h);
      const end = new Date(s.getTime() + len * 3600_000);
      try {
        await post("/shifts", { post_id: f.post_id, planned_user_id: f.planned_user_id, planned_start: s.toISOString(), planned_end: end.toISOString() });
        onDone();
      } catch (err) { setError(errText(err)); }
    }}>
      <h2>{t("shift.add")}</h2>
      <label htmlFor="sp">{t("shift.post")}</label>
      <select id="sp" value={f.post_id} onChange={set("post_id")}>{opts.posts.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <label htmlFor="sg">{t("shift.guard")}</label>
      <select id="sg" value={f.planned_user_id} onChange={set("planned_user_id")}>
        <option value="">—</option>{opts.guards.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
      </select>
      <div className="grid2">
        <div><label htmlFor="sd">{t("shift.day")}</label><input id="sd" type="date" value={f.day} onChange={set("day")} /></div>
        <div><label htmlFor="sk">{t("shift.preset")}</label>
          <select id="sk" value={f.preset} onChange={set("preset")}>
            {["day", "night", "eight"].map((k) => <option key={k} value={k}>{t(`shift.presets.${k}`)}</option>)}
          </select></div>
      </div>
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={!f.post_id || !f.planned_user_id}>{t("shift.save")}</button>
        <button type="button" className="btn secondary" onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
