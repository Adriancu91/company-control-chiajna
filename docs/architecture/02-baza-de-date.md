# 02 – Proiectarea bazei de date (PostgreSQL)

Stadiu: **propunere Faza 0 – în așteptarea aprobării**. Schema finală se creează prin migrații Alembic, modul cu modul (Faza 1–5).

## 1. Convenții

- Chei primare `id UUID` (generat cu `gen_random_uuid()` / UUIDv7 din aplicație) + **cod lizibil** pentru entitățile operaționale (`TR-2027-0042`, `INC-2027-0007`, `VIZ-…`, `IES-…`), generat din secvențe per an.
- Toate tabelele au `created_at`, `created_by`, `updated_at` (`timestamptz`, ora serverului în UTC; afișare în `Europe/Bucharest`).
- Entitățile editabile au `version INTEGER` pentru optimistic locking.
- Statusuri ca `TEXT` + `CHECK` (sau tip `ENUM` PostgreSQL) – lista de stări e definită în cod și testată.
- Sume: `NUMERIC(14,4)`; greutăți: `NUMERIC(12,3)` în kg; monedă `CHAR(3)` (ISO 4217).
- **Ștergere logică** (`deleted_at`) doar pentru date de nomenclator; operațiunile nu se șterg, ci se anulează (`cancelled`).
- Chei străine cu `ON DELETE RESTRICT` implicit. Indexuri pe toate FK-urile și pe coloanele de filtrare (status, dată, partener).
- Tabelele `*_status_history` și `audit_events` sunt **append-only** (vezi §5).

## 2. Diagrama entităților (simplificată)

```mermaid
erDiagram
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : grants
  roles ||--o{ role_permissions : contains
  permissions ||--o{ role_permissions : in
  users ||--o{ user_permission_overrides : has

  partners ||--o{ partner_locations : has
  partners ||--o{ commercial_prices : negotiated
  commercial_prices ||--o{ price_versions : versions
  cargo_categories ||--o{ commercial_prices : for

  transports }o--|| partners : to
  transports }o--o| vehicles : truck
  transports }o--o| vehicles : trailer
  transports }o--|| users : driver
  transports ||--o{ transport_status_history : history
  transports ||--o{ cargo_items : carries
  cargo_items }o--|| cargo_categories : category
  cargo_items ||--o{ weighing_records : weighed
  transports ||--o{ seals : sealed
  seals ||--o{ seal_verifications : verified
  transports ||--o| deliveries : delivered
  deliveries ||--o{ delivery_verifications : checked
  delivery_verifications ||--o{ delivery_received_items : quantities

  approvals }o--|| users : by
  visitors ||--o{ visits : makes
  visits }o--o| visitor_vehicles : with
  property_removal_requests ||--o{ property_removal_items : lists
  security_shifts ||--o{ security_logs : records
  incidents ||--o{ incident_status_history : history

  attachments }o--|| users : uploaded_by
  notifications }o--|| users : to
  audit_events }o--|| users : actor
```

`attachments` și `approvals` sunt **polimorfice** (`entity_type`, `entity_id`) ca să poată fi legate de orice operațiune, cu indexuri compuse și validare în serviciu.

## 3. Tabele pe module

### 3.1 Identitate și acces (Faza 1)

| Tabelă | Coloane principale | Constrângeri / note |
|---|---|---|
| `users` | id, username (unic), full_name, email (opțional), phone (opțional), password_hash, mfa_secret_enc, mfa_enabled, language (`ro`/`en`), status (`active`/`suspended`), last_login_at | Minimizare date: fără CNP, fără adresă |
| `roles` | id, code (unic), name_ro, name_en, is_system | Rolurile sistem pot fi editate, nu șterse |
| `permissions` | id, code (unic, ex. `seal.verify`), module, description_ro/en | Seed din cod, read-only din UI |
| `role_permissions` | role_id, permission_id | PK compus |
| `user_roles` | user_id, role_id, assigned_by, assigned_at | PK compus |
| `user_permission_overrides` | user_id, permission_id, effect (`grant`/`deny`), reason, set_by | `deny` are prioritate |
| `sessions` | id, user_id, refresh_token_hash, user_agent, ip, created_at, expires_at, revoked_at | Revocare la suspendare |
| `push_subscriptions` | id, user_id, endpoint, p256dh, auth, created_at | Unic pe endpoint |
| `idempotency_keys` | key, user_id, request_hash, response_status, response_body, created_at | Unic (user_id, key); curățare după 7 zile |

