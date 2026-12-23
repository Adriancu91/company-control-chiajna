import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";
import { get, patch, post } from "../api/client";
import type { TransportDetail, TransportOptions } from "../api/types";
import { Alert, Loading, useErrorText } from "../components/ui";
import { toLocalInput } from "./transportUtil";

type Form = {
  scheduled_at: string; transport_type: string; partner_id: string; destination_location_id: string;
  truck_vehicle_id: string; trailer_vehicle_id: string; driver_user_id: string; responsible_user_id: string;
  delivery_rep_user_id: string; notes: string; carrier_partner_id: string; recovery_operation: string;
};

const empty: Form = {
  scheduled_at: toLocalInput(null), transport_type: "", partner_id: "", destination_location_id: "",
  truck_vehicle_id: "", trailer_vehicle_id: "", driver_user_id: "", responsible_user_id: "",
  delivery_rep_user_id: "", notes: "", carrier_partner_id: "", recovery_operation: "",
};

export default function TransportFormPage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const nav = useNavigate();
  const errText = useErrorText();
  const [opts, setOpts] = useState<TransportOptions | null>(null);
  const [form, setForm] = useState<Form>(empty);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    get<TransportOptions>("/transport-options").then(setOpts).catch((e) => setError(errText(e)));
    if (id) {
      get<TransportDetail>(`/transports/${id}`).then((x) => {
        setVersion(x.version);
        setForm({
          scheduled_at: toLocalInput(x.scheduled_at), transport_type: x.transport_type ?? "",
          partner_id: x.partner_id ?? "", destination_location_id: x.destination_location_id ?? "",
          truck_vehicle_id: x.truck_vehicle_id ?? "", trailer_vehicle_id: x.trailer_vehicle_id ?? "",
          driver_user_id: x.driver?.id ?? "", responsible_user_id: x.responsible?.id ?? "",
          delivery_rep_user_id: x.delivery_rep?.id ?? "", notes: x.notes ?? "",
          carrier_partner_id: x.carrier_partner_id ?? "", recovery_operation: x.recovery_operation ?? "",
        });
      }).catch((e) => setError(errText(e)));
    }
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!opts) return error ? <Alert kind="error">{error}</Alert> : <Loading />;
  const set = (k: keyof Form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value, ...(k === "partner_id" ? { destination_location_id: "" } : {}) }));
  const partner = opts.partners.find((p) => p.id === form.partner_id);
  const destination = partner?.locations.find((l) => l.id === form.destination_location_id);
  const nul = (v: string) => v || null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = {
      scheduled_at: new Date(form.scheduled_at).toISOString(),
      transport_type: nul(form.transport_type), partner_id: nul(form.partner_id),
      destination_location_id: nul(form.destination_location_id), truck_vehicle_id: nul(form.truck_vehicle_id),
      trailer_vehicle_id: nul(form.trailer_vehicle_id), driver_user_id: nul(form.driver_user_id),
      responsible_user_id: nul(form.responsible_user_id), delivery_rep_user_id: nul(form.delivery_rep_user_id),
      notes: nul(form.notes), carrier_partner_id: nul(form.carrier_partner_id),
      recovery_operation: nul(form.recovery_operation.trim().toUpperCase()),
    };
    try {
      const x = id
        ? await patch<TransportDetail>(`/transports/${id}`, { ...body, version })
        : await post<TransportDetail>("/transports", body);
      nav(`/transporturi/${x.id}`, { replace: true });
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  }

  const sel = (k: keyof Form, items: { id: string; label: string }[], required = false) => (
    <select id={k} value={form[k]} onChange={set(k)} required={required}>
      <option value="">—</option>
      {items.map((i) => <option key={i.id} value={i.id}>{i.label}</option>)}
    </select>
  );
  const vehicles = (kind: string) => opts.vehicles.filter((v) => v.kind === kind || (kind === "truck" && v.kind === "van"))
    .map((v) => ({ id: v.id, label: v.registration }));
  const people = (list: { id: string; full_name: string }[]) => list.map((p) => ({ id: p.id, label: p.full_name }));

  return (
    <form className="card" onSubmit={submit}>
      <h1>{id ? t("tr.edit") : t("tr.new")}</h1>
      <p className="muted small">{t("tr.formHelp")}</p>
      <label htmlFor="scheduled_at">{t("tr.f.scheduled_at")}</label>
      <input id="scheduled_at" type="datetime-local" value={form.scheduled_at} onChange={set("scheduled_at")} required />
      <label htmlFor="partner_id">{t("tr.f.partner")}</label>
      {sel("partner_id", opts.partners.map((p) => ({ id: p.id, label: p.name })))}
      <label htmlFor="destination_location_id">{t("tr.f.destination")}</label>
      {sel("destination_location_id", (partner?.locations ?? []).map((l) => ({ id: l.id, label: l.address ? `${l.name} – ${l.address}` : l.name })))}
      <label htmlFor="truck_vehicle_id">{t("tr.f.truck")}</label>
      {sel("truck_vehicle_id", vehicles("truck"))}
      <label htmlFor="trailer_vehicle_id">{t("tr.f.trailer")}</label>
      {sel("trailer_vehicle_id", vehicles("trailer"))}
      <label htmlFor="driver_user_id">{t("tr.f.driver")}</label>
      {sel("driver_user_id", people(opts.drivers))}
      <label htmlFor="responsible_user_id">{t("tr.f.responsible")}</label>
      {sel("responsible_user_id", people(opts.responsibles))}
      <label htmlFor="delivery_rep_user_id">{t("tr.f.delivery_rep")}</label>
      {sel("delivery_rep_user_id", people(opts.delivery_reps))}
      <label htmlFor="carrier_partner_id">{t("tr.f.carrier")}</label>
      <select id="carrier_partner_id" value={form.carrier_partner_id} onChange={set("carrier_partner_id")}>
        <option value="">{t("tr.f.ownFleet")}</option>
        {opts.partners.filter((p) => p.type === "carrier" || p.id === form.carrier_partner_id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
      <label htmlFor="recovery_operation">{t("tr.f.recovery")}</label>
      <input id="recovery_operation" value={form.recovery_operation} onChange={set("recovery_operation")} placeholder={destination?.recovery_operation ?? "R4"} maxLength={8} />
      <p className="muted small">{t("tr.f.recoveryHelp")}</p>
      <label htmlFor="transport_type">{t("tr.f.type")}</label>
      <input id="transport_type" value={form.transport_type} onChange={set("transport_type")} placeholder={t("tr.f.typeHint")} />
      <label htmlFor="notes">{t("tr.f.notes")}</label>
      <textarea id="notes" rows={3} value={form.notes} onChange={set("notes")} />
      <Alert kind="error">{error}</Alert>
      <div className="actions">
        <button className="btn" disabled={busy}>{id ? t("common.save") : t("tr.saveDraft")}</button>
        <button type="button" className="btn secondary" onClick={() => nav(-1)}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
