import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import type { ShiftOut, TransportSummary, VisitOptions, VisitOut, VisitorOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { PhotoInput } from "../components/Photo";
import { Alert, Loading, useErrorText } from "../components/ui";
import { submit as queueSubmit, type QueuedFile } from "../offline/queue";
import { useHead } from "../components/Head";
import { initials } from "../components/Layout";
import { FindFlow, type EntryStart } from "./GateFind";
import { shiftHours } from "./HomePage";
import { timeOf } from "./SitePage";
import { VehicleCheckCard, authClass } from "./GatePage";
import { Icon, type IconName } from "../components/Icon";

/**
 * The guard's gate screen (Phase 5B): one big button per case, one step per screen.
 * - visitor: ID card photo, name, on foot or by car (plate + cargo space photos), purpose;
 * - employee: only when by car (who, plate, photos);
 * - goods truck: plate and seal only (the receptionist does the rest);
 * - exit: plate and cargo space photos again for vehicles, the seal for trucks.
 */
type Mode = "home" | "find" | "visitor" | "employee" | "truck";
const KIND_ICON: Record<string, IconName> = { visitor: "user", employee: "worker", truck: "truck" };

const file = (purpose: string, f: File | null): QueuedFile[] => (f ? [{ purpose, file: f, filename: f.name || "foto.jpg" }] : []);

export default function GatePage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const { can } = useAuth();
  const [inside, setInside] = useState<VisitOut[] | null>(null);
  const [trucksOut, setTrucksOut] = useState<TransportSummary[]>([]);
  const [mode, setMode] = useState<Mode>("home");
  const [first, setFirst] = useState<EntryStart>({});
  const [shift, setShift] = useState<ShiftOut | null>(null);
  const [leaving, setLeaving] = useState<VisitOut | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => {
    get<VisitOut[]>("/visits?scope=inside").then(setInside).catch((e) => setError(errText(e)));
    if (can("transport.gate_exit") || can("seal.verify_origin")) get<TransportSummary[]>("/transports?todo=true").then(setTrucksOut).catch(() => undefined);
  }, [can]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  useEffect(() => { if (can("shift.start_end")) get<ShiftOut | null>("/shifts/current").then(setShift).catch(() => undefined); }, [can]);
  useHead(t("sec.gate"), shift ? t("g2.shiftOf", { hours: shiftHours(shift), name: (shift.actual_user ?? shift.planned_user).name }) : undefined);
  const done = (msg: string) => { setMode("home"); setLeaving(null); setNotice(msg); load(); window.scrollTo(0, 0); };
  const cancel = () => { setMode("home"); setLeaving(null); };
  const register = can("visitor.register");

  if (mode === "find") return <FindFlow inside={inside ?? []} trucksOut={trucksOut} onCancel={cancel}
    onExit={(v) => { setMode("home"); setLeaving(v); }} onEntry={(m, s) => { setFirst(s); setMode(m); }} />;
  if (mode === "visitor") return <VisitorFlow start={first} onDone={done} onCancel={cancel} />;
  if (mode === "employee") return <EmployeeFlow start={first} onDone={done} onCancel={cancel} />;
  if (mode === "truck") return <TruckFlow start={first} onDone={done} onCancel={cancel} />;
  if (leaving) return <ExitFlow v={leaving} onDone={done} onCancel={cancel} />;

  async function authorize(v: VisitOut, decision: "authorized" | "refused") {
    setError(""); setNotice("");
    try { await post(`/visits/${v.id}/authorization`, { decision }); setNotice(t(`gate.auth.${decision}`)); load(); }
    catch (e) { setError(errText(e)); }
  }

  const row = (icon: IconName, mod: string, title: string, sub: string, go: { to: string } | { on: () => void }, n = 0) => {
    const body = <><span className="gate-ic"><Icon n={icon} /></span><span className="gate-text"><strong>{title}</strong><small>{sub}</small></span>
      {n > 0 && <span className="badge">{n}</span>}<Icon n="next" className="go" /></>;
    return "to" in go ? <Link key={title} to={go.to} data-mod={mod} className="gate-row">{body}</Link>
      : <button key={title} type="button" data-mod={mod} className="gate-row" onClick={() => { setNotice(""); go.on(); }}>{body}</button>;
  };
  const start = (m: Mode) => ({ on: () => { setFirst({}); setMode(m); } });
  const leavingTruck = trucksOut.length === 1 ? { to: `/transporturi/${trucksOut[0].id}` }
    : trucksOut.length > 1 ? { on: () => document.getElementById("plecare")?.scrollIntoView({ behavior: "smooth" }) } : { to: "/transporturi" };

  return (
    <>
      <h1 className="hello">{t(register ? "g2.now" : "sec.gate")}</h1>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{error}</Alert>
      {register && (
        <button type="button" className="scan-hero" onClick={() => { setNotice(""); setMode("find"); }}>
          <span className="scan-ic"><Icon n="scan" /></span>
          <strong>{t("g2.scan")}</strong><small>{t("g2.scanSub")}</small>
        </button>
      )}
      <div className="gate-rows">
        {register && row("user", "gate", t("g2.visitorIn"), t("g2.visitorInSub"), start("visitor"))}
        {register && row("car", "site", t("g2.employeeIn"), t("g2.employeeInSub"), start("employee"))}
        {register && row("in", "reception", t("g2.truckIn"), t("g2.truckInSub"), start("truck"))}
        {can("transport.gate_exit") && row("truck", "transport", t("g2.truckOut"), t(trucksOut.length ? "g2.truckOutSub" : "g2.truckOutNone"), leavingTruck, trucksOut.length)}
        {can("removal.gate_check") && row("stock", "stock", t("g2.goodsOut"), t("g2.goodsOutSub"), { to: "/iesiri?scope=gate" })}
        {can("incident.report") && row("alert", "incident", t("g2.incident"), t("g2.incidentSub"), { to: "/incidente/nou" })}
      </div>
      {trucksOut.length > 0 && (
        <>
          <h2 id="plecare">{t("g2.trucksLeaving")}</h2>
          <div className="list">{trucksOut.map((x) => (
            <Link key={x.id} to={`/transporturi/${x.id}`} className="listitem row">
              <span><strong>{x.truck ?? x.code}</strong> <span className="muted small">{x.code}</span></span>
              <span className="badge warn">{t(`tr.status.${x.status}`)}</span>
            </Link>
          ))}</div>
        </>
      )}
      <div className="row-between"><h2>{t("gate.inside")}</h2>{inside && <span className="badge"><Icon n="users" /> {inside.length}</span>}</div>
      {!inside ? <Loading /> : inside.length === 0 ? <p className="muted">{t("gate.nobodyInside")}</p> : (
        <div className="inside">
          {inside.map((v) => (
            <div key={v.id} className="visit">
              <span className="avatar" aria-hidden>{v.kind === "visitor" ? initials(v.name) : <Icon n={KIND_ICON[v.kind] ?? "user"} />}</span>
              <div className="visit-text">
                <strong>{v.name}</strong>
                {v.authorization_status !== "not_required" && <> <span className={`badge ${authClass(v.authorization_status)}`}>{t(`gate.auth.${v.authorization_status}`)}</span></>}
                <div className="muted small">
                  {[v.visitor?.company, v.vehicle_registration !== v.name && v.vehicle_registration, t("gate.since", { time: timeOf(v.entry_at, i18n.language) }),
                    v.host && t("gate.visits", { name: v.host.name })].filter(Boolean).join(" · ")}
                  {v.seal_in && <> · <span className="seal-no"><Icon n="lock" /> {v.seal_in}</span></>} · <span className="photos" title={t("g2.photosN", { n: v.photos.length })}><Icon n="camera" /> {v.photos.length}</span>
                </div>
                {v.can_authorize && <div className="actions">
                  <button className="btn small" onClick={() => authorize(v, "authorized")}>{t("gate.authorize")}</button>
                  <button className="btn secondary small" onClick={() => authorize(v, "refused")}>{t("gate.refuse")}</button>
                </div>}
              </div>
              <Link className="iconbtn" aria-label={t("gate.report")} title={t("gate.report")} to={`/incidente/nou?source_type=visit&source_id=${v.id}&category=unauthorized_visitor`}><Icon n="alert" /></Link>
              {v.can_exit && <button className="btn small outline" onClick={() => { setNotice(""); setLeaving(v); }}>{t("g2.exit")}</button>}
            </div>
          ))}
        </div>
      )}
      {register && <details className="card"><summary className="small"><Icon n="car" /> {t("gate.vehicleCheck")}</summary><VehicleCheckCard /></details>}
      <Link to="/paza" className="chip"><Icon n="clock" />{t("sec.title")}</Link>
    </>
  );
}