### 3.2 Nomenclatoare

| Tabelă | Coloane principale | Note |
|---|---|---|
| `partners` | id, name, tax_id (fictiv în test), type (`recycler`/`supplier`/`other`), city, active | Ex. fictiv: „Reciclare Demo SRL” |
| `partner_locations` | id, partner_id, name, address, active | Destinații de livrare |
| `vehicles` | id, registration (unic, normalizat), kind (`truck`/`trailer`/`van`), owner (`company`/`partner`/`third_party`), active | |
| `cargo_categories` | id, code, name_ro, name_en, waste_code (cod deșeu, opțional), default_unit, active | |

### 3.3 Transporturi (Modul A + E) – Faza 2

| Tabelă | Coloane principale | Constrângeri / note |
|---|---|---|
| `transports` | id, code, direction (`outgoing`/`incoming`), transport_type, scheduled_at, partner_id, destination_location_id, truck_vehicle_id, trailer_vehicle_id, driver_user_id, responsible_user_id, delivery_rep_user_id, status, estimated_value, currency, notes, version | Index (status, scheduled_at), (partner_id) |
| `transport_status_history` | id, transport_id, from_status, to_status, changed_by, changed_at, reason | Append-only |
| `deliveries` | id, transport_id (unic), announced_at, announced_by, expected_arrival_at, documents_checked_by, documents_checked_at | 1:1 cu transportul |
| `delivery_verifications` | id, delivery_id, verified_by, verified_at, seal_ok, quantities_ok, notes, result (`confirmed`/`discrepancy`) | Necesar pentru `completed` |
| `delivery_received_items` | id, delivery_verification_id, cargo_item_id, received_net_weight, received_quantity, difference_pct | Comparat cu `cargo_items` |

### 3.4 Sigilii (Modul B) – Faza 2

| Tabelă | Coloane principale | Constrângeri / note |
|---|---|---|
| `seals` | id, transport_id, seal_number, installed_by, installed_at, photo_attachment_id (NOT NULL la status `installed`), status (`registered`/`installed`/`verified_origin`/`verified_destination`/`mismatch`/`damaged`/`replaced`) | **UNIQUE(seal_number)** – un număr de sigiliu nu poate fi refolosit |
| `seal_verifications` | id, seal_id, stage (`origin`/`destination`), verified_by, verified_at, observed_number, number_matches (calculat pe server), integrity (`intact`/`damaged`), photo_attachment_id, notes | CHECK: `verified_by <> seals.installed_by` (validat în serviciu + trigger) |

Regula: `number_matches = false` sau `integrity = 'damaged'` ⇒ se creează automat un incident în aceeași tranzacție.

### 3.5 Marfă și cântărire (Modul C) – Faza 3

| Tabelă | Coloane principale | Constrângeri / note |
|---|---|---|
| `cargo_items` | id, transport_id, category_id, description, quantity, unit, gross_weight, tare_weight, **net_weight GENERATED ALWAYS AS (gross_weight - tare_weight) STORED**, responsible_user_id, status (`draft`/`submitted`/`approved`/`rejected`), version | CHECK `gross_weight >= tare_weight`, CHECK `tare_weight >= 0` |
| `weighing_records` | id, cargo_item_id, kind (`gross`/`tare`), weight_kg, source (`manual`/`scale`), scale_device_id (NULL), ticket_number, ticket_attachment_id, recorded_by, recorded_at | În Faza 3 doar `manual` |
| `cargo_documents` | id, transport_id, cargo_item_id (opțional), doc_type (`aviz`/`bon_cantar`/`factura`/`anexa`/`altul`), number, attachment_id | |

### 3.6 Prețuri comerciale (Modul D) – Faza 3

