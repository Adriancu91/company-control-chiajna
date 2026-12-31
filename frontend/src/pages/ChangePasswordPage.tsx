import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Alert, useErrorText } from "../components/ui";

export default function ChangePasswordPage({ forced = false }: { forced?: boolean }) {
  const { t } = useTranslation();
  const { reload, logout } = useAuth();
  const nav = useNavigate();
  const errText = useErrorText();
  const [cur, setCur] = useState("");
  const [n1, setN1] = useState("");
  const [n2, setN2] = useState("");
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setOk("");
    if (n1 !== n2) return setError(t("pwd.mismatch"));
    setBusy(true);
    try {
      await post("/auth/password", { current_password: cur, new_password: n1 });
      await reload();
      setOk(t("pwd.changed"));
      setCur(""); setN1(""); setN2("");
      if (forced) nav("/", { replace: true });
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  }

  const body = (
    <form onSubmit={submit} className={forced ? "login-card" : "card"}>
      <h1>{t("pwd.title")}</h1>
      {forced && <Alert kind="info">{t("pwd.forced")}</Alert>}
      <label htmlFor="cur">{t("pwd.current")}</label>
      <input id="cur" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} />
      <label htmlFor="n1">{t("pwd.new")}</label>
      <input id="n1" type="password" autoComplete="new-password" value={n1} onChange={(e) => setN1(e.target.value)} />
      <label htmlFor="n2">{t("pwd.repeat")}</label>
      <input id="n2" type="password" autoComplete="new-password" value={n2} onChange={(e) => setN2(e.target.value)} />
      <p className="muted small">{t("pwd.rules")}</p>
      <Alert kind="error">{error}</Alert>
      <Alert kind="success">{ok}</Alert>
      <div className="actions">
        <button className="btn block" disabled={busy || !cur || !n1 || !n2}>{t("common.save")}</button>
        {forced && (
          <button type="button" className="btn secondary block" onClick={() => void logout()}>
            {t("profile.logout")}
          </button>
        )}
      </div>
    </form>
  );
  return forced ? <div className="login-wrap">{body}</div> : body;
}
