import type { TransportDetail, TransportStatus } from "../api/types";

export const ORDER: TransportStatus[] = [
  "draft",
  "pending_documentation",
  "pending_price_approval",
  "pending_seal_verification",
  "pending_departure_approval",
  "approved_for_departure",
  "in_transit",
  "arrived",
  "reception_verification",
  "completed",
];

export type StepState = "done" | "current" | "todo" | "bad" | "off";

/** W3: the visible steps of a transport and where it is now. */
export function steps(t: TransportDetail): { key: string; state: StepState; extra?: string }[] {
  const idx = t.status === "incident_reported" ? ORDER.indexOf("reception_verification") : ORDER.indexOf(t.status);
  const at = (from: TransportStatus, to: TransportStatus): StepState => {
    if (t.status === "cancelled") return "off";
    const a = ORDER.indexOf(from), b = ORDER.indexOf(to);
    if (idx >= b) return "done";
    if (idx >= a) return "current";
    return "todo";
  };
  const seal = t.seals.find((s) => ["installed", "verified_origin", "verified_destination"].includes(s.status)) ?? t.seals[t.seals.length - 1];
  const dest = t.status === "incident_reported" ? "bad" : at("arrived", "completed");
  return [
    { key: "data", state: at("draft", "pending_documentation") },
    { key: "documents", state: docsState(t, at("pending_documentation", "pending_seal_verification")) },
    { key: "prices", state: pricesState(t, at("pending_price_approval", "pending_seal_verification")) },
    { key: "seal", state: at("pending_seal_verification", "pending_departure_approval"), extra: seal?.seal_number ?? undefined },
    { key: "departure", state: at("pending_departure_approval", "approved_for_departure") },
    { key: "gate", state: at("approved_for_departure", "in_transit") },
    { key: "arrival", state: at("in_transit", "arrived") },
    { key: "destination", state: dest },
  ];
}

function docsState(t: TransportDetail, base: StepState): StepState {
  return t.status === "pending_price_approval" && t.documentation_approved_at ? "done" : base;
}

function pricesState(t: TransportDetail, base: StepState): StepState {
  if (t.status !== "pending_price_approval") return base;
  if (!t.documentation_approved_at) return "todo";
  return t.price_status === "blocked" ? "bad" : "current";
}

export function statusClass(s: string) {
  if (s === "completed") return "ok";
  if (s === "incident_reported" || s === "cancelled") return "bad";
  return "warn";
}

export function toLocalInput(iso: string | null | undefined) {
  const d = iso ? new Date(iso) : new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
