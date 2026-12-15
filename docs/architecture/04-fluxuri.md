# 04 – Fluxuri operaționale și mașini de stare

Stadiu: **propunere Faza 0 – în așteptarea aprobării**.

Toate tranzițiile de mai jos sunt validate pe server. Fiecare tranziție scrie: rândul de istoric, evenimentul de audit și (dacă e cazul) notificări – în aceeași tranzacție.

## 1. Transport de ieșire (Modul A + B + C + D + E)

```mermaid
stateDiagram-v2
  [*] --> draft: Manager logistică creează
  draft --> pending_documentation: atribuie șofer, camion, reprezentant
  pending_documentation --> pending_price_approval: Recepționer trimite marfa + cântăriri + documente
  pending_price_approval --> pending_seal_verification: toate liniile au preț aprobat valabil
  pending_seal_verification --> pending_departure_approval: sigiliu montat + foto + verificat de altă persoană
  pending_departure_approval --> approved_for_departure: Aprobator (≠ responsabil) aprobă ONLINE
  approved_for_departure --> in_transit: paznicul confirmă ieșirea pe poartă
  in_transit --> arrived: reprezentantul confirmă sosirea
  arrived --> reception_verification: verificare sigiliu + cantități la destinație
  reception_verification --> completed: totul corespunde
  reception_verification --> incident_reported: nepotrivire sigiliu / diferență greutate
  incident_reported --> completed: incident închis și aprobat
  draft --> cancelled
  pending_documentation --> cancelled
  pending_price_approval --> cancelled
  pending_seal_verification --> cancelled
  pending_departure_approval --> cancelled
  pending_price_approval --> pending_documentation: documentație respinsă
  pending_departure_approval --> pending_seal_verification: plecare respinsă
```

### Precondiții (gărzi) verificate de server

| Tranziție | Gardă |
|---|---|
| → `pending_documentation` | partener, destinație, camion, șofer, responsabil și reprezentant livrare completate |
| → `pending_price_approval` | ≥ 1 linie de marfă; fiecare linie are brut, tara, net > 0; bon de cântar atașat; documentele obligatorii pe tip de transport atașate |
| → `pending_seal_verification` | fiecare linie are `transport_price_snapshot` cu flag `ok` (preț aprobat și valabil la data transportului). Altfel transportul rămâne blocat și se afișează „preț lipsă / expirat / neaprobat” |
| → `pending_departure_approval` | sigiliu `installed` cu foto + `seal_verification(stage=origin)` cu `verified_by ≠ installed_by`, număr identic, integritate `intact` |
| → `approved_for_departure` | aprobare `departure` cu `decided_by ∉ {created_by, responsible_user_id}`; **cererea vine online**, nu din coada offline |
| → `in_transit` | doar din `approved_for_departure`; paznicul confirmă numărul de înmatriculare la poartă |
| → `completed` | `delivery_verification.result = confirmed`, sigiliu verificat la destinație cu foto, cantități primite introduse, bon de cântar destinație atașat; sau incidentul asociat este `closed` |

### Reguli automate

- **Nepotrivire sigiliu** (număr diferit) sau **sigiliu deteriorat** la destinație ⇒ incident `seal_mismatch` / `seal_damaged` + notificare imediată către management + transport `incident_reported`.
- **Diferență de greutate** peste pragul configurabil ⇒ incident `weight_discrepancy`, evidențiat cu roșu pe transport și în panou, plus notificare către management. Prag decis de Adrian: diferența depășește **0,5% sau 50 kg – oricare limită e atinsă prima** (ex. la 4 000 kg net, alertă de la 20 kg; la 20 000 kg net, alertă de la 50 kg).
- **Transport în `in_transit` de peste X ore** fără verificare la destinație ⇒ incident `missing_delivery_verification`.

## 2. Sigiliu

```mermaid
sequenceDiagram
  actor Sofer as Șofer
  actor Verif as Verificator (pază / logistică)
  actor Rep as Reprezentant livrare
  participant App as Server
  Sofer->>App: Înregistrează nr. sigiliu (unic în sistem)
  Sofer->>App: Fotografie sigiliu montat (obligatorie)
  Verif->>App: Verificare origine: citește numărul, confirmă integritate, foto
  App-->>App: compară numărul + verificator ≠ montator
  Note over App: Transport poate merge la aprobarea plecării
  Rep->>App: La destinație: identifică transportul, introduce nr. citit, integritate, foto
  App-->>App: compară cu nr. original
  alt nepotrivire sau deteriorat
    App-->>App: creează incident automat + notifică managementul
  else corespunde
    App-->>App: sigiliu verified_destination
  end
```

Reprezentantul **introduce numărul citit fizic** – aplicația nu i-l afișează înainte (evită confirmarea „din reflex”).

## 3. Prețuri comerciale