function Steps({ n, of }: { n: number; of: number }) {
  return <div className="stepdots" aria-hidden>{Array.from({ length: of }, (_, i) => <span key={i} className={i <= n ? "on" : ""} />)}</div>;
}

function Flow({ title, step, of, children, onCancel }: { title: string; step: number; of: number; children: React.ReactNode; onCancel: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="gateflow">
      <div className="row"><h1>{title}</h1><button className="btn secondary small" onClick={onCancel}><Icon n="close" /> {t("common.cancel")}</button></div>
      <Steps n={step} of={of} />
      {children}
    </div>
  );
}

function useSave(onDone: (m: string) => void) {
  const { t } = useTranslation();
  const errText = useErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(label: string, path: string, body: Record<string, unknown>, files: QueuedFile[], ok: string) {
    setBusy(true); setError("");
    try {
      const r = await queueSubmit({ kind: "visit", label, path, body, files });
      onDone(r === "queued" ? t("gate.queued") : ok);
    } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }
  return { busy, error, save };
}

function Vehicle({ plate, setPlate, platePhoto, setPlatePhoto, cargo, setCargo, out = false }: {
  plate?: string; setPlate?: (s: string) => void; platePhoto: File | null; setPlatePhoto: (f: File | null) => void;
  cargo: File | null; setCargo: (f: File | null) => void; out?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <>
      {setPlate && <><label htmlFor="gplate">{t("gate.registration")}</label>
        <input id="gplate" className="biginput" value={plate} onChange={(e) => setPlate(e.target.value.toUpperCase())} autoCapitalize="characters" placeholder="B 123 ABC" /></>}
      <PhotoInput value={platePhoto} onChange={setPlatePhoto} label={t(out ? "g2.photoPlateOut" : "g2.photoPlate")} />
      <PhotoInput value={cargo} onChange={setCargo} label={t(out ? "g2.photoCargoOut" : "g2.photoCargo")} />
    </>
  );
}

