import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { TransportSummary } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Alert, Loading, formatDateTime, useErrorText, Empty } from "../components/ui";
import { statusClass } from "./transportUtil";
import { Icon } from "../components/Icon";

export const ACTIVE_STATUSES =
  "draft,pending_documentation,pending_price_approval,pending_seal_verification,pending_departure_approval,approved_for_departure,in_transit,arrived,reception_verification,incident_reported";
const FILTERS: Record<string, string> = {
  active: ACTIVE_STATUSES,
  done: "completed",
  cancelled: "cancelled",
  all: "",
};

export function TransportCard({ t: x }: { t: TransportSummary }) {
  const { t, i18n } = useTranslation();
  return (
    <Link to={`/transporturi/${x.id}`} className="listitem">
      <div className="row">
        <strong>{x.code}</strong>
        <span className={`badge ${statusClass(x.status)}`}>{t(`tr.status.${x.status}`)}</span>
      </div>
      <div className="small">{x.partner ?? "—"}{x.destination ? ` · ${x.destination}` : ""}</div>
      <div className="muted small">
        {formatDateTime(x.scheduled_at, i18n.language)} · {x.truck ?? "—"}{x.trailer ? ` / ${x.trailer}` : ""}
        {x.driver ? ` · ${x.driver.name}` : ""}
      </div>
      {x.open_incidents > 0 && <div className="badge bad" style={{ marginTop: ".3rem" }}><Icon n="alert" /> {t("tr.openIncidents", { n: x.open_incidents })}</div>}
    </Link>
  );
}

export default function TransportsPage() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const errText = useErrorText();
  const [filter, setFilter] = useState("active");
  const [q, setQ] = useState("");
  const [items, setItems] = useState<TransportSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const qs = new URLSearchParams();
    if (FILTERS[filter]) qs.set("status", FILTERS[filter]);
    if (q) qs.set("q", q);
    const h = setTimeout(() => {
      get<TransportSummary[]>(`/transports?${qs}`).then(setItems).catch((e) => setError(errText(e)));
    }, 200);
    return () => clearTimeout(h);
  }, [filter, q]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <div className="row">
        <h1>{t("tr.title")}</h1>
        {can("transport.create") && <Link className="btn small" to="/transporturi/nou">+ {t("tr.new")}</Link>}
      </div>
      <div className="chips">
        {Object.keys(FILTERS).map((f) => (
          <button key={f} className={`chip ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>{t(`tr.filter.${f}`)}</button>
        ))}
      </div>
      <input style={{ marginTop: ".6rem" }} placeholder={t("tr.search")} value={q} onChange={(e) => setQ(e.target.value)} />
      <Alert kind="error">{error}</Alert>
      {!items ? <Loading /> : items.length === 0 ? <Empty icon="truck" text={t("tr.empty")} hint={can("transport.create") ? t("empty.transportsHint") : undefined} /> : (
        <div className="list" style={{ marginTop: ".8rem" }}>
          {items.map((x) => <TransportCard key={x.id} t={x} />)}
        </div>
      )}
    </>
  );
}
