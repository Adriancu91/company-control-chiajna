import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { RoleOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";

export default function HomePage() {
  const { t, i18n } = useTranslation();
  const { user, can } = useAuth();
  const [roles, setRoles] = useState<RoleOut[]>([]);

  useEffect(() => {
    if (can("user.read")) get<RoleOut[]>("/roles").then(setRoles).catch(() => undefined);
  }, [can]);

  if (!user) return null;
  const roleName = (code: string) => {
    const r = roles.find((x) => x.code === code);
    return r ? (i18n.language === "en" ? r.name_en : r.name_ro) : code;
  };

  return (
    <>
      <h1>{t("home.hello", { name: user.full_name })}</h1>
      <div className="card">
        <div className="muted small">{t("home.rolesLabel")}</div>
        <div className="chips" style={{ marginTop: ".4rem" }}>
          {user.roles.map((r) => (
            <span key={r} className="badge">{roleName(r)}</span>
          ))}
        </div>
      </div>
      {(can("user.read") || can("audit.read")) && (
        <>
          <h2>{t("home.adminShortcuts")}</h2>
          <div className="list">
            {can("user.read") && <Link className="listitem" to="/admin/utilizatori">👥 {t("nav.users")}</Link>}
            {can("role.manage") && <Link className="listitem" to="/admin/roluri">🔑 {t("nav.roles")}</Link>}
            {can("audit.read") && <Link className="listitem" to="/audit">📜 {t("nav.audit")}</Link>}
          </div>
        </>
      )}
      <h2>{t("home.upcoming")}</h2>
      <div className="alert info">{t("home.phaseNote")}</div>
      <div className="list">
        {(["transports", "cargo", "security", "dashboard"] as const).map((m) => (
          <div key={m} className="listitem row">
            <span>{t(`home.modules.${m}`)}</span>
            <span className="badge warn">⏳</span>
          </div>
        ))}
      </div>
    </>
  );
}
