import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { DEMO, del, get, post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Alert, formatDateTime, useErrorText } from "../components/ui";

const CONNECTORS_URL = "https://claude.ai/customize/connectors";

interface Info { url: string; connections: { id: string; created_at: string; last_used_at: string }[] }

/** Profile card: how the administrator links their own Claude app, and how to unlink it. */
export function ClaudeCard() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const allowed = !DEMO && can("settings.manage");

  const load = useCallback(
    () => get<Info>("/connector").then(setInfo).catch((e) => setError(errText(e))),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  useEffect(() => { if (allowed) void load(); }, [allowed, load]);
  if (!allowed) return null;

  async function disconnect(id: string) {
    try { await del(`/connector/${id}`); await load(); } catch (e) { setError(errText(e)); }
  }

  const on = !!info?.connections.length;
  return (
    <div className="card" id="claude">
      <div className="row">
        <h2 style={{ margin: 0 }}>{t("claude.title")}</h2>
        {info && <span className={`badge ${on ? "ok" : "warn"}`}>{t(on ? "claude.on" : "claude.off")}</span>}
      </div>
      <p className="muted small">{t("claude.intro")}</p>
      <Alert kind="error">{error}</Alert>
      {info && (
        <>
          <label htmlFor="claude-url">{t("claude.address")}</label>
          <input id="claude-url" readOnly value={info.url} onFocus={(e) => e.target.select()} />
          <div className="actions">
            <button className="btn small" onClick={() => void navigator.clipboard.writeText(info.url).then(() => setCopied(true))}>
              {t(copied ? "claude.copied" : "claude.copy")}
            </button>
          </div>
          {!on && (
            <ol className="small">
              <li>{t("claude.step1")} <a href={CONNECTORS_URL} target="_blank" rel="noreferrer">{t("claude.step1Link")}</a></li>
              <li>{t("claude.step2")}</li>
              <li>{t("claude.step3")}</li>
            </ol>
          )}
          {info.connections.map((c) => (
            <div key={c.id} className="row" data-connection={c.id}>
              <span className="small">{t("claude.since", { date: formatDateTime(c.created_at, i18n.language) })}</span>
              <button className="btn secondary small" onClick={() => void disconnect(c.id)}>{t("claude.disconnect")}</button>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

const CALLBACK_HOSTS = ["claude.ai", "claude.com"];

function callbackUrl(value: string | null): URL | null {
  try {
    const u = new URL(value ?? "");
    return u.protocol === "https:" && CALLBACK_HOSTS.includes(u.host) ? u : null;
  } catch {
    return null;
  }
}

/** Where Claude sends the administrator to agree to the connection (after the normal login). */
export default function ClaudeConsentPage() {
  const { t } = useTranslation();
  const { user, can } = useAuth();
  const errText = useErrorText();
  const [q] = useSearchParams();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const back = callbackUrl(q.get("redirect_uri"));

  async function allow() {
    setBusy(true);
    setError("");
    try {
      const r = await post<{ redirect_to: string }>("/connector/authorize", {
        client_id: q.get("client_id") ?? "",
        redirect_uri: q.get("redirect_uri") ?? "",
        code_challenge: q.get("code_challenge") ?? "",
        code_challenge_method: q.get("code_challenge_method") ?? "",
        state: q.get("state"),
        resource: q.get("resource"),
      });
      window.location.assign(r.redirect_to);
    } catch (e) {
      setError(errText(e));
      setBusy(false);
    }
  }

  function deny() {
    if (!back) return;
    back.searchParams.set("error", "access_denied");
    const state = q.get("state");
    if (state) back.searchParams.set("state", state);
    window.location.assign(back.toString());
  }

  const problem = !back ? t("claude.invalid") : !can("settings.manage") ? t("claude.adminOnly") : "";
  return (
    <div className="login-wrap">
      <div className="login-card">
        <div className="login-logo">
          <img src={`${import.meta.env.BASE_URL}icons/icon.svg`} alt="" />
          <h1>{t("claude.consentTitle")}</h1>
          <small>{t("app.name")}</small>
        </div>
        {problem ? <Alert kind="error">{problem}</Alert> : (
          <>
            <p><b>{t("claude.consentAs", { name: user?.full_name })}</b></p>
            <ul>
              <li>{t("claude.can1")}</li>
              <li>{t("claude.can2")}</li>
              <li>{t("claude.can3")}</li>
            </ul>
            <p className="muted small">{t("claude.data")} {t("claude.returns", { host: back?.host })}</p>
            <Alert kind="error">{error}</Alert>
            <div className="actions">
              <button className="btn block" disabled={busy} onClick={() => void allow()}>{t("claude.allow")}</button>
              <button className="btn secondary block" disabled={busy} onClick={deny}>{t("claude.deny")}</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
