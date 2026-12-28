import QRCode from "qrcode";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { post } from "../api/client";
import type { Me } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, useErrorText } from "../components/ui";
import { setLanguage, type Lang } from "../i18n";
import { ClaudeCard } from "./ClaudePage";
import ChangePasswordPage from "./ChangePasswordPage";

export default function ProfilePage() {
  const { t } = useTranslation();
  const { user, setUser, logout } = useAuth();
  const errText = useErrorText();
  const [setup, setSetup] = useState<{ secret: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [pwd, setPwd] = useState("");
  const [msg, setMsg] = useState({ error: "", ok: "" });

  if (!user) return null;

  async function changeLang(l: Lang) {
    setLanguage(l);
    try { setUser(await post<Me>("/auth/language", { language: l })); } catch { /* offline: local only */ }
  }

  async function startMfa() {
    setMsg({ error: "", ok: "" });
    try {
      const s = await post<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup");
      setSetup({ secret: s.secret, qr: await QRCode.toDataURL(s.otpauth_uri, { margin: 1, width: 400 }) });
    } catch (e) { setMsg({ error: errText(e), ok: "" }); }
  }

  async function enableMfa() {
    try {
      setUser(await post<Me>("/auth/mfa/enable", { code }));
      setSetup(null); setCode("");
      setMsg({ error: "", ok: t("users.saved") });
    } catch (e) { setMsg({ error: errText(e), ok: "" }); }
  }

  async function disableMfa() {
    try {
      setUser(await post<Me>("/auth/mfa/disable", { password: pwd }));
      setPwd("");
      setMsg({ error: "", ok: t("users.saved") });
    } catch (e) { setMsg({ error: errText(e), ok: "" }); }
  }

  return (
    <>
      <h1>{t("profile.title")}</h1>
      <div className="card">
        <strong>{user.full_name}</strong>
        <div className="muted small">@{user.username}</div>
        <label htmlFor="lang">{t("profile.language")}</label>
        <select id="lang" value={user.language} onChange={(e) => void changeLang(e.target.value as Lang)}>
          <option value="ro">Română</option>
          <option value="en">English</option>
        </select>
      </div>

      <div className="card">
        <div className="row">
          <h2 style={{ margin: 0 }}>{t("profile.mfaTitle")}</h2>
          <span className={`badge ${user.mfa_enabled ? "ok" : "warn"}`}>{user.mfa_enabled ? t("profile.mfaOn") : t("profile.mfaOff")}</span>
        </div>
        <Alert kind="error">{msg.error}</Alert>
        <Alert kind="success">{msg.ok}</Alert>
        {!user.mfa_enabled && !setup && (
          <div className="actions"><button className="btn small" onClick={() => void startMfa()}>{t("profile.mfaEnable")}</button></div>
        )}
        {setup && (
          <>
            <p className="muted small">{t("profile.mfaScan")}</p>
            <img className="qr" src={setup.qr} alt="QR MFA" />
            <p className="muted small">{t("profile.mfaSecret")} <code className="secret">{setup.secret}</code></p>
            <label htmlFor="mc">{t("login.mfaCode")}</label>
            <input id="mc" inputMode="numeric" maxLength={8} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            <div className="actions"><button className="btn small" disabled={code.length < 6} onClick={() => void enableMfa()}>{t("common.confirm")}</button></div>
          </>
        )}
        {user.mfa_enabled && (
          <>
            <p className="muted small">{t("profile.mfaDisableHelp")}</p>
            <input type="password" aria-label={t("login.password")} value={pwd} onChange={(e) => setPwd(e.target.value)} />
            <div className="actions"><button className="btn secondary small" disabled={!pwd} onClick={() => void disableMfa()}>{t("profile.mfaDisable")}</button></div>
          </>
        )}
      </div>

      <ClaudeCard />

      <ChangePasswordPage />

      <div className="card">
        <h2 style={{ marginTop: 0 }}>{t("profile.install")}</h2>
        <p className="muted small">{t("profile.installIos")}</p>
        <p className="muted small">{t("profile.installAndroid")}</p>
      </div>

      <button className="btn secondary block" onClick={() => void logout()}>{t("profile.logout")}</button>
    </>
  );
}