| Tabelă | Coloane principale | Constrângeri / note |
|---|---|---|
| `commercial_prices` | id, partner_id, category_id, current_version_id | UNIQUE(partner_id, category_id) – „fișa” de preț |
| `price_versions` | id, commercial_price_id, version_no, price, currency, unit, negotiated_at, valid_from, valid_to, negotiator_user_id, status (`draft`/`pending_approval`/`approved`/`rejected`/`superseded`), approved_by, approved_at, notes | **Nu se fac UPDATE pe preț după aprobare**; o modificare = versiune nouă. Constrângere de excludere (`EXCLUDE USING gist`) ca să nu existe două versiuni aprobate suprapuse în timp pentru aceeași fișă. CHECK `approved_by <> negotiator_user_id` |
| `transport_price_snapshots` | id, transport_id, cargo_item_id, price_version_id, price, currency, unit, estimated_value, flag (`ok`/`missing`/`expired`/`unapproved`) | Prețul aplicat se „îngheață” la momentul calculului |

#### Implementare Faza 3 – abateri față de propunere (decise la implementare)

- `cargo_documents` nu e tabelă separată: avizele și bonurile sunt în `attachments` (scopuri `document`, `ticket_origin`, `ticket_destination`), iar bonul fiecărei linii e legat prin `cargo_items.ticket_attachment_id`. Acceptă poză, PDF sau Excel (tip detectat după conținut).
- Liniile de marfă nu au stare `rejected`: la respingerea documentației revin în `draft` și se pot corecta.
- O linie cântărită nu se șterge (cântăririle sunt dovadă, `weighing_records` e append-only); se corectează, iar fiecare valoare nouă rămâne în istoric.
- Prețul propus intră direct în `pending_approval` (starea `draft` rămâne rezervată); o singură versiune poate aștepta aprobarea pe fișă.
- La aprobare, versiunile aprobate care se suprapun în timp devin `superseded`; o versiune `superseded` se aplică în continuare pentru datele pe care nicio versiune mai nouă nu le acoperă.
- Verificarea la destinație compară **greutatea netă totală** primită cu suma neturilor de la plecare (`delivery_verifications.received_net_weight / expected_net_weight / difference_kg / difference_pct`); `delivery_received_items` pe linie rămâne pentru când destinația cântărește pe categorii.
- Pragurile de alertă sunt configurabile: `CCC_WEIGHT_TOLERANCE_PCT=0.5`, `CCC_WEIGHT_TOLERANCE_KG=50` (se aplică limita mai strictă).

### 3.7 Aprobări (transversal)

| Tabelă | Coloane principale | Note |
|---|---|---|
| `approvals` | id, entity_type, entity_id, approval_type (`documentation`/`price`/`departure`/`property_removal`/`incident_closure`/`visitor_exception`), requested_by, requested_at, decided_by, decided_at, decision (`pending`/`approved`/`rejected`), comment | CHECK `decided_by <> requested_by`; aprobarea se acceptă doar online (fără `Idempotency-Key` reutilizat din coada offline) |

### 3.8 Poartă: vizitatori și vehicule (Modul F) – Faza 4

| Tabelă | Coloane principale | Note GDPR |
|---|---|---|
| `visitors` | id, full_name, company, id_document_last4 (opțional, configurabil), created_at | Fără copie de act de identitate, fără biometrie |
| `visitor_vehicles` | id, registration, description | |
| `visits` | id, code, visitor_id, visitor_vehicle_id, purpose, host_user_id (persoana vizitată), entry_at, exit_at, authorization_status (`pending`/`authorized`/`refused`), authorized_by, guard_user_id | Index pe `exit_at IS NULL` („cine e înăuntru acum”) |
| `vehicle_access_exceptions` | id, employee_user_id, vehicle_registration, reason, valid_from, valid_to, approved_by | Excepții pentru mașini personale ale angajaților |

Retenție: datele personale ale vizitatorilor se anonimizează automat după un termen configurabil (decis: 90 de zile), păstrând înregistrarea statistică.

### 3.9 Ieșiri de bunuri (Modul G) – Faza 4

