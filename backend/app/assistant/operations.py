"""What Claude may read and do: the app's own API, described for a conversation.

Every operation goes through the same endpoint as a tap in the app, so permissions, checks,
stock movements and the audit trail are the same. New endpoints show up here by themselves.
Accounts, passwords, roles, uploads and the connection itself are left out on purpose: they
stay in the app, where nobody can talk Claude into changing them.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI

API = "/api/v1"

# (method or None for any, path prefix)
EXCLUDED: tuple[tuple[str | None, str], ...] = (
    (None, "/auth/"),
    (None, "/connector"),
    (None, "/attachments"),
    (None, "/notifications/"),
    ("post", "/users"),
    ("put", "/users"),
    ("patch", "/users"),
    ("delete", "/users"),
    ("post", "/roles"),
    ("put", "/roles"),
    ("patch", "/roles"),
    ("delete", "/roles"),
)
FILES = re.compile(r"(\.pdf|\.xlsx|/pdf)$")

AREAS = {
    "users": "admin",
    "audit": "admin",
    "settings": "admin",
    "nomenclature": "nomenclatoare",
    "transports": "transport",
    "documents": "transport",
    "cargo": "transport",
    "prices": "preturi",
    "incidents": "incidente",
    "gate": "poarta",
    "removals": "poarta",
    "shifts": "paza",
    "site": "amplasament",
    "stock": "stoc",
    "receptions": "receptie",
    "siatd": "receptie",
    "treatment": "tratare",
    "search": "amplasament",
    "notifications": "admin",
}

# Plain Romanian for what the function name alone does not say.
DESCRIPTIONS = {
    "add_cargo_line": "Adaugă o categorie de marfă cu greutăți pe un transport",
    "add_count": "Salvează o numărătoare și corectează stocul unei categorii dintr-o zonă",
    "add_input": "Bagă marfă în tratare, dintr-un lot sau după categorie (cele mai vechi loturi)",
    "add_location": "Adaugă o adresă de livrare la un partener",
    "add_opening": "Adaugă stoc existent (de pornire), estimat sau exact",
    "add_output": "Adaugă ce a rezultat din tratare (fracția și kg)",
    "alerts": "Atenționările de acum",
    "announce_delivery": "Anunță livrarea la client",
    "assign": "Atribuie șofer, camion și reprezentant unui transport",
    "assign_investigator": "Dă un incident cuiva spre investigare",
    "cancel": "Anulează un transport",
    "cancel_op": "Anulează o operațiune de tratare",
    "cancel_reception": "Anulează o fișă de recepție",
    "cancel_removal": "Anulează o cerere de ieșire de bunuri",
    "cancel_shift": "Anulează o tură planificată",
    "close_day": "Închide ziua (nu se mai poate modifica după aceea)",
    "close_incident": "Închide un incident",
    "close_op": "Încheie tratarea; ce a rezultat intră în stoc",
    "confirm": "Confirmă recepția în SIATD (doar notează că a fost confirmată acolo)",
    "confirm_arrival": "Notează că transportul a ajuns la destinație",
    "coverage": "Golurile din programul de pază",
    "create_category": "Creează o categorie de marfă",
    "create_container": "Creează un recipient (big-bag, palet, skip...)",
    "create_op": "Începe o operațiune de tratare",
    "create_partner": "Creează un partener (client, furnizor, transportator)",
    "create_reception": "Creează o fișă de recepție (direction in) sau de încărcare TIR (out)",
    "create_removal": "Cerere de ieșire de bunuri",
    "create_transport": "Creează un transport",
    "create_vehicle": "Adaugă un vehicul",
    "create_zone": "Adaugă o zonă pe amplasament",
    "decide_departure": "Aprobă sau respinge plecarea unui transport",
    "decide_documentation": "Aprobă sau respinge documentația unui transport",
    "decide_price": "Aprobă sau respinge un preț propus",
    "decide_removal": "Aprobă sau respinge o ieșire de bunuri",
    "decide_resolution": "Aprobă sau respinge rezolvarea unui incident",
    "decide_vehicle_exception": "Aprobă sau respinge accesul unei mașini personale",
    "decide_visit": "Autorizează sau refuză o vizită",
    "delete_cargo_line": "Șterge o linie de marfă de pe un transport",
    "docs_done": "Notează că biroul a făcut documentele pentru un TIR încărcat",
    "expiring_prices": "Prețuri care expiră curând",
    "finalize_reception": "Finalizează fișa: la recepție marfa intră în stoc, la încărcare iese",
    "gate_exit": "Confirmă ieșirea camionului pe poartă; marfa iese din stoc",
    "get_features": "Ce părți ale aplicației sunt pornite",
    "inbox": "Notificările mele",
    "issue_document": "Emite un document de transport (aviz, Anexa 3, CMR, Anexa 7, listă)",
    "list_events": "Jurnalul de audit",
    "list_lots": "Loturi din stoc; filtru după stare, zonă, categorie",
    "lot_action": "Mută, rezervă, eliberează, blochează sau deblochează un lot",
    "plan_shift": "Planifică o tură de pază",
    "preview": "Cât are aplicația în stoc pentru o categorie și zonă, înainte de numărătoare",
    "propose_price": "Propune un preț nou",
    "propose_resolution": "Propune rezolvarea unui incident",
    "put_company": "Schimbă datele firmei de pe documente",
    "put_features": "Pornește sau oprește părți ale aplicației pentru angajați",
    "quick_category": "Creează repede o categorie, ca la recepție",
    "quick_partner": "Creează repede un furnizor sau transportator, ca la recepție",
    "recompute_prices": "Recalculează prețurile unui transport",
    "register_entry": "Înregistrează o intrare pe poartă",
    "register_exit": "Înregistrează o ieșire pe poartă",
    "register_seal": "Înregistrează un sigiliu (cere fotografie făcută în aplicație)",
    "remove_input": "Scoate o marfă pusă greșit în tratare",
    "remove_output": "Șterge un rezultat de tratare trecut greșit",
    "report_incident": "Raportează un incident",
    "request_vehicle_exception": "Cere acces pentru o mașină personală",
    "submit_documentation": "Trimite documentația transportului spre aprobare",
    "submit_removal": "Trimite spre aprobare o ieșire de bunuri",
    "trace": "Trasabilitatea unui lot (folosește unealta trasabilitate)",
    "update_partner": "Schimbă datele unui partener",
    "update_reception": "Modifică o fișă de recepție; se trimit toate datele fișei",
    "update_transport": "Modifică un transport",
    "vehicle_check": "Verifică dacă o mașină are voie să intre",
    "verify": "Verifică dacă jurnalul de audit a fost modificat pe ascuns",
}


@dataclass
class Operation:
    name: str
    method: str
    path: str
    area: str
    description: str
    path_params: list[str]
    query_params: dict[str, Any]
    required_query: list[str]
    body: dict[str, Any] | None = field(default=None)

    @property
    def reads(self) -> bool:
        return self.method == "get"

    def short(self) -> dict[str, Any]:
        return {
            "operatie": self.name,
            "fel": "citire" if self.reads else "scriere",
            "ce_face": self.description or self.name.replace("_", " "),
            "domeniu": self.area,
        }

    def full(self) -> dict[str, Any]:
        out = self.short()
        if self.path_params:
            out["parametri_obligatorii"] = self.path_params + self.required_query
        elif self.required_query:
            out["parametri_obligatorii"] = self.required_query
        if self.query_params:
            out["parametri_cautare"] = self.query_params
        if self.body is not None:
            out["date"] = self.body
        return out


def _inline(schema: Any, defs: dict[str, Any], depth: int = 0) -> Any:
    """Replace $ref by the definition and drop generated titles."""
    if isinstance(schema, list):
        return [_inline(x, defs, depth) for x in schema]
    if not isinstance(schema, dict):
        return schema
    ref = schema.get("$ref")
    if isinstance(ref, str):
        if depth > 6:
            return {"type": "object"}
        return _inline(defs.get(ref.rsplit("/", 1)[-1], {}), defs, depth + 1)
    out = {}
    for k, v in schema.items():
        if k == "title" and isinstance(v, str):
            continue
        out[k] = (
            {name: _inline(x, defs, depth) for name, x in v.items()}
            if k == "properties"
            else _inline(v, defs, depth)
        )
    return out


def _excluded(method: str, path: str) -> bool:
    return bool(FILES.search(path)) or any(
        (m is None or m == method) and path.startswith(prefix) for m, prefix in EXCLUDED
    )


def catalog(app: FastAPI) -> dict[str, Operation]:
    cached = getattr(app.state, "assistant_operations", None)
    if cached is not None:
        return cached
    spec = app.openapi()
    defs = spec.get("components", {}).get("schemas", {})
    out: dict[str, Operation] = {}
    for full_path, methods in spec["paths"].items():
        if not full_path.startswith(API + "/"):
            continue
        path = full_path[len(API) :]
        for method, d in methods.items():
            if _excluded(method, path):
                continue
            name = d["operationId"].split("_api_v1")[0]
            params = d.get("parameters", [])
            query = [x for x in params if x["in"] == "query"]
            content = d.get("requestBody", {}).get("content", {})
            body = content.get("application/json", {}).get("schema")
            out[name] = Operation(
                name=name,
                method=method,
                path=path,
                area=AREAS.get((d.get("tags") or ["site"])[0], "amplasament"),
                description=DESCRIPTIONS.get(name) or " ".join(d.get("description", "").split()),
                path_params=[x["name"] for x in params if x["in"] == "path"],
                query_params={x["name"]: _inline(x["schema"], defs) for x in query},
                required_query=[x["name"] for x in query if x.get("required")],
                body=_inline(body, defs) if body else None,
            )
    app.state.assistant_operations = out
    return out
