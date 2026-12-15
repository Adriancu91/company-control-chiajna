export interface Me {
  id: string;
  username: string;
  full_name: string;
  language: "ro" | "en";
  mfa_enabled: boolean;
  must_change_password: boolean;
  roles: string[];
  permissions: string[];
}

export interface TokenOut {
  access_token: string | null;
  expires_in: number | null;
  mfa_required: boolean;
  mfa_token: string | null;
  user: Me | null;
}

export interface RoleRef { id: string; code: string; name_ro: string; name_en: string }
export interface Override { permission: string; effect: "grant" | "deny"; reason?: string | null }

export interface UserOut {
  id: string;
  username: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  language: "ro" | "en";
  status: "active" | "suspended";
  mfa_enabled: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  locked_until: string | null;
  roles: RoleRef[];
  overrides: Override[];
  effective_permissions: string[];
  version: number;
}

export interface PermissionOut { code: string; module: string; description_ro: string; description_en: string }

export interface RoleOut {
  id: string;
  code: string;
  name_ro: string;
  name_en: string;
  is_system: boolean;
  permissions: string[];
  user_count: number;
  version: number;
}

export interface AuditOut {
  id: number;
  occurred_at: string;
  actor_user_id: string | null;
  actor_name: string | null;
  actor_roles: string[];
  action: string;
  entity_type: string;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  ip: string | null;
  request_id: string | null;
}

export interface AuditPage { items: AuditOut[]; next_before_id: number | null }

// ---------------------------------------------------------------- Phase 2

export interface Ref { id: string; name: string }
export interface LocationOut { id: string; name: string; address: string | null; active: boolean }
export interface PartnerOut {
  id: string; name: string; tax_id: string | null; type: string; city: string | null; active: boolean;
  locations: LocationOut[];
}
export interface VehicleOut { id: string; registration: string; kind: "truck" | "trailer" | "van"; owner: string; active: boolean }
export interface PersonOut { id: string; full_name: string; roles: string[] }
export interface TransportOptions {
  partners: PartnerOut[]; vehicles: VehicleOut[]; drivers: PersonOut[]; delivery_reps: PersonOut[]; responsibles: PersonOut[];
}

export interface AttachmentOut {
  id: string; entity_type: string; entity_id: string; purpose: string; mime_type: string; size_bytes: number;
  sha256: string; original_filename: string | null; uploaded_by: string; uploaded_by_name: string | null;
  uploaded_at: string; client_captured_at: string | null;
}

export type TransportStatus =
  | "draft" | "pending_documentation" | "pending_price_approval" | "pending_seal_verification"
  | "pending_departure_approval" | "approved_for_departure" | "in_transit" | "arrived"
  | "reception_verification" | "completed" | "incident_reported" | "cancelled";

export interface TransportSummary {
  id: string; code: string; status: TransportStatus; direction: string; scheduled_at: string;
  partner: string | null; destination: string | null; truck: string | null; trailer: string | null;
  driver: Ref | null; delivery_rep: Ref | null; responsible: Ref | null; open_incidents: number; version: number;
}

export interface SealVerificationOut {
  stage: "origin" | "destination"; verified_by: Ref; verified_at: string; observed_number: string | null;
  number_matches: boolean; integrity: "intact" | "damaged"; photo_attachment_id: string | null; notes: string | null;
}
export interface SealOut {
  id: string; seal_number: string | null; status: string; installed_by: Ref; installed_at: string;
  photo_attachment_id: string; verifications: SealVerificationOut[];
}
export interface HistoryOut { from_status: string | null; to_status: string; changed_by: Ref | null; changed_at: string; reason: string | null }
export interface ApprovalOut {
  id: string; approval_type: string; requested_by: Ref | null; requested_at: string; decided_by: Ref | null;
  decided_at: string | null; decision: "pending" | "approved" | "rejected"; comment: string | null;
}
export interface DeliveryOut {
  announced_at: string; announced_by: Ref; expected_arrival_at: string | null; arrived_at: string | null;
  verification: { verified_by: Ref; verified_at: string; seal_ok: boolean; quantities_ok: boolean; result: string; notes: string | null } | null;
}
export interface IncidentRef { id: string; code: string; category: string; status: string }

export type TransportAction =
  | "edit" | "assign" | "submit_documentation" | "upload_document" | "decide_documentation" | "register_seal"
  | "verify_seal_origin" | "decide_departure" | "gate_exit" | "announce_delivery" | "confirm_arrival"
  | "verify_destination" | "cancel" | "report_incident";

export interface TransportDetail extends TransportSummary {
  transport_type: string | null; partner_id: string | null; destination_location_id: string | null;
  truck_vehicle_id: string | null; trailer_vehicle_id: string | null; notes: string | null;
  created_by: Ref; created_at: string; estimated_value: string | null; currency: string | null;
  seals: SealOut[]; history: HistoryOut[]; approvals: ApprovalOut[]; attachments: AttachmentOut[];
  delivery: DeliveryOut | null; incidents: IncidentRef[]; actions: TransportAction[];
}

export interface IncidentOut {
  id: string; code: string; category: string; severity: "low" | "medium" | "high"; description: string;
  status: string; auto_generated: boolean; source_entity_type: string | null; source_entity_id: string | null;
  source_code: string | null; reported_by: Ref; created_at: string; resolution_notes: string | null;
  closed_by: Ref | null; closed_at: string | null;
  history: { from_status: string | null; to_status: string; changed_by: Ref | null; changed_at: string; note: string | null }[];
  attachments: AttachmentOut[]; can_close: boolean; version: number;
}
