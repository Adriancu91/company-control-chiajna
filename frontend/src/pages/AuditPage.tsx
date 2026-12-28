import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { get } from "../api/client";
import type { AuditOut, AuditPage as Page } from "../api/types";
import { Alert, Loading, formatDateTime, useErrorText } from "../components/ui";

export default function AuditPage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [items, setItems] = useState<AuditOut[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [action, setAction] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [chain, setChain] = useState<{ ok: boolean; first_broken_id: number | null } | null>(null);
  const [error, setError] = useState("");

  const load = async (before?: number) => {
    const qs = new URLSearchParams({ limit: "50" });
    if (action) qs.set("action", action);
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
  }, [action]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <h1>{t("audit.title")}</h1>
      <div className="row" style={{ alignItems: "stretch" }}>
        <input placeholder={t("audit.filterAction")} value={action} onChange={(e) => setAction(e.target.value)} />
        <button className="btn secondary small" onClick={() => get<typeof chain>("/audit/verify").then(setChain).catch((e) => setError(errText(e)))}>
          {t("audit.verify")}
        </button>
      </div>
      {chain && (
        <Alert kind={chain.ok ? "success" : "error"}>
          {chain.ok ? t("audit.chainOk") : t("audit.chainBroken", { id: chain.first_broken_id })}
        </Alert>
      )}
      <Alert kind="error">{error}</Alert>
      {!items ? <Loading /> : (
        <div className="list" style={{ marginTop: ".8rem" }}>
          {items.map((e) => (
            <div key={e.id} className="listitem audit-item" onClick={() => setOpen(open === e.id ? null : e.id)}>
              <div className="row">
                <strong>{e.action}</strong>
                {e.via === "claude" && <span className="badge">{t("audit.viaClaude")}</span>}
                <span className="muted small">#{e.id}</span>
              </div>
              <div className="muted small">
                {formatDateTime(e.occurred_at, i18n.language)} · {e.actor_name ?? t("audit.system")}
                {e.actor_roles.length > 0 && ` (${e.actor_roles.join(", ")})`} · {e.entity_type}
              </div>
              {open === e.id && (
                <>
                  {e.before && (<><div className="small"><b>{t("audit.before")}</b></div><pre>{JSON.stringify(e.before, null, 2)}</pre></>)}
                  {e.after && (<><div className="small"><b>{t("audit.after")}</b></div><pre>{JSON.stringify(e.after, null, 2)}</pre></>)}
                  <div className="muted small">IP {e.ip ?? "—"} · req {e.request_id ?? "—"} · {e.entity_id ?? ""}</div>
                </>
              )}
            </div>
          ))}
          {next && <button className="btn secondary" onClick={() => void load(next)}>{t("audit.loadMore")}</button>}
        </div>
      )}
    </>
  );
}
