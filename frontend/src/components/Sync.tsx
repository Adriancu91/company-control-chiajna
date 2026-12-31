import { useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { discard, getOps, retry, subscribe } from "../offline/queue";
import { formatDateTime } from "./ui";
import { Icon } from "./Icon";

export function useQueue() {
  return useSyncExternalStore(subscribe, getOps, getOps);
}

/** W8: global indicator in the top bar. */
export function SyncBadge() {
  const { t } = useTranslation();
  const ops = useQueue();
  if (ops.length === 0) return null;
  const conflicts = ops.filter((o) => o.state === "conflict").length;
  return (
    <Link to="/sincronizare" className={`sync-badge ${conflicts ? "bad" : ""}`}>
      <Icon n={conflicts ? "alert" : "sync"} /> {conflicts ? t("sync.conflicts", { n: conflicts }) : t("sync.pending", { n: ops.length })}
    </Link>
  );
}

export function SyncPage() {
  const { t, i18n } = useTranslation();
  const ops = useQueue();
  return (
    <>
      <h1>{t("sync.title")}</h1>
      <p className="muted">{t("sync.help")}</p>
      {ops.length === 0 && <div className="alert success">{t("sync.allSent")}</div>}
      <div className="list">
        {ops.map((o) => (
          <div key={o.id} className="listitem">
            <div className="row">
              <strong>{o.label}</strong>
              <span className={`badge ${o.state === "conflict" ? "bad" : "warn"}`}>
                {o.state === "conflict" ? t("sync.conflict") : t("sync.waiting")}
              </span>
            </div>
            <div className="muted small">
              {formatDateTime(o.createdAt, i18n.language)} · {t("sync.attempts", { n: o.attempts })}
              {o.error && ` · ${i18n.exists(`errors.${o.error}`) ? t(`errors.${o.error}`) : o.error}`}
            </div>
            <div className="actions">
              <button className="btn small" onClick={() => void retry(o.id)}>{t("common.retry")}</button>
              {o.state === "conflict" && (
                <button className="btn small danger" onClick={() => {
                  if (window.confirm(t("sync.discardConfirm"))) void discard(o.id);
                }}>{t("sync.discard")}</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
