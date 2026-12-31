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
  operation_code?: string | null;
  actor_roles: string[];
  action: string;
  entity_type: string;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  ip: string | null;
  request_id: string | null;
  via: string | null;
}

export interface AuditPage { items: AuditOut[]; next_before_id: number | null }

// ---------------------------------------------------------------- Phase 2

export interface Ref { id: string; name: string }
export interface LocationOut {
  id: string; name: string; address: string | null; active: boolean;
  country?: string | null; recovery_operation?: string | null;
}
export interface PartnerOut {
  id: string; name: string; tax_id: string | null; type: string; city: string | null; active: boolean;
  locations: LocationOut[];
  address?: string | null; country?: string; reg_com?: string | null; env_permit?: string | null; contact?: string | null;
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
  verification: {
    verified_by: Ref; verified_at: string; seal_ok: boolean; quantities_ok: boolean; result: string; notes: string | null;
    received_net_weight: string | null; expected_net_weight: string | null; difference_kg: string | null;
    difference_pct: string | null; ticket_attachment_id: string | null;
  } | null;
}
export interface IncidentRef { id: string; code: string; category: string; status: string }

export type TransportAction =
  | "edit" | "assign" | "submit_documentation" | "upload_document" | "decide_documentation" | "register_seal"
  | "verify_seal_origin" | "decide_departure" | "gate_exit" | "announce_delivery" | "confirm_arrival"
  | "verify_destination" | "cancel" | "report_incident" | "edit_cargo" | "recompute_prices" | "fix_prices";

export interface TransportDetail extends TransportSummary {
  transport_type: string | null; partner_id: string | null; destination_location_id: string | null;
  truck_vehicle_id: string | null; trailer_vehicle_id: string | null; notes: string | null;
  created_by: Ref; created_at: string; estimated_value: string | null; currency: string | null;
  seals: SealOut[]; history: HistoryOut[]; approvals: ApprovalOut[]; attachments: AttachmentOut[];
  delivery: DeliveryOut | null; incidents: IncidentRef[]; actions: TransportAction[];
  cargo: CargoItemOut[]; net_weight_total: string | null; prices: SnapshotOut[];
  price_status: "ok" | "blocked" | null; documentation_approved_at: string | null;
  carrier_partner_id?: string | null; recovery_operation?: string | null;
}

// ---------------------------------------------------------------- Phase 5C
export type DocKind = "aviz" | "anexa3" | "cmr" | "anexa7" | "loading_list";
export interface IssuedDoc {
  kind: DocKind; title: string; required: boolean; number: string | null; version: number | null;
  issued_at: string | null; issued_by: string | null; missing: string[];
}
export interface TransportDocs {
  destination_country: string; abroad: boolean; can_issue: boolean; documents: IssuedDoc[]; missing_company: string[];
}
export interface CompanySettings {
  name: string | null; tax_id: string | null; reg_com: string | null; address: string | null; country: string;
  site_name: string | null; site_address: string | null; env_permit: string | null; phone: string | null;
  email: string | null; contact_person: string | null; aviz_series: string | null; default_recovery_operation: string | null;
}

// ---------------------------------------------------------------- Phase 3

export type Unit = "kg" | "t" | "buc";
export interface CategoryOut {
  id: string; code: string; name_ro: string; name_en: string; waste_code: string | null; product_code?: string | null; ref_lot?: string | null; default_unit: Unit; active: boolean;
}
export interface WeighingOut { kind: "gross" | "tare"; weight_kg: string; source: string; ticket_number: string | null; recorded_by: Ref; recorded_at: string }
export interface CargoItemOut {
  id: string; line_no: number; category: CategoryOut; description: string | null; quantity: string | null; unit: Unit;
  gross_weight: string | null; tare_weight: string | null; net_weight: string | null; ticket_number: string | null;
  ticket_attachment_id: string | null; responsible: Ref; status: string; version: number; weighings: WeighingOut[];
}
export type PriceFlag = "ok" | "missing" | "expired" | "unapproved";
export interface SnapshotOut {
  cargo_item_id: string; line_no: number; category: string; flag: PriceFlag; net_weight: string | null;
  price: string | null; currency: string | null; unit: string | null; estimated_value: string | null; price_version_no: number | null;
}
export interface PriceVersionOut {
  id: string; version_no: number; price: string; currency: string; unit: Unit; negotiated_at: string; valid_from: string;
  valid_to: string | null; negotiator: Ref; status: "draft" | "pending_approval" | "approved" | "rejected" | "superseded";
  approved_by: Ref | null; approved_at: string | null; decision_comment: string | null; notes: string | null;
  created_at: string; expiring: boolean;
}
export interface PriceSheetOut {
  id: string; partner: Ref; category: CategoryOut; current: PriceVersionOut | null; versions: PriceVersionOut[];
  actions: ("propose" | "decide")[];
}

