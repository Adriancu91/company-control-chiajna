import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { get } from "../api/client";
import type { AuditOut, AuditPage as Page } from "../api/types";
import { Alert, Empty, Loading, formatDateTime, useErrorText } from "../components/ui";
import { Icon } from "../components/Icon";

/** Everyone works without waiting for approvals; this is where management sees what happened. */
const AREAS = [
  { key: "", icon: "list", mod: "admin" },
  { key: "gate", icon: "gate", mod: "gate" },
  { key: "reception", icon: "scale", mod: "reception" },
  { key: "treatment", icon: "wrench", mod: "treatment" },
  { key: "stock", icon: "stock", mod: "stock" },
  { key: "transport", icon: "truck", mod: "transport" },
  { key: "price", icon: "tag", mod: "price" },
  { key: "incident", icon: "alert", mod: "incident" },
  { key: "accounts", icon: "user", mod: "admin" },
] as const;

const isAuto = (e: AuditOut) =>
  e.after?.auto === true || (typeof e.after?.reason === "string" && e.after.reason.startsWith("automat")) || (typeof e.after?.comment === "string" && e.after.comment.startsWith("automat"));

export default function AuditPage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [items, setItems] = useState<AuditOut[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [area, setArea] = useState("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [chain, setChain] = useState<{ ok: boolean; first_broken_id: number | null } | null>(null);
  const [error, setError] = useState("");

  const load = async (before?: number) => {
    const qs = new URLSearchParams({ limit: "50" });
    if (area) qs.set("area", area);
    const q = search.trim();
    if (q) qs.set(/^[A-Z]{2,4}-\d{4}-\d+$/i.test(q) ? "code" : "action", q);
    if (before) qs.set("before_id", String(before));
    try {
      const page = await get<Page>(`/audit?${qs}`);
      setItems((prev) => (before && prev ? [...prev, ...page.items] : page.items));
      setNext(page.next_before_id);
    } catch (e) {
      setError(errText(e));
    }
  };

  useEffect(() => {
    const h = setTimeout(() => void load(), 250);
    return () => clearTimeout(h);
  }, [area, search]); // eslint-disable-line react-hooks/exhaustive-deps

  const what = (e: AuditOut) => {
    const status = typeof e.after?.status === "string" ? e.after.status : "";
    const text = t(`audit.act.${e.action.replace(/\./g, "_")}`, { defaultValue: "", status: status ? t(`tr.status.${status}`, { defaultValue: status }) : "" });
    return text || e.action;
  };
  const day = (iso: string) => new Date(iso).toLocaleDateString(i18n.language === "en" ? "en-GB" : "ro-RO", { weekday: "long", day: "numeric", month: "long" });

  return (
    <>
      <h1 data-mod="admin">{t("audit.title")}</h1>
      <p className="muted small">{t("audit.help")}</p>
      <div className="chips">
        {AREAS.map((a) => (
          <button key={a.key} type="button" data-mod={a.mod} className={`chip ${area === a.key ? "on" : ""}`} onClick={() => setArea(a.key)}>
            <span aria-hidden><Icon n={a.icon} /></span> {t(`audit.area.${a.key || "all"}`)}
          </button>
        ))}
      </div>
      <input placeholder={t("audit.search")} value={search} onChange={(e) => setSearch(e.target.value)} />
      <Alert kind="error">{error}</Alert>
      {!items ? <Loading /> : items.length === 0 ? <Empty icon="list" text={t("audit.none")} /> : (
        <div className="list" style={{ marginTop: ".8rem" }}>
          {items.map((e, i) => (
            <div key={e.id}>
              {(i === 0 || day(items[i - 1].occurred_at) !== day(e.occurred_at)) && <h2 className="audit-day">{day(e.occurred_at)}</h2>}
              <div className="listitem audit-item" onClick={() => setOpen(open === e.id ? null : e.id)}>
                <div className="row">
                  <span><strong>{e.actor_name ?? t("audit.system")}</strong> · {what(e)} {e.operation_code && <span className="badge">{e.operation_code}</span>}</span>
                  <span className="muted small">{new Date(e.occurred_at).toLocaleTimeString(i18n.language === "en" ? "en-GB" : "ro-RO", { hour: "2-digit", minute: "2-digit" })}</span>
                </div>
                <div className="small">
                  {isAuto(e) && <span className="badge warn"><Icon n="bolt" /> {t("audit.auto")}</span>}
                  {e.via === "claude" && <span className="badge">{t("audit.viaClaude")}</span>}
                </div>
                {open === e.id && (
                  <>
                    <div className="muted small">{formatDateTime(e.occurred_at, i18n.language)}{e.actor_roles.length > 0 && ` · ${e.actor_roles.join(", ")}`} · {e.action}</div>
                    {e.before && (<><div className="small"><b>{t("audit.before")}</b></div><pre>{JSON.stringify(e.before, null, 2)}</pre></>)}
                    {e.after && (<><div className="small"><b>{t("audit.after")}</b></div><pre>{JSON.stringify(e.after, null, 2)}</pre></>)}
                    <div className="muted small">IP {e.ip ?? "—"} · #{e.id}</div>
                  </>
                )}
              </div>
            </div>
          ))}
          {next && <button className="btn secondary" onClick={() => void load(next)}>{t("audit.loadMore")}</button>}
        </div>
      )}
      <div className="actions">
        <button className="btn secondary small" onClick={() => get<typeof chain>("/audit/verify").then(setChain).catch((e) => setError(errText(e)))}>
          <Icon n="lock" /> {t("audit.verify")}
        </button>
      </div>
      {chain && (
        <Alert kind={chain.ok ? "success" : "error"}>
          {chain.ok ? t("audit.chainOk") : t("audit.chainBroken", { id: chain.first_broken_id })}
        </Alert>
      )}
    </>
  );
}
