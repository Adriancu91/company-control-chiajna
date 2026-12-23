import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Alert, useErrorText } from "../components/ui";
import { DemoBanner, DemoLogin } from "../demo/DemoUi";
import { setLanguage } from "../i18n";

export default function LoginPage() {
  const { t, i18n } = useTranslation();
  const { user, login, verifyMfa } = useAuth();
  const errText = useErrorText();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mfaToken) {
        await verifyMfa(mfaToken, code);
      } else {
        const r = await login(username, password);
        if ("mfaToken" in r) setMfaToken(r.mfaToken);
      }
    } catch (err) {
      setError(errText(err));
      if (mfaToken && err instanceof Error && "code" in err && err.code === "mfa_token_invalid") {
        setMfaToken(null);
        setCode("");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      {import.meta.env.VITE_DEMO === "1" && <DemoBanner />}
      <form className="login-card" onSubmit={submit} noValidate>
        <div className="login-logo">
          <img src={`${import.meta.env.BASE_URL}icons/icon.svg`} alt="" />
          <h1>{t("app.name")}</h1>
          <small>{t("app.site")}</small>
        </div>
        {!mfaToken ? (
          <>
            <label htmlFor="u">{t("login.username")}</label>
            <input id="u" autoComplete="username" autoCapitalize="none" value={username}
              onChange={(e) => setUsername(e.target.value)} required />
            <label htmlFor="p">{t("login.password")}</label>
            <input id="p" type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} required />
          </>
        ) : (
          <>
            <p className="muted">{t("login.mfaHelp")}</p>
            <label htmlFor="c">{t("login.mfaCode")}</label>
            <input id="c" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]*" maxLength={8}
              value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus />
          </>
        )}
        <Alert kind="error">{error}</Alert>
        <div className="actions">
          <button className="btn block" disabled={busy || (!mfaToken ? !username || !password : code.length < 6)}>
            {mfaToken ? t("login.verify") : t("login.submit")}
          </button>
        </div>
        <div className="lang-switch">
          {(["ro", "en"] as const).map((l) => (
            <button type="button" key={l} className={i18n.language === l ? "on" : ""} onClick={() => setLanguage(l)}>
              {l.toUpperCase()}
            </button>
          ))}
        </div>
      </form>
      {import.meta.env.VITE_DEMO === "1" && <DemoLogin onPick={(u) => { setUsername(u); setError(""); login(u, "demo").catch((e) => setError(errText(e))); }} />}
    </div>
  );
}