export interface IncidentOut {
  id: string; code: string; category: string; severity: "low" | "medium" | "high"; description: string;
  status: string; auto_generated: boolean; source_entity_type: string | null; source_entity_id: string | null;
  source_code: string | null; reported_by: Ref | null; responsible: Ref | null; investigator: Ref | null;
  created_at: string; resolution_notes: string | null;
  closed_by: Ref | null; closed_at: string | null;
  history: { from_status: string | null; to_status: string; changed_by: Ref | null; changed_at: string; note: string | null }[];
  attachments: AttachmentOut[]; can_close: boolean; actions: ("assign" | "propose" | "decide" | "close")[]; version: number;
}

// ---------------------------------------------------------------- Phase 4: gate, removals, shifts

export interface VisitorOut { id: string; full_name: string; company: string | null; id_document_last4: string | null; last_visit_at: string | null; anonymized: boolean }
export interface VisitOut {
  id: string; code: string; kind: "visitor" | "employee" | "truck"; visitor: VisitorOut | null; employee: Ref | null; name: string; seal_in: string | null; seal_out: string | null; purpose: string; host: Ref | null; vehicle_registration: string | null;
  entry_at: string; entry_client_at: string | null; entry_guard: Ref; exit_at: string | null; exit_client_at: string | null;
  exit_guard: Ref | null; authorization_status: "not_required" | "pending" | "authorized" | "refused";
  authorized_by: Ref | null; authorized_at: string | null; notes: string | null;
  can_authorize: boolean; can_exit: boolean; incidents: IncidentRef[]; photos: AttachmentOut[]; can_view_id: boolean; version: number;
}
export interface VisitOptions { hosts: Ref[]; purposes: string[]; purposes_without_authorization: string[] }
export interface VehicleCheck { registration: string; result: "company_vehicle" | "exception" | "none"; detail: string | null; valid_to: string | null }
export interface VehicleExceptionOut {
  id: string; employee: Ref; vehicle_registration: string; reason: string; valid_from: string; valid_to: string;
  status: "pending" | "approved" | "rejected" | "revoked"; requested_by: Ref; requested_at: string;
  approved_by: Ref | null; approved_at: string | null; decision_comment: string | null; can_decide: boolean;
}
export interface RemovalItem { id?: string; description: string; quantity: string; unit: string }
export type RemovalAction = "edit" | "submit" | "cancel" | "decide" | "gate_check";
export interface RemovalOut {
  id: string; code: string; status: "draft" | "pending_approval" | "approved" | "rejected" | "completed" | "cancelled";
  reason: string; destination: string | null; requested_by: Ref; created_at: string; submitted_at: string | null;
  approved_by: Ref | null; approved_at: string | null; decision_comment: string | null;
  gate_checked_by: Ref | null; gate_checked_at: string | null; gate_notes: string | null;
  items: RemovalItem[]; attachments: AttachmentOut[]; incidents: IncidentRef[]; actions: RemovalAction[]; version: number;
}
export interface PostOut { id: string; name: string; active: boolean }
export interface LogOut { id: number; kind: string; text: string; user: Ref; logged_at: string; client_logged_at: string | null }
export interface ShiftOut {
  id: string; post: PostOut; planned_user: Ref; planned_start: string; planned_end: string;
  actual_user: Ref | null; actual_start: string | null; actual_end: string | null;
  status: "planned" | "active" | "completed" | "missed" | "cancelled"; handover_notes: string | null;
  previous_handover: string | null; previous_guard: Ref | null; logs: LogOut[]; incidents: IncidentRef[];
  can_start: boolean; can_end: boolean; can_log: boolean; can_cancel: boolean; version: number;
}
export interface GapOut { post: PostOut; start: string; end: string; hours: number }
export interface CoverageOut {
  start: string; end: string; total_hours: number; planned_hours: number; actual_hours: number;
  planned_pct: number; actual_pct: number; days: { day: string; planned_hours: number; actual_hours: number }[]; gaps: GapOut[];
}
export interface ShiftOptions { posts: PostOut[]; guards: Ref[] }

