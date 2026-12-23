import { Link, NavLink, Outlet } from "react-router-dom";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { DemoBanner } from "../demo/DemoUi";
import { SyncBadge } from "./Sync";
import { useOnline } from "./ui";

export default function Layout() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const online = useOnline();
  const unread = useUnread();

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
        {import.meta.env.VITE_DEMO !== "1" && (
          <Link to="/notificari" className="me bell" aria-label={t("ntf.title")} title={t("ntf.title")}>
            🔔{unread > 0 && <span className="count">{unread > 99 ? "99+" : unread}</span>}
          </Link>
        )}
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

/** Unread notifications, refreshed every 30 s and whenever the app comes back to the screen. */
function useUnread() {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (import.meta.env.VITE_DEMO === "1") return;
    let alive = true;
    const load = () => { get<{ unread: number }>("/notifications/unread").then((r) => alive && setN(r.unread)).catch(() => undefined); };
    load();
    const timer = window.setInterval(load, 30000);
    const onShow = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", onShow);
    window.addEventListener("ccc:notifications", load);
    return () => { alive = false; window.clearInterval(timer); document.removeEventListener("visibilitychange", onShow); window.removeEventListener("ccc:notifications", load); };
  }, []);
  return n;
}
