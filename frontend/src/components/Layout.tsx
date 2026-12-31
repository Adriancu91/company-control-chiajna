import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { DemoBanner } from "../demo/DemoUi";
import { HeadProvider, useCurrentHead } from "./Head";
import { Icon, type IconName } from "./Icon";
import { SyncBadge } from "./Sync";
import { useOnline } from "./ui";

const DEMO = import.meta.env.VITE_DEMO === "1";
export const isAdmin = (can: (p: string) => boolean) =>
  ["user.read", "role.manage", "audit.read", "nomenclature.manage", "settings.manage"].some(can);
const GUARD_PERMS = ["visitor.register", "visitor.read", "removal.request", "removal.read", "shift.read", "shift.start_end", "security_log.write"];

export default function Layout() {
  return <HeadProvider><Shell /></HeadProvider>;
}

function Shell() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const online = useOnline();
  const unread = useUnread();
  const head = useCurrentHead();
  const mod = moduleOf(useLocation().pathname);
  const count = unread > 0 && <span className="count">{unread > 99 ? "99+" : unread}</span>;

  // The five places used every day. Someone who may not open one of them gets the next one that is theirs.
  const items = ([
    { to: "/", label: t("nav.home"), icon: "home", show: true },
    can("visitor.register") || can("visitor.read")
      ? { to: "/poarta", label: t("home.qa.gate"), icon: "gate", show: true }
      : { to: "/paza", label: t("nav.security"), icon: "gate", show: GUARD_PERMS.some(can) },
    { to: "/stoc", label: t("home.qa.stock"), icon: "stock", show: can("stock.read") || can("stock.manage") },
    { to: "/transporturi", label: t("nav.transports"), icon: "truck", show: can("transport.read") },
    { to: "/notificari", label: t("ntf.title"), icon: "bell", show: !DEMO },
    { to: "/preturi", label: t("nav.prices"), icon: "tag", show: can("price.read") },
    { to: "/incidente", label: t("nav.incidents"), icon: "alert", show: can("incident.read") || can("incident.report") },
  ] satisfies { to: string; label: string; icon: IconName; show: boolean }[]).filter((i) => i.show).slice(0, 5);

  return (
    <>
      <div className="art" aria-hidden />
      <header className="topbar">
        <Link to="/" className="logo" aria-label={t("nav.home")}><Icon n="gate" /></Link>
        <div className="brand">
          <span>{head?.title ?? t("app.name")}</span>
          <small>{head?.sub ?? t("app.tagline")}</small>
        </div>
        <SyncBadge />
        <span className={`live-pill ${online ? "" : "off"}`} aria-live="polite" title={online ? t("common.online") : t("common.offline")}>
          <span className="dot" />{online ? t("common.live") : t("common.offline")}
        </span>
        {!DEMO && <Link to="/notificari" className="me bell" aria-label={t("ntf.title")}><Icon n="bell" />{count}</Link>}
        <UserMenu />
      </header>
      {DEMO && <DemoBanner switcher />}
      {!online && <div className="banner">{t("net.offline")}</div>}
      <main data-mod={mod}>
        <Outlet />
      </main>
      <nav className="bottomnav" aria-label="main">
        {items.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.to === "/"} data-mod={moduleOf(i.to)} aria-label={i.label} title={i.label}>
            <Icon n={i.icon} />{i.to === "/notificari" && unread > 0 && <span className="pip" />}
          </NavLink>
        ))}
      </nav>
    </>
  );
}

/** Search, administration and the profile: needed now and then, so they sit behind the person's initials. */
function UserMenu() {
  const { t } = useTranslation();
  const { user, can } = useAuth();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => { if (!(e instanceof KeyboardEvent) ? !box.current?.contains(e.target as Node) : e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close); };
  }, [open]);
  const links = ([
    { to: "/cautare", label: t("search.title"), icon: "search", show: !DEMO },
    { to: "/admin", label: t("nav.admin"), icon: "settings", show: isAdmin(can) },
    { to: "/profil", label: t("nav.profile"), icon: "user", show: true },
  ] satisfies { to: string; label: string; icon: IconName; show: boolean }[]).filter((x) => x.show);
  return (
    <div className="usermenu" ref={box}>
      <button type="button" className="avatar" aria-label={t("nav.menu")} aria-expanded={open} onClick={() => setOpen(!open)}>{initials(user?.full_name ?? "")}</button>
      {open && <div className="menu">
        {links.map((x) => <Link key={x.to} to={x.to} onClick={() => setOpen(false)}><Icon n={x.icon} />{x.label}</Link>)}
      </div>}
    </div>
  );
}

export function initials(name: string) {
  const w = name.replace(/\(.*?\)/g, "").trim().split(/[\s-]+/).filter(Boolean);
  return ((w[0]?.[0] ?? "?") + (w.length > 1 ? w[w.length - 1][0] : "")).toUpperCase();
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