// ---------------------------------------------------------------- Phase 5A: site, stock, treatment
export interface CategoryRef {
  id: string; code: string; name: string; kind: "equipment" | "component" | "fraction" | "other"; waste_code: string | null;
  product_code?: string | null; ref_lot?: string | null;
}
export interface ZoneOut {
  id: string; code: string; name: string; kind: string; capacity_kg: string | null; sort: number; active: boolean;
  lots: number; kg: string; containers: number;
}
export type LotStatus = "available" | "reserved" | "blocked" | "in_treatment" | "consumed" | "shipped";
export interface LotOut {
  id: string; code: string; category: CategoryRef; kg: string; pieces: number | null; zone: Ref; container: Ref | null;
  status: LotStatus; source: string; source_code: string | null; parent: Ref | null; status_note: string | null;
  estimated?: boolean; created_at: string; created_by: Ref; version: number;
}
export interface MoveOut {
  at: string; user: Ref; action: string; from_status: string | null; to_status: string | null; from_zone: string | null;
  to_zone: string | null; kg_before: string | null; kg_after: string | null; ref: string | null; reason: string | null;
}
export interface LotDetail extends LotOut { moves: MoveOut[]; children: Ref[] }
export interface StockGroup {
  category: CategoryRef; kg: string; lots: number; available_kg: string; reserved_kg: string; blocked_kg: string; in_treatment_kg: string;
}
export interface StockSummary { total_kg: string; lots: number; blocked_kg: string; blocked_lots: number; estimated_kg?: string; by_kind: Record<string, string>; groups: StockGroup[]; zones: ZoneOut[] }
export interface StockDay { day: string; kg: string }
export interface StockMoveLine {
  id: number; at: string; who: string; action: string; to_status: string | null; lot_id: string; lot_code: string; category: string;
  kg_before: string | null; kg: string; ref: string | null;
}
export interface Deduction { kind: string; kg: string }
export interface ReceptionLineOut {
  id: string; line_no: number; category: CategoryRef; kg: string; pieces: number | null; zone: Ref | null; container_type: string | null; lot: Ref | null;
  short_kg?: string | null;
}
export interface WeighCheck {
  truck_net_kg: string | null; lines_kg: string; deductions_kg: string; diff_kg: string | null; limit_kg: string | null; ok: boolean;
}
export interface ReceptionOut {
  id: string; code: string; day: string; status: "draft" | "finalized" | "cancelled"; partner: Ref; carrier?: Ref | null; transport: Ref | null;
  vehicle_plate: string | null; driver_name: string | null; gross_kg: string | null; tare_kg: string | null; ticket_number: string | null;
  deductions: Deduction[]; lines: ReceptionLineOut[]; notes: string | null; diff_explanation: string | null; check: WeighCheck;
  blocking: string[]; warnings?: string[]; created_by: Ref; created_at: string; finalized_by: Ref | null; finalized_at: string | null;
  cancel_reason: string | null; attachments: AttachmentOut[]; incidents: IncidentRef[]; actions: string[]; version: number;
  siatd?: SiatdInfo | null;
  direction?: "in" | "out"; docs_done_at?: string | null; docs_done_by?: Ref | null; photos_missing?: string[];
}
export interface RecentVehicle { plate: string; driver_name: string | null; carrier_id: string | null; partner_id: string }
export interface ReceptionOptions { partners: Ref[]; carriers: Ref[]; recent_vehicles: RecentVehicle[]; transports: Ref[]; categories: CategoryRef[]; zones: Ref[]; default_zone_id: string | null; stock_kg?: Record<string, string> }
export interface Balance { in_kg: string; out_kg: string; rest_kg: string; ok: boolean }
export interface TreatmentInputOut { id: string; lot: Ref; source_lot: Ref; category: CategoryRef; kg: string; pieces: number | null }
export interface TreatmentOutputOut {
  id: string; category: CategoryRef; kg: string; pieces: number | null; pct: string; zone: Ref; container_type: string | null; lot: Ref | null;
}
export interface TreatmentOpOut {
  id: string; code: string; day: string; kind: string; status: "open" | "closed" | "cancelled"; zone: Ref; notes: string | null;
  inputs: TreatmentInputOut[]; outputs: TreatmentOutputOut[]; balance: Balance; blocking: string[]; warnings?: string[]; created_by: Ref;
  created_at: string; closed_by: Ref | null; closed_at: string | null; cancel_reason: string | null; actions: string[]; version: number;
}
export interface TreatmentOptions {
  today: string; day_closed: boolean; input_lots: LotOut[]; input_categories: { category: CategoryRef; kg: string; lots: number }[]; fractions: CategoryRef[]; zones: Ref[]; treatment_zone_id: string | null;
}
export interface CategoryOrigin {
  category: CategoryRef; kg: string;
  lines: { source: "reception" | "treatment" | "opening"; label: string | null; code: string | null; doc_id: string | null; day: string | null; input_lots: string[]; kg: string; lots: Ref[] }[];
}
export interface SiteNow {
  at: string; today: string; day_closed: boolean;
  visitors: { id: string; code: string; name: string; company: string | null; entry_at: string; authorization: string }[];
  transports: { id: string; code: string; status: string; direction: string; plate: string | null }[];
  shift: { id: string; post: string; guard: string; since: string | null; until: string } | null;
  incidents: { id: string; code: string; category: string; severity: string; status: string }[];
  zones: ZoneOut[]; stock_kg: string; blocked_lots: number;
  open_ops: { id: string; code: string; kind: string; in_kg: string; out_kg: string }[];
  draft_receptions: Ref[]; alerts: number;
}
export interface SiteLive {
  now: SiteNow; held_kg: string; feed: JournalEntry[]; alerts: SiteAlert[];
  entries: { id: string; code: string; kind: string; name: string; company: string | null; plate: string | null; purpose: string; host: string | null; entry_at: string; exit_at: string | null; guard: string | null }[];
  today: { receptions: number; received_kg: string; treatment_ops: number; treated_kg: string; trucks_out: number; shipped_kg: string; visits: number; incidents: number };
}
export interface JournalEntry {
  at: string; who: string | null; kind: string; action: string; code: string | null; entity_type: string; entity_id: string | null;
  details: Record<string, unknown> | null;
}
export interface SiteAlert {
  kind: string; severity: "high" | "medium" | "low"; title: string; code: string | null; entity_type: string | null;
  entity_id: string | null; due: string | null; days_left: number | null;
}
export interface DayStatus {
  day: string; closed: boolean; closed_by: Ref | null; closed_at: string | null; notes: string | null; blocking: string[];
  summary: Record<string, unknown>;
}

/** SIATD: the national waste traceability system; receipts of some flows must be confirmed there in time. */
export interface SiatdInfo { flow: "weee" | "batteries" | "packaging" | "tyres"; days: number; due: string; days_left: number; code: string | null; confirmed_at: string | null; }
export interface SiatdPending { reception_id: string; reception_code: string; partner: string; day: string; flow: SiatdInfo["flow"]; due: string; days_left: number; }
export interface StockCountOut { id: string; zone: Ref; category: CategoryRef; system_kg: string; counted_kg: string; diff_kg: string; note: string | null; counted_by: Ref; counted_at: string; }
export interface CountPreview { system_kg: string; lots: number; estimated_kg: string; }
