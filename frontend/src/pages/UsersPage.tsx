import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { get, post } from "../api/client";
import type { RoleOut, UserOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, useErrorText } from "../components/ui";

export function roleLabel(r: { name_ro: string; name_en: string }, lang: string) {
  return lang === "en" ? r.name_en : r.name_ro;
}

export default function UsersPage() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const [users, setUsers] = useState<UserOut[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const errText = useErrorText();

  useEffect(() => {
    const h = setTimeout(() => {
      get<UserOut[]>(`/users${q ? `?q=${encodeURIComponent(q)}` : ""}`)
        .then(setUsers)
        .catch((e) => setError(errText(e)));
    }, 250);
    return () => clearTimeout(h);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  return (
    <>
      <div className="row">
        <h1>{t("users.title")}</h1>
        {can("user.manage") && <Link className="btn small" to="/admin/utilizatori/nou">+ {t("users.new")}</Link>}
      </div>
      <input placeholder={t("common.search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("common.search")} />
      <Alert kind="error">{error}</Alert>
      {!users ? <Loading /> : (
        <div className="list" style={{ marginTop: ".8rem" }}>
          {users.map((u) => (
            <Link key={u.id} to={`/admin/utilizatori/${u.id}`} className="listitem">
              <div className="row">
                <strong>{u.full_name}</strong>
                <span className={`badge ${u.status === "active" ? "ok" : "bad"}`}>{t(`users.${u.status}`)}</span>
              </div>
              <div className="muted small">@{u.username} · {u.roles.map((r) => roleLabel(r, i18n.language)).join(", ") || "—"}</div>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

export function NewUserPage() {
  const { t, i18n } = useTranslation();
  const nav = useNavigate();
  const errText = useErrorText();
  const [roles, setRoles] = useState<RoleOut[]>([]);
  const [form, setForm] = useState({ username: "", full_name: "", email: "", phone: "", language: "ro", temporary_password: "" });
  const [selected, setSelected] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    get<RoleOut[]>("/roles").then(setRoles).catch((e) => setError(errText(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const u = await post<UserOut>("/users", {
        ...form,
        email: form.email || null,
        phone: form.phone || null,
        role_codes: selected,
      });
      nav(`/admin/utilizatori/${u.id}`, { replace: true });
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h1>{t("users.new")}</h1>
      <label htmlFor="un">{t("users.username")}</label>
      <input id="un" autoCapitalize="none" value={form.username} onChange={set("username")} required />
      <label htmlFor="fn">{t("users.fullName")}</label>
      <input id="fn" value={form.full_name} onChange={set("full_name")} required />
      <label htmlFor="em">{t("users.email")}</label>
      <input id="em" type="email" value={form.email} onChange={set("email")} />
      <label htmlFor="ph">{t("users.phone")}</label>
      <input id="ph" type="tel" value={form.phone} onChange={set("phone")} />
      <label htmlFor="lg">{t("users.language")}</label>
      <select id="lg" value={form.language} onChange={set("language")}>
        <option value="ro">Română</option>
        <option value="en">English</option>
      </select>
      <label>{t("users.roles")}</label>
      {roles.map((r) => (
        <label key={r.code} className="check">
          <input type="checkbox" checked={selected.includes(r.code)}
            onChange={(e) => setSelected(e.target.checked ? [...selected, r.code] : selected.filter((c) => c !== r.code))} />
          {roleLabel(r, i18n.language)}
        </label>
      ))}
      <label htmlFor="tp">{t("users.tempPassword")}</label>
      <input id="tp" type="text" autoComplete="off" value={form.temporary_password} onChange={set("temporary_password")} required />
      <p className="muted small">{t("users.tempHelp")} {t("pwd.rules")}</p>
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={busy}>{t("common.create")}</button>
        <Link className="btn secondary" to="/admin/utilizatori">{t("common.cancel")}</Link>
      </div>
    </form>
  );
}
