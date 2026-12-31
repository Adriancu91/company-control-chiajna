import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { get, patch, post, put } from "../api/client";
import type { Override, PermissionOut, RoleOut, UserOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, formatDateTime, useErrorText } from "../components/ui";
import { roleLabel } from "./UsersPage";
import { Icon } from "../components/Icon";

export function groupByModule(perms: PermissionOut[]) {
  const groups = new Map<string, PermissionOut[]>();
  for (const p of perms) groups.set(p.module, [...(groups.get(p.module) ?? []), p]);
  return [...groups.entries()];
}

export default function UserDetailPage() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const { can, user: me } = useAuth();
  const errText = useErrorText();
  const [u, setU] = useState<UserOut | null>(null);
  const [roles, setRoles] = useState<RoleOut[]>([]);
  const [perms, setPerms] = useState<PermissionOut[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [overrides, setOverrides] = useState<Record<string, Override["effect"]>>({});
  const [tempPwd, setTempPwd] = useState("");
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const manage = can("user.manage");
  const manageRoles = manage && can("role.manage");

  const accept = useCallback((x: UserOut) => {
    setU(x);
    setSelected(x.roles.map((r) => r.code));
    setOverrides(Object.fromEntries(x.overrides.map((o) => [o.permission, o.effect])));
  }, []);

  useEffect(() => {
    Promise.all([get<UserOut>(`/users/${id}`), get<RoleOut[]>("/roles"), get<PermissionOut[]>("/permissions")])
      .then(([x, r, p]) => { accept(x); setRoles(r); setPerms(p); })
      .catch((e) => setMsg({ error: errText(e), ok: "" }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const groups = useMemo(() => groupByModule(perms), [perms]);

  async function run(fn: () => Promise<UserOut>) {
    setMsg({ error: "", ok: "" });
    try {
      accept(await fn());
      setMsg({ error: "", ok: t("users.saved") });
    } catch (e) {
      setMsg({ error: errText(e), ok: "" });
    }
  }

  if (!u) return msg.error ? <Alert kind="error">{msg.error}</Alert> : <Loading />;
  const desc = (p: PermissionOut) => (i18n.language === "en" ? p.description_en : p.description_ro);

  return (
    <>
      <Link to="/admin/utilizatori" className="muted">← {t("common.back")}</Link>
      <h1 style={{ marginTop: ".6rem" }}>{u.full_name}</h1>
      <div className="card">
        <div className="chips">
          <span className={`badge ${u.status === "active" ? "ok" : "bad"}`}>{t(`users.${u.status}`)}</span>
          <span className="badge">{t("users.mfa")}: {u.mfa_enabled ? t("profile.mfaOn") : t("profile.mfaOff")}</span>
          {u.must_change_password && <span className="badge warn">{t("users.mustChange")}</span>}
        </div>
        <p className="muted small">@{u.username} · {t("users.lastLogin")}: {formatDateTime(u.last_login_at, i18n.language)}
          {u.locked_until && <> · {t("users.locked")}: {formatDateTime(u.locked_until, i18n.language)}</>}</p>
        {manage && <ProfileEditor u={u} onSave={(b) => run(() => patch<UserOut>(`/users/${u.id}`, { ...b, version: u.version }))} />}
      </div>

      <Alert kind="error">{msg.error}</Alert>
      <Alert kind="success">{msg.ok}</Alert>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>{t("users.roles")}</h2>
        {roles.map((r) => (
          <label key={r.code} className="check">
            <input type="checkbox" disabled={!manageRoles} checked={selected.includes(r.code)}
              onChange={(e) => setSelected(e.target.checked ? [...selected, r.code] : selected.filter((c) => c !== r.code))} />
            {roleLabel(r, i18n.language)}
          </label>
        ))}
        {manageRoles && (
          <div className="actions">
            <button className="btn small" onClick={() => run(() => put<UserOut>(`/users/${u.id}/roles`, { role_codes: selected }))}>
              {t("common.save")}
            </button>
          </div>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>{t("users.overrides")}</h2>
        <p className="muted small">{t("users.overridesHelp")}</p>
        {groups.map(([mod, list]) => (
          <div key={mod} className="perm-group">
            <h3>{t(`modules.${mod}`, mod)}</h3>
            {list.map((p) => (
              <div key={p.code} className="ov-row">
                <span>
                  <Icon n={u.effective_permissions.includes(p.code) ? "done" : "stop"} /> 
                  {desc(p)} <span className="muted small">({p.code})</span>
                </span>
                <select disabled={!manageRoles} value={overrides[p.code] ?? ""} aria-label={p.code}
                  onChange={(e) => {
                    const v = e.target.value as Override["effect"] | "";
                    const next = { ...overrides };
                    if (v) next[p.code] = v; else delete next[p.code];
                    setOverrides(next);
                  }}>
                  <option value="">{t("users.inherit")}</option>
                  <option value="grant">{t("users.grant")}</option>
                  <option value="deny">{t("users.deny")}</option>
                </select>
              </div>
            ))}
          </div>
        ))}
        {manageRoles && (
          <div className="actions">
            <button className="btn small" onClick={() => run(() => put<UserOut>(`/users/${u.id}/overrides`, {
              overrides: Object.entries(overrides).map(([permission, effect]) => ({ permission, effect })),
            }))}>{t("common.save")}</button>
          </div>
        )}
      </div>

      {manage && (
        <div className="card">
          <label htmlFor="tp">{t("users.tempPassword")}</label>
          <input id="tp" autoComplete="off" value={tempPwd} onChange={(e) => setTempPwd(e.target.value)} />
          <div className="actions">
            <button className="btn secondary small" disabled={!tempPwd}
              onClick={() => run(() => post<UserOut>(`/users/${u.id}/reset-password`, { temporary_password: tempPwd })).then(() => setTempPwd(""))}>
              {t("users.resetPassword")}
            </button>
            {u.status === "active" ? (
              <button className="btn danger small" disabled={u.id === me?.id}
                onClick={() => window.confirm(t("users.confirmSuspend")) && run(() => post<UserOut>(`/users/${u.id}/suspend`))}>
                {t("users.suspend")}
              </button>
            ) : (
              <button className="btn small" onClick={() => run(() => post<UserOut>(`/users/${u.id}/reactivate`))}>
                {t("users.reactivate")}
              </button>
            )}
          </div>
        </div>
      )}
    </>
  );
}

function ProfileEditor({ u, onSave }: { u: UserOut; onSave: (b: Partial<UserOut>) => void }) {
  const { t } = useTranslation();
  const [f, setF] = useState({ full_name: u.full_name, email: u.email ?? "", phone: u.phone ?? "", language: u.language });
  useEffect(() => setF({ full_name: u.full_name, email: u.email ?? "", phone: u.phone ?? "", language: u.language }), [u]);
  return (
    <>
      <label htmlFor="fn">{t("users.fullName")}</label>
      <input id="fn" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
      <label htmlFor="em">{t("users.email")}</label>
      <input id="em" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
      <label htmlFor="ph">{t("users.phone")}</label>
      <input id="ph" type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
      <label htmlFor="lg">{t("users.language")}</label>
      <select id="lg" value={f.language} onChange={(e) => setF({ ...f, language: e.target.value as "ro" | "en" })}>
        <option value="ro">Română</option>
        <option value="en">English</option>
      </select>
      <div className="actions">
        <button className="btn small" onClick={() => onSave({ ...f, email: f.email || null, phone: f.phone || null })}>
          {t("common.save")}
        </button>
      </div>
    </>
  );
}
