import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import catalog from "./catalog.json";
import { DEMO_USERS } from "./users";

/** Visible on every screen of the GitHub Pages preview, so it is never mistaken for the real app. */
export function DemoBanner({ switcher = false }: { switcher?: boolean }) {
  const { t, i18n } = useTranslation();
  const [current, setCurrent] = useState<string | null>(null);
  useEffect(() => {
    if (switcher) void import("./server").then((m) => setCurrent(m.demoCurrentUsername()));
  }, [switcher]);
  const roleName = (code: string) => {
    const r = catalog.roles.find((x) => x.code === code);
    return r ? (i18n.language === "en" ? r.name_en : r.name_ro) : code;
  };
  return (
    <div className="banner demo">
      {t("demo.banner")}
      {switcher && current && (
        <label className="demo-switch">
          {t("demo.switch")}{" "}
          <select value={current} onChange={async (e) => {
            const next = e.target.value; // read now: React resets a controlled select before the await ends
            setCurrent(next);
            const m = await import("./server");
            m.demoSwitch(next);
            location.reload();
          }}>
            {DEMO_USERS.map(([u, name, role]) => <option key={u} value={u}>{roleName(role)} · {name.split(" ")[0]}</option>)}
          </select>
        </label>
      )}
    </div>
  );
}

export function DemoLogin({ onPick }: { onPick: (username: string) => void }) {
  const { t, i18n } = useTranslation();
  const roleName = (code: string) => {
    const r = catalog.roles.find((x) => x.code === code);
    return r ? (i18n.language === "en" ? r.name_en : r.name_ro) : code;
  };
  return (
    <div className="login-card demo-pick">
      <h2>{t("demo.pickTitle")}</h2>
      <p className="muted small">{t("demo.pickHelp")}</p>
      <div className="list">
        {DEMO_USERS.map(([u, name, role]) => (
          <button type="button" key={u} className="listitem demo-user" onClick={() => onPick(u)}>
            <strong>{roleName(role)}</strong>
            <span className="muted small">{name} · {u}</span>
          </button>
        ))}
      </div>
      <button type="button" className="btn secondary small block" onClick={async () => {
        const { resetDemo } = await import("./server");
        resetDemo();
        location.reload();
      }}>{t("demo.reset")}</button>
    </div>
  );
}