| Tabelă | Coloane principale | Constrângeri |
|---|---|---|
| `property_removal_requests` | id, code, requested_by, reason, status (`draft`/`pending_approval`/`approved`/`rejected`/`gate_checked`/`completed`/`cancelled`), approved_by, approved_at, approval_evidence_attachment_id, gate_checked_by, gate_checked_at | CHECK `approved_by <> requested_by`; `gate_checked_by <> requested_by`; nu se poate ajunge `completed` fără `approved` |
| `property_removal_items` | id, request_id, description, category, quantity, unit | |
| Fotografii | prin `attachments` cu `purpose` = `before_departure` / `at_gate` | ambele obligatorii pentru `completed` |

### 3.10 Pază (Modul H) – Faza 4

| Tabelă | Coloane principale | Note |
|---|---|---|
| `security_posts` | id, name (ex. „Poarta principală”) | |
| `shift_templates` | id, name, start_time, end_time | ex. 07–19, 19–07 |
| `security_shifts` | id, post_id, planned_user_id, planned_start, planned_end, actual_user_id, actual_start, actual_end, status (`planned`/`active`/`completed`/`missed`/`uncovered`), handover_from_shift_id, handover_notes | Index pe interval; job care marchează `missed`/`uncovered` |
| `security_logs` | id, shift_id, user_id, logged_at, kind (`round`/`observation`/`gate_event`/`handover`/`other`), text | Append-only |

Acoperirea reală = suma intervalelor `actual_start–actual_end` raportată la 24h × 7; golurile generează alertă și incident `missing_shift`.

### 3.11 Incidente (Modul I) – Faza 4

| Tabelă | Coloane principale | Note |
|---|---|---|
| `incidents` | id, code, category (`seal_mismatch`/`seal_damaged`/`weight_discrepancy`/`missing_documents`/`unauthorized_visitor`/`unauthorized_vehicle`/`unapproved_removal`/`missing_delivery_verification`/`missing_shift`/`other`), severity, description, source_entity_type, source_entity_id, auto_generated, responsible_user_id, investigator_user_id, status (`open`/`under_investigation`/`awaiting_approval`/`resolved`/`closed`), resolution_notes, version | |
| `incident_status_history` | id, incident_id, from_status, to_status, changed_by, changed_at, note | Append-only |
| `incident_cctv_refs` | id, incident_id, camera_label, from_ts, to_ts, nvr_reference, added_by | Doar referințe, fără video (viitor) |

### 3.12 Fișiere, notificări, audit (transversal)

| Tabelă | Coloane principale | Note |
|---|---|---|
| `attachments` | id, entity_type, entity_id, purpose, storage_backend, storage_key, original_filename, mime_type, size_bytes, sha256, client_sha256, uploaded_by, uploaded_at (server), client_captured_at (informativ), exif_json | Originalul nu se modifică niciodată; UNIQUE(storage_key) |
| `notifications` | id, user_id, type, title_key, params_json, entity_type, entity_id, created_at, read_at, push_sent_at, push_status | Istoric |
| `audit_events` | id BIGSERIAL, occurred_at (server), actor_user_id, actor_roles TEXT[], action, entity_type, entity_id, operation_code, before_json, after_json, ip, user_agent, request_id, prev_hash, hash | Append-only + lanț de hash-uri |
| `jobs` | id, kind, payload, run_at, attempts, locked_at, status, last_error | Coadă worker (`SELECT … FOR UPDATE SKIP LOCKED`) |

#### Implementare Faza 4 – abateri față de propunere (decise la implementare)

