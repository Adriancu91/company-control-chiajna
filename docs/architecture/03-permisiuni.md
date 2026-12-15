# 03 – Roluri și matricea de permisiuni

Stadiu: **propunere Faza 0 – în așteptarea aprobării**.

## 1. Model

- **Permisiune** = acțiune atomică pe un modul (`modul.acțiune`). Lista de permisiuni este definită în cod (nu se pot inventa din UI), dar **atribuirea lor este configurabilă**.
- **Rol** = set de permisiuni, editabil de Administrator. Rolurile de mai jos sunt doar setul inițial implicit.
- **Override per utilizator** = `grant` sau `deny` pe o permisiune anume (ex. un recepționer care are voie și să aprobe documentație). `deny` câștigă.
- **Domeniu (scope)** pentru unele permisiuni: `own` (doar operațiunile proprii/atribuite) sau `all`.
- **Reguli fixe, ne-configurabile (separarea funcțiilor):**
  1. Nimeni nu aprobă o operațiune pe care a creat-o / solicitat-o / negociat-o.
  2. Cine a montat sigiliul nu îl verifică la plecare.
  3. Paznicul nu poate aproba o ieșire de bunuri solicitată de el însuși și nu poate face verificarea la poartă pentru propria cerere.
  4. Investigatorul unui incident nu poate fi persoana responsabilă de incident.
  5. Nimeni (nici Administratorul) nu poate modifica sau șterge audit și istoric.
  6. Administratorul nu își poate elimina singur ultima permisiune de administrare (protecție anti-blocare).

## 2. Lista de permisiuni

| Modul | Permisiuni |
|---|---|
| Utilizatori & admin | `user.read`, `user.manage`, `role.manage`, `settings.manage`, `nomenclature.manage` (parteneri, vehicule, categorii) |
| Transporturi (A) | `transport.read`, `transport.create`, `transport.edit`, `transport.assign`, `transport.cancel`, `transport.submit`, `transport.gate_exit` (confirmare ieșire pe poartă) |
| Sigilii (B) | `seal.register`, `seal.photo`, `seal.verify_origin`, `seal.verify_destination` |
| Marfă (C) | `cargo.read`, `cargo.edit`, `cargo.weigh`, `cargo.submit`, `cargo.approve` |
| Prețuri (D) | `price.read`, `price.propose`, `price.approve`, `price.read_value` (vede valoarea estimată a transportului) |
| Livrare (E) | `delivery.announce`, `delivery.verify`, `delivery.confirm` |
| Aprobări | `departure.approve`, `documentation.approve` |
| Poartă (F) | `visitor.register`, `visitor.read`, `visitor.authorize`, `visitor.read_id` (poza buletinului, Faza 5B), `vehicle_exception.approve` |
| Ieșiri bunuri (G) | `removal.request`, `removal.approve`, `removal.gate_check`, `removal.read` |
| Pază (H) | `shift.read`, `shift.manage` (planificare), `shift.start_end` (propria tură), `security_log.write` |
| Incidente (I) | `incident.report`, `incident.read`, `incident.investigate`, `incident.approve_closure` |
| Amplasament și stoc (Faza 5) | `site.read` (amplasament, jurnalul zilei), `stock.read`, `stock.manage`, `reception.manage` (fișe de recepție), `treatment.operate`, `day.close` |
| Dashboard (J) | `dashboard.view`, `report.export` |
| Audit (L) | `audit.read` |
| Fișiere | `attachment.upload`, `attachment.read` (filtrat după accesul la entitatea-părinte) |

## 3. Matricea implicită

Legendă: ✅ = permis (toate) · 👤 = doar operațiuni proprii/atribuite · — = nu

