import { NavLink, Outlet } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import { DemoBanner } from "../demo/DemoUi";
import { useOnline } from "./ui";

export default function Layout() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const online = useOnline();

  const items = [
    { to: "/", label: t("nav.home"), icon: "⌂", show: true },
    { to: "/admin/utilizatori", label: t("nav.users"), icon: "👥", show: can("user.read") },
    { to: "/admin/roluri", label: t("nav.roles"), icon: "🔑", show: can("role.manage") },
    { to: "/audit", label: t("nav.audit"), icon: "📜", show: can("audit.read") },
    { to: "/profil", label: t("nav.profile"), icon: "👤", show: true },
  ].filter((i) => i.show);

  return (
    <>
      <header className="topbar">
        <div className="brand">
          {t("app.name")}
          <small>{t("app.site")}</small>
        </div>
        <span className="net" aria-live="polite">
          <span className={`dot ${online ? "" : "off"}`} />
          {online ? t("common.online") : t("common.offline")}
        </span>
      </header>
      {import.meta.env.VITE_DEMO === "1" && <DemoBanner />}
      {!online && <div className="banner">{t("net.offline")}</div>}
      <main>
        <Outlet />
      </main>
      <nav className="bottomnav" aria-label="main">
        {items.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.to === "/"}>
            <span className="ic" aria-hidden>
              {i.icon}
            </span>
            {i.label}
          </NavLink>
        ))}
      </nav>
    </>
  );
}
