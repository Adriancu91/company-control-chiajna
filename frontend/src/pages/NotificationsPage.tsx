import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api, get, post, put } from "../api/client";
import { Alert, formatDateTime, useErrorText, Empty } from "../components/ui";
import { Icon } from "../components/Icon";

interface Item { id: number; category: string; title: string; body: string | null; url: string | null; created_at: string; read: boolean }
interface Inbox { unread: number; items: Item[] }
interface PushInfo { enabled: boolean; public_key: string | null; subscriptions: number }
const CATS = ["incident", "gate", "reception", "transport", "stock"];

const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const isIos = () => /iPhone|iPad|iPod/.test(navigator.userAgent);
const standalone = () => window.matchMedia?.("(display-mode: standalone)").matches || (navigator as unknown as { standalone?: boolean }).standalone === true;

function keyBytes(b64: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

/** Everything that happened, newest first, and the switch for notifications on this phone. */
export default function NotificationsPage() {
  const { t, i18n } = useTranslation();
  const nav = useNavigate();
  const errText = useErrorText();
  const [box, setBox] = useState<Inbox | null>(null);
  const [info, setInfo] = useState<PushInfo | null>(null);
  const [here, setHere] = useState<PushSubscription | null>(null);
  const [prefs, setPrefs] = useState<Record<string, boolean> | null>(null);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    get<Inbox>("/notifications").then((b) => { setBox(b); window.dispatchEvent(new Event("ccc:notifications")); }).catch((e) => setMsg({ error: errText(e), ok: "" }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    load();
    get<PushInfo>("/notifications/push").then(setInfo).catch(() => undefined);
    get<{ categories: Record<string, boolean> }>("/notifications/prefs").then((p) => setPrefs(p.categories)).catch(() => undefined);
    if (pushSupported()) navigator.serviceWorker.getRegistration().then((r) => r?.pushManager.getSubscription()).then((s) => setHere(s ?? null)).catch(() => undefined);
    const timer = window.setInterval(load, 20000);
    return () => window.clearInterval(timer);
  }, [load]);

  const enable = async () => {
    setBusy(true); setMsg({ error: "", ok: "" });
    try {
      if (!info?.public_key) throw new Error(t("ntf.serverOff"));
      const perm = await Notification.requestPermission();
      if (perm !== "granted") throw new Error(t("ntf.denied"));
      const reg = await navigator.serviceWorker.ready;
      const sub = (await reg.pushManager.getSubscription()) ?? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(info.public_key) });
      setInfo(await post<PushInfo>("/notifications/push", sub.toJSON()));
      setHere(sub);
      setMsg({ error: "", ok: t("ntf.enabled") });
    } catch (e) { setMsg({ error: e instanceof Error && !("status" in e) ? e.message : errText(e), ok: "" }); } finally { setBusy(false); }
  };
  const disable = async () => {
    if (!here) return;
    setBusy(true);
    try {
      await api("DELETE", `/notifications/push?endpoint=${encodeURIComponent(here.endpoint)}`);
      await here.unsubscribe();
      setHere(null);
      setInfo(await get<PushInfo>("/notifications/push"));
    } catch (e) { setMsg({ error: errText(e), ok: "" }); } finally { setBusy(false); }
  };
  const open = async (n: Item) => {
    if (!n.read) await post(`/notifications/${n.id}/read`).catch(() => undefined);
    if (n.url) nav(n.url); else load();
  };

  return (
    <>
      <h1><Icon n="bell" /> {t("ntf.title")}</h1>
      <Alert kind="success">{msg.ok}</Alert>
      <Alert kind="error">{msg.error}</Alert>

      <div className="card">
        <h2><Icon n="phone" /> {t("ntf.phone")}</h2>
        {!pushSupported() ? (
          <p className="small">{isIos() && !standalone() ? t("ntf.iosInstall") : t("ntf.unsupported")}</p>
        ) : here ? (
          <>
            <p className="small ok-text"><Icon n="check" /> {t("ntf.onHere")}</p>
            <div className="actions">
              <button type="button" className="btn secondary" disabled={busy} onClick={async () => { await post("/notifications/test"); setMsg({ error: "", ok: t("ntf.testSent") }); }}>{t("ntf.test")}</button>
              <button type="button" className="btn secondary" disabled={busy} onClick={disable}>{t("ntf.turnOff")}</button>
            </div>
          </>
        ) : (
          <>
            <p className="small">{t("ntf.offHere")}</p>
            <button type="button" className="btn block" disabled={busy || !info?.enabled} onClick={enable}>{t("ntf.turnOn")}</button>
          </>
        )}
        {info && info.subscriptions > 0 && <p className="muted small">{t("ntf.devices", { count: info.subscriptions })}</p>}
      </div>

      {prefs && (
        <div className="card">
          <h2>{t("ntf.what")}</h2>
          {CATS.map((c) => (
            <label key={c} className="check">
              <input type="checkbox" checked={prefs[c] !== false} onChange={async (e) => {
                const next = { ...prefs, [c]: e.target.checked };
                setPrefs(next);
                try { await put("/notifications/prefs", { categories: next }); } catch (err) { setMsg({ error: errText(err), ok: "" }); }
              }} /> {t(`ntf.cat.${c}`)}
            </label>
          ))}
        </div>
      )}

      <div className="row-between">
        <h2>{t("ntf.inbox")}</h2>
        {box && box.unread > 0 && <button type="button" className="btn small secondary" onClick={async () => { await post("/notifications/read-all"); load(); }}>{t("ntf.readAll")}</button>}
      </div>
      {box && box.items.length === 0 && <Empty icon="bell" text={t("ntf.empty")} hint={t("empty.notificationsHint")} />}
      <div className="list">
        {box?.items.map((n) => (
          <button type="button" key={n.id} className={`listitem file ${n.read ? "" : "unread"}`} onClick={() => open(n)}>
            <div style={{ width: "100%" }}>
              <div className="row-between"><strong>{n.title}</strong>{!n.read && <span className="badge warn">{t("ntf.new")}</span>}</div>
              {n.body && <div className="small">{n.body}</div>}
              <div className="muted small">{t(`ntf.cat.${n.category}`)} · {formatDateTime(n.created_at, i18n.language)}</div>
            </div>
          </button>
        ))}
      </div>
    </>
  );
}