| Permisiune | Admin | Manager logistică | Recepționer | Negociator comercial | Șofer | Agent pază | Reprezentant livrare | Aprobator management |
|---|---|---|---|---|---|---|---|---|
| `user.manage`, `role.manage`, `settings.manage` | ✅ | — | — | — | — | — | — | — |
| `nomenclature.manage` | ✅ | ✅ | — | ✅ (doar parteneri) | — | — | — | — |
| `transport.read` | ✅ | ✅ | ✅ | ✅ | 👤 | ✅ (doar azi, fără valori) | 👤 | ✅ |
| `transport.create` / `edit` / `assign` | ✅ | ✅ | — | — | — | — | — | — |
| `transport.cancel` | ✅ | ✅ | — | — | — | — | — | ✅ |
| `transport.gate_exit` | ✅ | — | — | — | — | ✅ | — | — |
| `seal.register` / `seal.photo` | ✅ | ✅ | — | — | 👤 | — | — | — |
| `seal.verify_origin` | ✅ | ✅ | — | — | — | ✅ | — | — |
| `seal.verify_destination` | ✅ | — | — | — | — | — | 👤 | — |
| `cargo.edit` / `cargo.weigh` / `cargo.submit` | ✅ | ✅ | ✅ | — | — | — | — | — |
| `cargo.approve` / `documentation.approve` | ✅ | ✅ | — | — | — | — | — | ✅ |
| `price.read` | ✅ | ✅ | — | ✅ | — | — | — | ✅ |
| `price.propose` | ✅ | — | — | ✅ | — | — | — | — |
| `price.approve` | ✅ | — | — | — | — | — | — | ✅ |
| `price.read_value` | ✅ | ✅ | — | ✅ | — | — | — | ✅ |
| `delivery.announce` | ✅ | ✅ | — | — | — | — | — | — |
| `delivery.verify` / `delivery.confirm` | ✅ | — | — | — | — | — | 👤 | — |
| `departure.approve` | ✅ | ✅ | — | — | — | — | — | ✅ |
| `visitor.register` / `visitor.read` | ✅ | — | ✅ (doar citire) | — | — | ✅ | — | ✅ (citire) |
| `visitor.authorize` | ✅ | ✅ | ✅ | — | — | — | — | ✅ |
| `visitor.read_id` | ✅ | — | — | — | — | — | — | ✅ |
| `vehicle_exception.approve` | ✅ | — | — | — | — | — | — | ✅ |
| `removal.request` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `removal.approve` | ✅ | — | — | — | — | — | — | ✅ |
| `removal.gate_check` | ✅ | — | — | — | — | ✅ | — | — |
| `shift.manage` | ✅ | — | — | — | — | — | — | ✅ |
| `shift.start_end` / `security_log.write` | — | — | — | — | — | 👤 | — | — |
| `incident.report` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `incident.read` | ✅ | ✅ | 👤 | 👤 | 👤 | 👤 | 👤 | ✅ |
| `incident.investigate` | ✅ | ✅ | — | — | — | — | — | ✅ |
| `incident.approve_closure` | ✅ | — | — | — | — | — | — | ✅ |
| `site.read` | ✅ | ✅ | ✅ | — | — | ✅ | — | ✅ |
| `stock.read` | ✅ | ✅ | ✅ | ✅ | — | — | — | ✅ |
| `stock.manage` / `reception.manage` / `treatment.operate` | ✅ | ✅ | ✅ | — | — | — | — | — |
| `day.close` | ✅ | ✅ | — | — | — | — | — | ✅ |
| `dashboard.view` | ✅ | ✅ | — | ✅ (secțiunea comercială) | — | — | — | ✅ |
| `report.export` | ✅ | ✅ | — | ✅ | — | — | — | ✅ |
| `audit.read` | ✅ | — | — | — | — | — | — | ✅ |

### Observații de proiectare

- **Administratorul** are vizibilitate completă dar este supus acelorași reguli SoD: nu își aprobă propriile operațiuni. Recomandăm ca administratorul tehnic să nu fie și aprobator operațional.
- **Paznicul** vede transporturile zilei (ca să verifice ieșirea la poartă), dar **fără prețuri și valori**.
- **Șoferul** vede doar transporturile atribuite lui, fără prețuri.
- **Prețurile** sunt vizibile doar rolurilor comerciale și de management; serializarea API exclude câmpurile de preț pentru cine nu are `price.read` / `price.read_value` (nu doar UI-ul le ascunde).
- Cine poate aproba plecarea (`departure.approve`) trebuie să fie altcineva decât `responsible_user_id` al transportului.

## 4. Cum se testează

Pentru fiecare endpoint există un test parametrizat „matrice”: fiecare rol implicit × fiecare acțiune ⇒ cod HTTP așteptat (200/403). Matricea de mai sus este sursa acestor teste; o modificare de permisiuni implicite fără actualizarea testului pică CI-ul.
