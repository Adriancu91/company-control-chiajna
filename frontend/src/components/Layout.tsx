import { Link, NavLink, Outlet } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import { DemoBanner } from "../demo/DemoUi";
import { SyncBadge } from "./Sync";
import { useOnline } from "./ui";

export default function Layout() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const online = useOnline();

  const admin = can("user.read") || can("role.manage") || can("audit.read") || can("nomenclature.manage") || can("settings.manage");
  const items = [
    { to: "/", label: t("nav.home"), icon: "⌂", show: true },
    { to: "/amplasament", label: t("nav.site"), icon: "🏭", show: can("site.read") || can("stock.read") },
    { to: "/transporturi", label: t("nav.transports"), icon: "🚚", show: can("transport.read") },
    { to: "/preturi", label: t("nav.prices"), icon: "🏷", show: can("price.read") },
    { to: "/paza", label: t("nav.security"), icon: "🛡", show: true },
    { to: "/incidente", label: t("nav.incidents"), icon: "⚠", show: can("incident.read") || can("incident.report") },
  ].filter((i) => i.show);

  return (
    <>
      <header className="topbar">
        <div className="brand">
          {t("app.name")}
          <small>{t("app.site")}</small>
        </div>
        <SyncBadge />
        <span className="net" aria-live="polite">
          <span className={`dot ${online ? "" : "off"}`} />
          {online ? t("common.online") : t("common.offline")}
        </span>
        {import.meta.env.VITE_DEMO !== "1" && <Link to="/cautare" className="me" aria-label={t("search.title")} title={t("search.title")}>🔍</Link>}
        {admin && <Link to="/admin" className="me" aria-label={t("nav.admin")} title={t("nav.admin")}>⚙</Link>}
        <Link to="/profil" className="me" aria-label={t("nav.profile")} title={t("nav.profile")}>👤</Link>
      </header>
      {import.meta.env.VITE_DEMO === "1" && <DemoBanner switcher />}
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
            <span className="lbl">{i.label}</span>
          </NavLink>
        ))}
      </nav>
    </>
  );
}
