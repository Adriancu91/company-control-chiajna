import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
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
  const mod = moduleOf(useLocation().pathname);

  const admin = can("user.read") || can("role.manage") || can("audit.read") || can("nomenclature.manage") || can("settings.manage");
  const items = [
    { to: "/", label: t("nav.home"), icon: "⌂", show: true },
    { to: "/amplasament", label: t("nav.site"), icon: "🏭", show: can("site.read") || can("stock.read") },
    { to: "/transporturi", label: t("nav.transports"), icon: "🚚", show: can("transport.read") },
    { to: "/preturi", label: t("nav.prices"), icon: "🏷", show: can("price.read") },
    { to: "/paza", label: t("nav.security"), icon: "🛡", show: ["visitor.register", "visitor.read", "removal.request", "removal.read", "shift.read", "shift.start_end", "security_log.write"].some(can) },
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
      <main data-mod={mod}>
        <Outlet />
      </main>
      <nav className="bottomnav" aria-label="main">
        {items.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.to === "/"} data-mod={moduleOf(i.to)}>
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

/** Each part of the app has its own colour (see --mod in app.css), so people know where they are. */
export function moduleOf(path: string): string {
  const first = path.split("/")[1] ?? "";
  const map: Record<string, string> = {
    "": "home", amplasament: "site", panou: "site", jurnal: "site", atentionari: "site", ziua: "site",
    receptii: "reception", stoc: "stock", tratare: "treatment", transporturi: "transport", preturi: "price",
    paza: "gate", poarta: "gate", iesiri: "gate", ture: "gate", incidente: "incident",
    cautare: "home", notificari: "home", admin: "admin", audit: "admin", profil: "admin", sincronizare: "admin",
  };
  return map[first] ?? "home";
}