function VisitorFlow({ start, onDone, onCancel }: { start: EntryStart; onDone: (m: string) => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const [step, setStep] = useState(0);
  const [opts, setOpts] = useState<VisitOptions | null>(null);
  const [idPhoto, setIdPhoto] = useState<File | null>(null);
  const [name, setName] = useState(start.name ?? "");
  const [company, setCompany] = useState("");
  const [found, setFound] = useState<VisitorOut[]>([]);
  const [known, setKnown] = useState<VisitorOut | null>(start.known ?? null);
  const [car, setCar] = useState<boolean | null>(start.plate ? true : null);
  const [plate, setPlate] = useState(start.plate ?? "");
  const [platePhoto, setPlatePhoto] = useState<File | null>(null);
  const [cargo, setCargo] = useState<File | null>(null);
  const [purpose, setPurpose] = useState("delivery");
  const [host, setHost] = useState("");
  const { busy, error, save } = useSave(onDone);
  useEffect(() => { get<VisitOptions>("/visit-options").then(setOpts).catch(() => undefined); }, []);
  useEffect(() => {
    if (known || name.trim().length < 3) { setFound([]); return; }
    const h = setTimeout(() => get<VisitorOut[]>(`/visitors?q=${encodeURIComponent(name.trim())}`).then(setFound).catch(() => setFound([])), 300);
    return () => clearTimeout(h);
  }, [name, known]);
  if (!opts) return <Loading />;
  const who = known?.full_name ?? name.trim();
  const next = <T,>(ok: T) => <button className="btn block bignext" disabled={!ok} onClick={() => setStep(step + 1)}>{t("g2.next")}</button>;
  const PURPOSE_ICON: Record<string, IconName> = { delivery: "stock", meeting: "meeting", service: "wrench", inspection: "list", interview: "briefcase", other: "help" };

  return (
    <Flow title={t("g2.visitorIn")} step={step} of={4} onCancel={onCancel}>
      {step === 0 && <>
        <p className="bighelp">{t("g2.stepName")}</p>
        {known ? (
          <div className="row card"><span><Icon n="user" /> <strong>{known.full_name}</strong> · {known.company ?? "—"}</span>
            <button className="btn small secondary" onClick={() => setKnown(null)}><Icon n="close" /></button></div>
        ) : <>
          <label htmlFor="gname">{t("gate.name")}</label>
          <input id="gname" className="biginput" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
          {found.length > 0 && <div className="list">{found.map((v) => (
            <button key={v.id} className="listitem demo-user" onClick={() => setKnown(v)}><strong>{v.full_name}</strong><span className="muted small">{v.company ?? "—"}</span></button>
          ))}</div>}
          <label htmlFor="gcomp">{t("gate.company")}</label>
          <input id="gcomp" value={company} onChange={(e) => setCompany(e.target.value)} autoComplete="off" />
        </>}
        {known && <p className="muted small"><Icon n="done" /> {t("g2.knownNoId")}</p>}
        <button className="btn block bignext" disabled={!(known || name.trim().length >= 3)} onClick={() => setStep(known ? 2 : 1)}>{t("g2.next")}</button>
      </>}
      {step === 1 && <>
        <p className="bighelp">{t("g2.stepId")}</p>
        <PhotoInput value={idPhoto} onChange={setIdPhoto} label={t("g2.photoId")} />
        <p className="muted small">{t("gate.gdpr")}</p>
        <button className="btn block bignext" disabled={!idPhoto} onClick={() => setStep(2)}>{t("g2.next")}</button>
      </>}
      {step === 2 && <>
        <p className="bighelp">{t("g2.stepCar")}</p>
        <div className="gate-big two">
          <button className={`bigbtn ${car === false ? "on" : ""}`} onClick={() => setCar(false)}><span><Icon n="walk" /></span>{t("g2.onFoot")}</button>
          <button className={`bigbtn ${car === true ? "on" : ""}`} onClick={() => setCar(true)}><span><Icon n="car" /></span>{t("g2.byCar")}</button>
        </div>
        {car && <Vehicle plate={plate} setPlate={setPlate} platePhoto={platePhoto} setPlatePhoto={setPlatePhoto} cargo={cargo} setCargo={setCargo} />}
        {next(car === false || (car && plate.replace(/\W/g, "").length >= 4 && platePhoto && cargo))}
      </>}
      {step === 3 && <>
        <p className="bighelp">{t("g2.stepPurpose")}</p>
        <div className="gate-big three">{opts.purposes.map((p) => (
          <button key={p} className={`bigbtn small ${purpose === p ? "on" : ""}`} onClick={() => setPurpose(p)}><span><Icon n={PURPOSE_ICON[p] ?? "help"} /></span>{t(`gate.purpose.${p}`)}</button>
        ))}</div>
        {purpose !== "delivery" && <>
          <label htmlFor="ghost">{t("g2.hostOptional")}</label>
          <select id="ghost" value={host} onChange={(e) => setHost(e.target.value)}>
            <option value="">—</option>{opts.hosts.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
        </>}
        <Alert kind="error">{error}</Alert>
        <button className="btn block bignext" disabled={busy} onClick={() => save(
          t("gate.entryOf", { name: who }), "/visits",
          { kind: "visitor", purpose, host_user_id: host || null, vehicle_registration: car ? plate : null,
            ...(known ? { visitor_id: known.id } : { full_name: name.trim(), company: company.trim() || null }) },
          [...file("visit_id_card", idPhoto), ...(car ? [...file("visit_plate_in", platePhoto), ...file("visit_cargo_in", cargo)] : [])],
          t("gate.entered", { name: who }),
        )}><Icon n="done" /> {t("gate.registerEntry")}</button>
      </>}
      {step > 0 && <button className="btn secondary block" onClick={() => setStep(step === 2 && known ? 0 : step - 1)}>← {t("g2.back")}</button>}
    </Flow>
  );
}

function EmployeeFlow({ start, onDone, onCancel }: { start: EntryStart; onDone: (m: string) => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const [opts, setOpts] = useState<VisitOptions | null>(null);
  const [q, setQ] = useState(start.name ?? "");
  const [who, setWho] = useState<{ id: string; name: string } | null>(null);
  const [plate, setPlate] = useState(start.plate ?? "");
  const [platePhoto, setPlatePhoto] = useState<File | null>(null);
  const [cargo, setCargo] = useState<File | null>(null);
  const { busy, error, save } = useSave(onDone);
  useEffect(() => { get<VisitOptions>("/visit-options").then(setOpts).catch(() => undefined); }, []);
  if (!opts) return <Loading />;
  const list = opts.hosts.filter((h) => h.name.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 8);
  return (
    <Flow title={t("g2.employeeIn")} step={who ? 1 : 0} of={2} onCancel={onCancel}>
      <p className="bighelp">{t("g2.employeeHelp")}</p>
      {who ? (
        <div className="row card"><strong><Icon n="worker" /> {who.name}</strong><button className="btn small secondary" onClick={() => setWho(null)}><Icon n="close" /></button></div>
      ) : <>
        <label htmlFor="gq">{t("g2.whoIsIt")}</label>
        <input id="gq" className="biginput" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off" />
        <div className="list">{list.map((h) => <button key={h.id} className="listitem demo-user" onClick={() => setWho(h)}><strong>{h.name}</strong></button>)}</div>
      </>}
      {who && <>
        <Vehicle plate={plate} setPlate={setPlate} platePhoto={platePhoto} setPlatePhoto={setPlatePhoto} cargo={cargo} setCargo={setCargo} />
        <Alert kind="error">{error}</Alert>
        <button className="btn block bignext" disabled={busy || plate.replace(/\W/g, "").length < 4 || !platePhoto} onClick={() => save(
          t("gate.entryOf", { name: who.name }), "/visits",
          { kind: "employee", employee_user_id: who.id, vehicle_registration: plate },
          [...file("visit_plate_in", platePhoto), ...file("visit_cargo_in", cargo)], t("gate.entered", { name: who.name }),
        )}><Icon n="done" /> {t("gate.registerEntry")}</button>
      </>}
    </Flow>
  );
}

function TruckFlow({ start, onDone, onCancel }: { start: EntryStart; onDone: (m: string) => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const [plate, setPlate] = useState(start.plate ?? "");
  const [seal, setSeal] = useState("");
  const [platePhoto, setPlatePhoto] = useState<File | null>(null);
  const [cargo, setCargo] = useState<File | null>(null);
  const { busy, error, save } = useSave(onDone);
  return (
    <Flow title={t("g2.truckIn")} step={0} of={1} onCancel={onCancel}>
      <p className="bighelp">{t("g2.truckHelp")}</p>
      <label htmlFor="gseal"><Icon n="lock" /> {t("g2.seal")}</label>
      <input id="gseal" className="biginput" value={seal} onChange={(e) => setSeal(e.target.value.toUpperCase())} autoCapitalize="characters" placeholder={t("g2.noSeal")} />
      <Vehicle plate={plate} setPlate={setPlate} platePhoto={platePhoto} setPlatePhoto={setPlatePhoto} cargo={cargo} setCargo={setCargo} />
      <Alert kind="error">{error}</Alert>
      <button className="btn block bignext" disabled={busy || plate.replace(/\W/g, "").length < 4 || !platePhoto} onClick={() => save(
        t("gate.entryOf", { name: plate }), "/visits",
        { kind: "truck", vehicle_registration: plate, seal_number: seal || null },
        [...file("visit_plate_in", platePhoto), ...file("visit_cargo_in", cargo)], t("gate.entered", { name: plate }),
      )}><Icon n="done" /> {t("gate.registerEntry")}</button>
    </Flow>
  );
}

function ExitFlow({ v, onDone, onCancel }: { v: VisitOut; onDone: (m: string) => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const [platePhoto, setPlatePhoto] = useState<File | null>(null);
  const [cargo, setCargo] = useState<File | null>(null);
  const [seal, setSeal] = useState("");
  const { busy, error, save } = useSave(onDone);
  const vehicle = !!v.vehicle_registration;
  return (
    <Flow title={`${t("g2.exit")}: ${v.name}`} step={0} of={1} onCancel={onCancel}>
      {vehicle ? <>
        <p className="bighelp">{t("g2.exitCarHelp", { plate: v.vehicle_registration })}</p>
        {v.kind === "truck" && <><label htmlFor="gsealo"><Icon n="lock" /> {t("g2.sealOut")}</label>
          <input id="gsealo" className="biginput" value={seal} onChange={(e) => setSeal(e.target.value.toUpperCase())} autoCapitalize="characters" placeholder={t("g2.noSeal")} /></>}
        <Vehicle platePhoto={platePhoto} setPlatePhoto={setPlatePhoto} cargo={cargo} setCargo={setCargo} out />
      </> : <p className="bighelp">{t("g2.exitFootHelp")}</p>}
      <Alert kind="error">{error}</Alert>
      <button className="btn block bignext exitbtn" disabled={busy || (vehicle && (!platePhoto || !cargo))} onClick={() => save(
        t("gate.exitOf", { name: v.name }), `/visits/${v.id}/exit`, v.kind === "truck" ? { seal_number: seal || null } : {},
        vehicle ? [...file("visit_plate_out", platePhoto), ...file("visit_cargo_out", cargo)] : [], t("gate.exited", { name: v.name }),
      )}><Icon n="done" /> {t("g2.confirmExit")}</button>
    </Flow>
  );
}
