import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { get } from "../api/client";
import type { TransportSummary, VisitOut, VisitorOut } from "../api/types";
import { Icon } from "../components/Icon";

/** What the guard already knows about the person or car at the gate, so nothing is typed twice. */
export interface EntryStart { plate?: string; name?: string; known?: VisitorOut }

const bare = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, "");
const isPlate = (s: string) => /^(?=.*\d)[A-Z0-9]{4,10}$/.test(bare(s)) && !/^\p{L}{3,}\s+\p{L}/u.test(s.trim());

/** Our own labels hold a link to the app; anything else is searched as text. */
export function pathFromCode(text: string): string | null {
  const m = /^https?:\/\/[^/]+(\/(?:stoc\/cod|stoc|receptii|transporturi|tratare|iesiri)\/[A-Za-z0-9%_-]+(?:\/[A-Za-z0-9%_-]+)?)$/.exec(text.trim());
  return m ? m[1] : null;
}

export function FindFlow({ inside, trucksOut, onExit, onEntry, onCancel }: {
  inside: VisitOut[]; trucksOut: TransportSummary[]; onExit: (v: VisitOut) => void;
  onEntry: (kind: "visitor" | "employee" | "truck", start: EntryStart) => void; onCancel: () => void;
}) {
  const { t } = useTranslation();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [known, setKnown] = useState<VisitorOut[]>([]);
  useEffect(() => {
    if (q.trim().length < 3) { setKnown([]); return; }
    const h = setTimeout(() => get<VisitorOut[]>(`/visitors?q=${encodeURIComponent(q.trim())}`).then(setKnown).catch(() => setKnown([])), 300);
    return () => clearTimeout(h);
  }, [q]);
  const code = bare(q), text = q.trim().toLowerCase();
  const plate = isPlate(q);
  const hits = text.length < 2 ? [] : inside.filter((v) => v.name.toLowerCase().includes(text)
    || (code.length > 1 && (bare(v.vehicle_registration ?? "").includes(code) || bare(v.code) === code)));
  const trucks = code.length < 3 ? [] : trucksOut.filter((x) => bare(x.truck ?? "").includes(code) || bare(x.code) === code);
  return (
    <div className="gateflow">
      <div className="row"><h1>{t("g2.scan")}</h1><button className="btn secondary small" onClick={onCancel}><Icon n="close" /> {t("common.cancel")}</button></div>
      <QrCamera onCode={(c) => { const path = pathFromCode(c); if (path) nav(path); else setQ(c.slice(0, 60)); }} />
      <label htmlFor="gfind">{t("g2.scanInput")}</label>
      <input id="gfind" className="biginput" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off" autoCapitalize="characters" placeholder="B 123 ABC" />
      {hits.length > 0 && <>
        <h2>{t("g2.scanInside")}</h2>
        <div className="list">{hits.map((v) => (
          <div key={v.id} className="listitem row"><span><strong>{v.name}</strong>{v.vehicle_registration && v.vehicle_registration !== v.name && <span className="muted small"> · {v.vehicle_registration}</span>}</span>
            {v.can_exit && <button className="btn small outline" onClick={() => onExit(v)}>{t("g2.exit")}</button>}</div>
        ))}</div>
      </>}
      {trucks.length > 0 && <>
        <h2>{t("g2.trucksLeaving")}</h2>
        <div className="list">{trucks.map((x) => <Link key={x.id} to={`/transporturi/${x.id}`} className="listitem row"><strong>{x.truck ?? x.code}</strong><span className="muted small">{x.code}</span></Link>)}</div>
      </>}
      {known.length > 0 && <>
        <h2>{t("g2.scanKnown")}</h2>
        <div className="list">{known.map((v) => (
          <button key={v.id} className="listitem demo-user" onClick={() => onEntry("visitor", { known: v })}><strong>{v.full_name}</strong><span className="muted small">{v.company ?? "—"}</span></button>
        ))}</div>
      </>}
      {text.length >= 3 && hits.length === 0 && <>
        <h2>{t("g2.scanNew")}</h2>
        <div className="gate-big three">
          <button className="bigbtn small" onClick={() => onEntry("visitor", plate ? { plate: code } : { name: q.trim() })}><span><Icon n="user" /></span>{t("g2.visitorIn")}</button>
          <button className="bigbtn small" onClick={() => onEntry("employee", plate ? { plate: code } : { name: q.trim() })}><span><Icon n="worker" /></span>{t("g2.employeeIn")}</button>
          <button className="bigbtn small" onClick={() => onEntry("truck", plate ? { plate: code } : {})}><span><Icon n="truck" /></span>{t("g2.truckIn")}</button>
        </div>
      </>}
    </div>
  );
}

type Reader = (video: HTMLVideoElement) => Promise<string | null>;
interface BarcodeDetectorLike { detect(v: HTMLVideoElement): Promise<{ rawValue: string }[]> }

/** The phone's own reader where it has one (Android); a small bundled one elsewhere (iPhone). */
async function makeReader(): Promise<Reader> {
  const BD = (window as unknown as { BarcodeDetector?: { new (o: { formats: string[] }): BarcodeDetectorLike; getSupportedFormats(): Promise<string[]> } }).BarcodeDetector;
  if (BD && (await BD.getSupportedFormats().catch(() => [] as string[])).includes("qr_code")) {
    const d = new BD({ formats: ["qr_code"] });
    return async (v) => (await d.detect(v))[0]?.rawValue ?? null;
  }
  const { default: jsQR } = await import("jsqr");
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  return async (v) => {
    if (!ctx || !v.videoWidth) return null;
    canvas.width = 480; canvas.height = Math.round((480 * v.videoHeight) / v.videoWidth);
    ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    return jsQR(img.data, img.width, img.height)?.data || null;
  };
}

function QrCamera({ onCode }: { onCode: (text: string) => void }) {
  const { t } = useTranslation();
  const video = useRef<HTMLVideoElement>(null);
  const cb = useRef(onCode);
  const [off, setOff] = useState(false);
  useEffect(() => { cb.current = onCode; });
  useEffect(() => {
    let stream: MediaStream | null = null, timer = 0, alive = true, last = "";
    (async () => {
      const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      if (!alive) { s.getTracks().forEach((x) => x.stop()); return; }
      stream = s;
      const v = video.current;
      if (!v) return;
      v.srcObject = s;
      await v.play();
      const read = await makeReader();
      const tick = async () => {
        if (!alive) return;
        const c = await read(v).catch(() => null);
        if (alive && c && c !== last) { last = c; cb.current(c); }
        if (alive) timer = window.setTimeout(tick, 250);
      };
      void tick();
    })().catch(() => { if (alive) setOff(true); });
    return () => { alive = false; window.clearTimeout(timer); stream?.getTracks().forEach((x) => x.stop()); };
  }, []);
  if (off) return <div className="alert info">{t("g2.scanNoCam")}</div>;
  return (
    <>
      <div className="qrcam"><video ref={video} muted playsInline /><span /></div>
      <p className="muted small">{t("g2.scanHelp")}</p>
    </>
  );
}