- **Vizitatori:** numărul auto se păstrează direct în `visits.vehicle_registration` (fără tabel `visitor_vehicles`). Autorizarea nu e necesară pentru scopul „livrare/ridicare marfă” (configurabil, `CCC_VISIT_PURPOSES_WITHOUT_AUTHORIZATION`); pentru celelalte scopuri persoana vizitată e obligatorie, iar autorizarea o dă altcineva decât paznicul care a înregistrat intrarea, doar online. Statusul `not_required` a fost adăugat.
- **GDPR:** numele vizitatorilor nu ajung în jurnalul de audit (doar coduri și id-uri). Job-ul de retenție anonimizează vizitatorul („Vizitator anonimizat”) și șterge numărul auto și notele vizitelor după 90 de zile de la ultima ieșire; vizitele rămân pentru statistici.
- **Excepții vehicule:** orice angajat poate cere o excepție pentru mașina proprie (fără permisiune nouă); aprobă `vehicle_exception.approve`, dar nu pentru propria mașină. Statusuri: `pending`/`approved`/`rejected`/`revoked`.
- **Ieșiri de bunuri:** fără status separat `gate_checked` – verificarea conformă la poartă duce direct la `completed` (cu `gate_checked_by/at`). Neconcordanța deschide incident `unapproved_removal`, iar cererea rămâne `approved` (bunurile nu ies). Fotografiile au `purpose` = `removal_before` / `removal_gate`.
- **Ture:** fără tabel `shift_templates` – programele 07–19, 19–07, 07–15 sunt preseturi în interfață. Status `uncovered` înlocuit de raportul de acoperire: golurile de planificare se văd înainte de începerea săptămânii; tura planificată și neîncepută la 15 minute devine `missed` și deschide incident `missing_shift` creat de sistem (`incidents.reported_by` = NULL). Tura poate fi începută cu 30 de minute înainte; preluarea cere confirmarea notelor de predare ale turei anterioare.
- **Incidente:** investigatorul (`investigator_user_id`) nu poate fi cine a raportat sau responsabilul; aprobarea rezolvării de către management închide direct incidentul (fără pas separat `resolved`). Referințele CCTV (`incident_cctv_refs`) rămân pentru o fază ulterioară; nu se simulează integrarea CCTV.
- **Worker:** serviciul `worker` din Docker Compose rulează `python -m app.worker` la 5 minute (ture neîncepute, retenție vizitatori).

## 4. Corespondență cu lista din specificație

Toate entitățile cerute (users, roles, permissions, partners, transports, vehicles, cargo_categories, cargo_items, cargo_documents, seals, seal_verifications, weighing_records, commercial_prices, price_versions, approvals, deliveries, delivery_verifications, visitors, visitor_vehicles, property_removal_requests, property_removal_items, security_shifts, security_logs, incidents, attachments, notifications, audit_events) sunt acoperite. Tabele **adăugate** față de listă: `role_permissions`, `user_roles`, `user_permission_overrides`, `sessions`, `push_subscriptions`, `idempotency_keys`, `partner_locations`, `transport_status_history`, `delivery_received_items`, `transport_price_snapshots`, `visits`, `vehicle_access_exceptions`, `security_posts`, `shift_templates`, `incident_status_history`, `incident_cctv_refs`, `jobs`.

`visits` este separat de `visitors` ca aceeași persoană să poată reveni fără a reintroduce datele și ca retenția să se aplice pe persoană.

## 5. Audit append-only – cum îl protejăm

1. Aplicația se conectează cu un rol PostgreSQL `app_rw` care are pe `audit_events` și pe tabelele `*_history` doar `INSERT` și `SELECT` (fără `UPDATE`, `DELETE`, `TRUNCATE`).
2. Trigger `BEFORE UPDATE OR DELETE` care aruncă excepție (protecție și pentru greșeli de cod).
3. Migrațiile rulează cu un rol separat `app_migrator`; nimeni din aplicație nu folosește rolul `postgres`.
4. Fiecare eveniment conține `hash = sha256(prev_hash || conținut)` – orice modificare manuală directă în DB rupe lanțul și este detectată de un job zilnic de verificare.
5. Scrierea evenimentului de audit se face **în aceeași tranzacție** cu operațiunea de business.

## 6. Date de test

- Script de seed (`make seed`) cu parteneri, angajați, vehicule și prețuri **fictive** (ex. „Reciclare Demo SRL”, „Metal Test SA”, numere B-01-TST). Fără nume reale de parteneri sau prețuri reale.
- Notă: specificația menționează parteneri reali (Ragmet, RRY). În depozitul public **nu vom pune** prețuri, contacte sau documente ale acestora; numele lor vor fi introduse doar în baza de date de producție.