```mermaid
stateDiagram-v2
  [*] --> draft: Negociator propune versiune nouă
  draft --> pending_approval: trimite
  pending_approval --> approved: Aprobator (≠ negociator)
  pending_approval --> rejected
  approved --> superseded: o versiune nouă aprobată o înlocuiește
```

- Prețul aprobat nu se editează; orice schimbare = versiune nouă cu `version_no + 1`.
- La calculul valorii estimate a unui transport se caută versiunea `approved` pentru (partener, categorie) valabilă la `scheduled_at`. Rezultatul se „îngheață” în `transport_price_snapshots`.
- Job zilnic: notifică negociatorul cu 14 zile înainte de expirarea unui preț.

## 4. Vizitator la poartă (≤ 4 atingeri)

1. Paznicul apasă **„Intrare vizitator”**.
2. Caută după nume/firmă (vizitatori recurenți) sau completează: nume, firmă, scop (listă), persoana vizitată (listă), nr. auto (opțional).
3. Apasă **„Înregistrează intrarea”** → ora de server. Dacă scopul cere autorizare, persoana vizitată primește notificare și vizita apare „în așteptare”.
4. La plecare: lista „Înăuntru acum” → **„Ieșire”**.

Vizitator neautorizat sau vehicul neautorizat ⇒ paznicul apasă „Raportează” → incident precompletat.

Mașina personală a unui angajat intră doar dacă există `vehicle_access_exception` valabilă; altfel aplicația afișează „Fără excepție aprobată” și oferă raportarea.

## 5. Ieșire de bunuri (în afara transporturilor)

```mermaid
stateDiagram-v2
  [*] --> draft: Solicitant
  draft --> pending_approval: trimite (descriere, cantitate, foto înainte)
  pending_approval --> approved: Aprobator ≠ solicitant
  pending_approval --> rejected
  approved --> gate_checked: Paznic (≠ solicitant) verifică + foto la poartă
  gate_checked --> completed
  draft --> cancelled
```

Dacă paznicul constată bunuri care ies **fără** cerere aprobată ⇒ incident `unapproved_removal`.

## 6. Ture de pază

- Managementul planifică turele (șabloane 12h/8h). Aplicația calculează golurile de acoperire **înainte** de începerea săptămânii și le marchează.
- Paznicul apasă **„Încep tura”** (verificat: are tură planificată la acel post ± toleranță) și **„Predau tura”** (note de predare + confirmarea celui care preia).
- Job la fiecare 5 minute:
  - tură planificată neîncepută după 15 minute ⇒ alertă `missed` către management;
  - interval fără nicio tură activă ⇒ alertă `uncovered` + incident `missing_shift`.
- Raport de acoperire reală: ore acoperite / ore totale pe zi și pe săptămână. Cu 3 angajați, acoperirea 24/7 (168h/săptămână ≈ 56h/persoană) **nu este garantată** – raportul arată exact golurile.

## 7. Incident

```mermaid
stateDiagram-v2
  [*] --> open: manual sau automat
  open --> under_investigation: se atribuie investigator (≠ responsabil)
  under_investigation --> awaiting_approval: investigator propune rezoluție
  awaiting_approval --> resolved: Aprobator management
  awaiting_approval --> under_investigation: respins
  resolved --> closed
```

Fiecare schimbare = rând în `incident_status_history` + audit. Incidentele nu se șterg.

## 8. Sincronizare offline

```mermaid
sequenceDiagram
  participant UI as Ecran
  participant IDB as IndexedDB
  participant Q as Coadă sincronizare (SW)
  participant API as Server
  UI->>IDB: salvează ciornă + foto (imediat, înainte de rețea)
  UI->>Q: adaugă operațiune {Idempotency-Key, sha256}
  loop până la succes (backoff 2s → 5 min)
    Q->>API: POST cu Idempotency-Key
    alt rețea indisponibilă / 5xx
      Q-->>Q: reîncearcă mai târziu
    else 409 conflict
      Q-->>UI: marchează "conflict – necesită decizie"
    else 201 / 200 (sau răspunsul salvat pt aceeași cheie)
      Q->>IDB: marchează sincronizat, păstrează copia până la confirmarea hash-ului
    end
  end
```

| Operațiune | Offline permis? |
|---|---|
| Ciornă transport, linii marfă, cântăriri manuale | ✅ (se trimit la reconectare) |
| Fotografii și documente | ✅ (coadă, niciodată șterse înainte de confirmare) |
| Înregistrare vizitator / ieșire vizitator | ✅ cu ora de pe telefon marcată „ora client”; serverul păstrează și ora de recepție |
| Jurnal pază, raportare incident | ✅ |
| Aprobări de orice fel, autorizarea plecării, confirmarea plecării pe poartă, verificarea sigiliului la destinație, schimbări de preț | ❌ – cer server online |

Conflicte: dacă entitatea a fost modificată de altcineva între timp (versiune diferită), utilizatorul vede ambele variante și alege; nu se suprascrie nimic automat.
