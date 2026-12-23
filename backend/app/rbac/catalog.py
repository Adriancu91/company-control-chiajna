"""Permission catalog and default role matrix.

Source of truth: docs/architecture/03-permisiuni.md. The test suite checks this file
against the documented matrix, so changes must be made in both places.
Permissions are defined in code; their assignment to roles is configurable at runtime.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionDef:
    code: str
    module: str
    ro: str
    en: str


P = PermissionDef

PERMISSIONS: list[PermissionDef] = [
    # Admin
    P("user.read", "admin", "Vizualizare utilizatori", "View users"),
    P("user.manage", "admin", "Administrare utilizatori", "Manage users"),
    P("role.manage", "admin", "Administrare roluri și permisiuni", "Manage roles and permissions"),
    P("settings.manage", "admin", "Administrare setări", "Manage settings"),
    P("nomenclature.manage", "admin", "Administrare nomenclatoare", "Manage master data"),
    # Transports (A)
    P("transport.read", "transports", "Vizualizare transporturi", "View transports"),
    P("transport.create", "transports", "Creare transport", "Create transport"),
    P("transport.edit", "transports", "Editare transport", "Edit transport"),
    P("transport.assign", "transports", "Atribuire transport", "Assign transport"),
    P("transport.cancel", "transports", "Anulare transport", "Cancel transport"),
    P("transport.submit", "transports", "Trimitere transport", "Submit transport"),
    P("transport.gate_exit", "transports", "Confirmare ieșire pe poartă", "Confirm gate exit"),
    # Seals (B)
    P("seal.register", "seals", "Înregistrare sigiliu", "Register seal"),
    P("seal.photo", "seals", "Fotografie sigiliu", "Seal photo"),
    P("seal.verify_origin", "seals", "Verificare sigiliu la plecare", "Verify seal at origin"),
    P(
        "seal.verify_destination",
        "seals",
        "Verificare sigiliu la destinație",
        "Verify seal at destination",
    ),
    # Cargo (C)
    P("cargo.read", "cargo", "Vizualizare marfă", "View cargo"),
    P("cargo.edit", "cargo", "Editare marfă", "Edit cargo"),
    P("cargo.weigh", "cargo", "Înregistrare cântărire", "Record weighing"),
    P("cargo.submit", "cargo", "Trimitere documentație marfă", "Submit cargo documentation"),
    P("cargo.approve", "cargo", "Aprobare documentație marfă", "Approve cargo documentation"),
    # Prices (D)
    P("price.read", "pricing", "Vizualizare prețuri", "View prices"),
    P("price.propose", "pricing", "Propunere preț", "Propose price"),
    P("price.approve", "pricing", "Aprobare preț", "Approve price"),
    P("price.read_value", "pricing", "Vizualizare valoare transport", "View transport value"),
    # Delivery (E)
    P("delivery.announce", "delivery", "Anunțare livrare", "Announce delivery"),
    P("delivery.verify", "delivery", "Verificare livrare", "Verify delivery"),
    P("delivery.confirm", "delivery", "Confirmare recepție", "Confirm reception"),
    # Approvals
    P("departure.approve", "approvals", "Aprobare plecare", "Approve departure"),
    P("documentation.approve", "approvals", "Aprobare documentație", "Approve documentation"),
    # Gate (F)
    P("visitor.register", "gate", "Înregistrare vizitator", "Register visitor"),
    P("visitor.read", "gate", "Vizualizare vizitatori", "View visitors"),
    P("visitor.authorize", "gate", "Autorizare vizitator", "Authorize visitor"),
    P("visitor.read_id", "gate", "Vizualizare poză buletin", "View ID card photo"),
    P(
        "vehicle_exception.approve",
        "gate",
        "Aprobare excepție vehicul",
        "Approve vehicle exception",
    ),
    # Property removal (G)
    P("removal.request", "removals", "Cerere ieșire bunuri", "Request property removal"),
    P("removal.approve", "removals", "Aprobare ieșire bunuri", "Approve property removal"),
    P("removal.gate_check", "removals", "Verificare ieșire la poartă", "Gate check removal"),
    P("removal.read", "removals", "Vizualizare ieșiri bunuri", "View property removals"),
    # Security (H)
    P("shift.read", "security", "Vizualizare ture", "View shifts"),
    P("shift.manage", "security", "Planificare ture", "Plan shifts"),
    P("shift.start_end", "security", "Începere/predare tură proprie", "Start/end own shift"),
    P("security_log.write", "security", "Jurnal pază", "Write security log"),
    # Incidents (I)
    P("incident.report", "incidents", "Raportare incident", "Report incident"),
    P("incident.read", "incidents", "Vizualizare incidente", "View incidents"),
    P("incident.investigate", "incidents", "Investigare incident", "Investigate incident"),
    P(
        "incident.approve_closure",
        "incidents",
        "Aprobare închidere incident",
        "Approve incident closure",
    ),
    # Site, stock, receptions, WEEE treatment (Phase 5A)
    P("site.read", "site", "Vizualizare amplasament și jurnalul zilei", "View site and day log"),
    P("stock.read", "site", "Vizualizare stoc", "View stock"),
    P("stock.manage", "site", "Gestionare stoc (mutare, blocare, rezervare)", "Manage stock"),
    P("reception.manage", "site", "Fișe de recepție", "Reception sheets"),
    P("treatment.operate", "site", "Operațiuni de tratare", "Treatment operations"),
    P("day.close", "site", "Închiderea zilei", "Close the day"),
    # Dashboard (J)
    P("dashboard.view", "dashboard", "Panou management", "Management dashboard"),
    P("report.export", "dashboard", "Export rapoarte", "Export reports"),
    # Audit (L)
    P("audit.read", "audit", "Vizualizare audit", "View audit"),
    # Files
    P("attachment.upload", "files", "Încărcare fișiere", "Upload files"),
    P("attachment.read", "files", "Vizualizare fișiere", "View files"),
]

PERMISSION_CODES = {p.code for p in PERMISSIONS}

ROLE_NAMES: dict[str, tuple[str, str]] = {
    "admin": ("Administrator", "Administrator"),
    "logistics_manager": ("Manager logistică", "Logistics Manager"),
    "receptionist": ("Recepționer", "Receptionist"),
    "commercial_negotiator": ("Negociator comercial", "Commercial Negotiator"),
    "driver": ("Șofer", "Driver"),
    "security_guard": ("Agent pază", "Security Guard"),
    "delivery_rep": ("Reprezentant livrare", "Delivery Representative"),
    "management_approver": ("Aprobator management", "Management Approver"),
}

_ALL_REPORT = ["incident.report", "removal.request", "attachment.upload", "attachment.read"]

DEFAULT_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": set(PERMISSION_CODES) - {"shift.start_end", "security_log.write"},
    "logistics_manager": {
        "user.read",
        "nomenclature.manage",
        "transport.read",
        "transport.create",
        "transport.edit",
        "transport.assign",
        "transport.cancel",
        "transport.submit",
        "seal.register",
        "seal.photo",
        "seal.verify_origin",
        "cargo.read",
        "cargo.edit",
        "cargo.weigh",
        "cargo.submit",
        "cargo.approve",
        "documentation.approve",
        "price.read",
        "price.read_value",
        "delivery.announce",
        "departure.approve",
        "visitor.authorize",
        "incident.read",
        "incident.investigate",
        "site.read",
        "stock.read",
        "stock.manage",
        "reception.manage",
        "treatment.operate",
        "day.close",
        "dashboard.view",
        "report.export",
        *_ALL_REPORT,
    },
    "receptionist": {
        "transport.read",
        "cargo.read",
        "cargo.edit",
        "cargo.weigh",
        "cargo.submit",
        "visitor.read",
        "visitor.authorize",
        "incident.read",
        "site.read",
        "stock.read",
        "stock.manage",
        "reception.manage",
        "treatment.operate",
        *_ALL_REPORT,
    },
    "commercial_negotiator": {
        "nomenclature.manage",
        "transport.read",
        "price.read",
        "price.propose",
        "price.read_value",
        "incident.read",
        "stock.read",
        "dashboard.view",
        "report.export",
        *_ALL_REPORT,
    },
    "driver": {"transport.read", "seal.register", "seal.photo", "incident.read", *_ALL_REPORT},
    "security_guard": {
        "transport.read",
        "seal.verify_origin",
        "transport.gate_exit",
        "visitor.register",
        "visitor.read",
        "removal.gate_check",
        "removal.read",
        "shift.read",
        "shift.start_end",
        "security_log.write",
        "incident.read",
        "site.read",
        *_ALL_REPORT,
    },
    "delivery_rep": {
        "transport.read",
        "seal.verify_destination",
        "delivery.verify",
        "delivery.confirm",
        "incident.read",
        *_ALL_REPORT,
    },
    "management_approver": {
        "user.read",
        "transport.read",
        "transport.cancel",
        "cargo.read",
        "cargo.approve",
        "documentation.approve",
        "price.read",
        "price.approve",
        "price.read_value",
        "departure.approve",
        "visitor.read",
        "visitor.authorize",
        "visitor.read_id",
        "vehicle_exception.approve",
        "removal.approve",
        "removal.read",
        "shift.read",
        "shift.manage",
        "incident.read",
        "incident.investigate",
        "incident.approve_closure",
        "site.read",
        "stock.read",
        "day.close",
        "dashboard.view",
        "report.export",
        "audit.read",
        *_ALL_REPORT,
    },
}

# Permissions that keep the system administrable; the last holder cannot lose them.
ADMIN_GUARD_PERMISSIONS = {"user.manage", "role.manage"}
