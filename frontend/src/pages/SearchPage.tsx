import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Alert, formatDateTime, useErrorText } from "../components/ui";
import { statusClass } from "./transportUtil";
import { Icon, type IconName } from "../components/Icon";

interface Hit {
  kind: "visit" | "reception" | "transport" | "lot" | "incident" | "removal" | "partner";
  id: string; code: string; title: string; detail: string | null; status: string | null;
  at: string | null; end_at: string | null;
}
interface SearchOut { q: string; plate: boolean; hits: Hit[] }

const ICON: Record<Hit["kind"], IconName> = { visit: "gate", reception: "scale", transport: "truck", lot: "stock", incident: "alert", removal: "out", partner: "building" };
const STATUS_KEY: Record<Hit["kind"], string> = {
  visit: "search.visit", reception: "site.rstatus", transport: "tr.status", lot: "site.lstatus",
  incident: "inc.status", removal: "rem.status", partner: "nom.ptype",
};

/** One box for everything on the work point: a plate shows its whole history, newest first. */
export default function SearchPage() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [res, setRes] = useState<SearchOut | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    const text = q.trim();
    if (text.length < 2) { setRes(null); return; }
    const timer = window.setTimeout(() => {
      setBusy(true); setError("");
      setParams({ q: text }, { replace: true });
      get<SearchOut>(`/search?q=${encodeURIComponent(text)}`).then(setRes).catch((e) => setError(errText(e))).finally(() => setBusy(false));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const link = (h: Hit): string | null => {
    switch (h.kind) {
      case "reception": return `/receptii/${h.id}`;
      case "transport": return `/transporturi/${h.id}`;
      case "lot": return `/stoc/${h.id}`;
      case "incident": return `/incidente/${h.id}`;
      case "removal": return `/iesiri/${h.id}`;
      case "partner": return can("nomenclature.manage") ? "/admin/nomenclatoare" : null;
      default: return null;
    }
  };
  const tone = (h: Hit) => (h.kind === "transport" && h.status ? statusClass(h.status)
    : h.status === "inside" || h.status === "open" || h.status === "blocked" || h.status === "in_treatment" ? "warn" : "");
  const body = (h: Hit) => (
    <>
      <div className="row-between">
        <strong><Icon n={ICON[h.kind]} /> {h.title}</strong>
        {h.status && <span className={`badge ${tone(h)}`}>{t(`${STATUS_KEY[h.kind]}.${h.status}`, { defaultValue: h.status })}</span>}
      </div>
      <div className="muted small">
        {t(`search.kind.${h.kind}`)}{h.code ? ` · ${h.code}` : ""}{h.detail ? ` · ${h.detail}` : ""}
      </div>
      {h.at && (
        <div className="small">
          {h.kind === "visit" ? `${t("search.in")} ${formatDateTime(h.at, i18n.language)}${h.end_at ? ` · ${t("search.out")} ${formatDateTime(h.end_at, i18n.language)}` : ""}` : formatDateTime(h.at, i18n.language)}
        </div>
      )}
    </>
  );
  return (
    <>
      <h1><Icon n="search" /> {t("search.title")}</h1>
      <input ref={input} type="search" aria-label={t("search.title")} placeholder={t("search.placeholder")} value={q}
        onChange={(e) => setQ(e.target.value)} autoCapitalize="characters" enterKeyHint="search" />
      <p className="muted small">{t("search.help")}</p>
      <Alert kind="error">{error}</Alert>
      {busy && !res && <p className="muted">…</p>}
      {res && (
        <>
          {res.plate && res.hits.length > 0 && <p className="small"><strong>{t("search.plateHistory", { plate: res.q.toUpperCase() })}</strong></p>}
          {res.hits.length === 0 && <p className="muted">{t("search.none")}</p>}
          <div className="list">
            {res.hits.map((h) => {
              const to = link(h);
              return to
                ? <Link key={`${h.kind}-${h.id}`} className="listitem" to={to}>{body(h)}</Link>
                : <div key={`${h.kind}-${h.id}`} className="listitem">{body(h)}</div>;
            })}
          </div>
        </>
      )}
    </>
  );
}
