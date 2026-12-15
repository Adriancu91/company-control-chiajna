# 01 – Arhitectura sistemului

Stadiu: **propunere Faza 0 – în așteptarea aprobării**.

## 1. Principii directoare

1. **Control operațional, nu gestiune de stoc.** Sistemul urmărește *operațiuni* (transporturi, sigilii, cântăriri, ieșiri de bunuri, vizite, ture, incidente), nu solduri de stoc.
2. **Migration-first.** Aceeași imagine Docker rulează în cloud-ul de test și pe serverul fizic din Chiajna. Diferențele sunt doar în variabile de mediu.
3. **Backend-ul este singura sursă de adevăr.** Permisiunile, tranzițiile de stare, aprobările și calculul greutăților/valorilor se validează exclusiv pe server. Frontend-ul doar ascunde ce nu e permis.
4. **Nimic nu se pierde, nimic nu se suprascrie.** Fișierele originale se păstrează, prețurile au versiuni, statusurile au istoric, auditul este append-only.
5. **Simplu pentru teren.** Ecrane mobile cu butoane mari, cel mult 3–4 pași pentru operațiunile de la poartă și de la camion.
6. **Fără dependență de un furnizor.** Nu folosim servicii proprietare (Firebase, Cognito, Supabase Auth etc.) în logica de business.

## 2. Vedere de ansamblu

```mermaid
flowchart LR
  subgraph Client["Telefon / PC (PWA)"]
    UI[React + TypeScript]
    SW[Service Worker\nWorkbox]
    IDB[(IndexedDB\nciorne + coadă upload)]
    UI <--> IDB
    SW <--> IDB
  end

  subgraph Server["Server (cloud test sau Chiajna)"]
    RP[Reverse proxy\nCaddy – HTTPS]
    API[FastAPI\nREST /api/v1]
    WK[Worker\njoburi asincrone]
    DB[(PostgreSQL 16+)]
    ST[(Stocare fișiere\nlocal FS sau S3-compatibil)]
  end

  UI -- HTTPS JSON --> RP --> API
  UI -- upload fișiere --> RP
  API --> DB
  API --> ST
  WK --> DB
  WK --> ST
  WK -- Web Push VAPID --> PushSvc[(Servicii push\nApple / Google / Mozilla)]
  PushSvc --> SW
```

### Componente

| Componentă | Tehnologie | Responsabilitate | Portabilitate |
|---|---|---|---|
| Frontend | React 18+, TypeScript, Vite, `vite-plugin-pwa` (Workbox), React Router, TanStack Query, Dexie (IndexedDB), i18next | UI mobil, ciorne offline, coadă de sincronizare, cameră | Fișiere statice servite de Caddy |
| Backend API | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (sincron, psycopg 3 – suficient pentru volumul estimat și mai simplu de testat), Alembic | Autentificare, autorizare, reguli de business, mașini de stare | Container Docker |
| Worker | Același cod Python, proces separat (coadă în PostgreSQL, fără Redis la început) | Notificări push, rapoarte PDF/Excel, alerte de tură, hash-uri, miniaturi | Container Docker |
| Bază de date | PostgreSQL 16+ | Date operaționale, audit append-only | Container sau serviciu gestionat |
| Stocare fișiere | Interfață `StorageBackend` cu 2 implementări: `LocalFileStorage` și `S3Storage` | Originale + miniaturi, hash SHA-256 | Local pe serverul Chiajna, S3-compatibil în cloud |
| Reverse proxy | Caddy 2 | HTTPS automat (Let's Encrypt), headere de securitate, limite de upload | Identic peste tot |
| Notificări | Web Push standard (VAPID) prin `pywebpush` | Notificări fără date sensibile pe ecranul blocat | Standard deschis, fără Firebase |
| Monitorizare | Endpoint `/healthz`, loguri JSON, Uptime Kuma (opțional), Prometheus metrics (opțional, Faza 7) | Sănătate și alerte | Containere opționale |

### Notă despre stocarea S3

MinIO Community Edition a intrat în regim de mentenanță/arhivare la finalul lui 2025, deci **nu îl alegem ca dependență**. Codul vorbește prin protocolul S3, iar implementarea se alege per mediu:

- **Cloud de test:** object storage S3-compatibil al furnizorului de hosting (ex. Hetzner Object Storage) sau un container Garage.
- **Server Chiajna:** implicit `LocalFileStorage` pe un volum dedicat (cel mai simplu de salvat cu backup); opțional Garage/SeaweedFS dacă se dorește S3 local.

## 3. Structura repository-ului (țintă după Faza 1)

```
company-control-chiajna/
├── backend/
│   ├── app/
│   │   ├── core/          # config, securitate, i18n, erori
│   │   ├── auth/          # login, sesiuni, MFA
│   │   ├── rbac/          # roluri, permisiuni, dependențe FastAPI
│   │   ├── audit/         # evenimente append-only
│   │   ├── storage/       # StorageBackend (local / s3)
│   │   ├── modules/
│   │   │   ├── transports/   # Modul A + E
│   │   │   ├── seals/        # Modul B
│   │   │   ├── cargo/        # Modul C (+ interfață cântar)
│   │   │   ├── pricing/      # Modul D
│   │   │   ├── gate/         # Modul F (vizitatori, vehicule)
│   │   │   ├── removals/     # Modul G
│   │   │   ├── security/     # Modul H (ture, jurnal)
│   │   │   ├── incidents/    # Modul I
│   │   │   ├── dashboard/    # Modul J + rapoarte
│   │   │   └── notifications/# Modul K
│   │   └── workers/
│   ├── migrations/        # Alembic (versionate)
│   └── tests/
├── frontend/
│   ├── src/ (features/, components/, offline/, i18n/ro, i18n/en)
│   └── tests/
├── infra/
│   ├── compose/           # docker-compose.base.yml + profile
│   ├── caddy/
│   └── scripts/           # backup, restore, install
├── docs/
│   ├── architecture/
│   ├── adr/
│   └── user/ (ro, en)
└── .github/workflows/
```

Backend-ul este un **monolit modular**: un singur serviciu, module cu granițe clare (fiecare modul are propriile rute, scheme, servicii și teste). Pentru 1–5 transporturi pe zi, microserviciile ar adăuga doar complexitate operațională pe serverul din Chiajna.

## 4. API

- REST JSON sub `/api/v1`, documentat automat OpenAPI 3.1 (`/api/docs` disponibil doar autentificat în test, dezactivat în producție).
- Clientul TypeScript se generează din OpenAPI (`openapi-typescript`) ca frontend-ul și backend-ul să nu se desincronizeze.
- Toate operațiunile de creare acceptă antetul **`Idempotency-Key`** (UUID generat pe telefon) pentru a preveni dublurile la re-trimitere.
- Entitățile editabile au câmpul **`version`** (optimistic locking). O modificare cu versiune veche primește `409 Conflict` și utilizatorul vede diferențele.
- Tranzițiile de stare sunt endpoint-uri explicite (`POST /transports/{id}/actions/approve-departure`), nu `PATCH status=...`. Fiecare acțiune verifică permisiunea, starea curentă, precondițiile și regula „nu îți aprobi propria operațiune”.
- Paginare cursor, filtrare prin query params, erori în format RFC 9457 (`application/problem+json`) cu cod de eroare traductibil.

## 5. Autentificare și sesiuni

- Conturi individuale, login cu utilizator + parolă. Parole hash-uite cu **Argon2id** (`argon2-cffi`).
- **MFA opțional TOTP** (aplicație Authenticator); poate fi impus per rol (recomandat obligatoriu pentru Administrator și Management).
- Token de acces JWT scurt (10–15 min) ținut în memorie + **refresh token rotativ** în cookie `HttpOnly; Secure; SameSite=Strict`, stocat hash-uit în DB ca să poată fi revocat. Protecție CSRF pe endpoint-ul de refresh.
- Blocare progresivă după încercări eșuate, rate limiting pe login, suspendare cont din admin (revocă imediat toate sesiunile).
- Autentificarea este un modul intern, nu un serviciu extern, ca să meargă identic offline-de-internet pe serverul din Chiajna (rețea locală). Se poate adăuga ulterior OIDC (ex. Keycloak) fără schimbarea modelului de permisiuni.

## 6. Autorizare (RBAC configurabil)

- Permisiuni atomice (`transport.create`, `seal.verify`, `price.approve` …) – vezi [03-permisiuni.md](03-permisiuni.md).
- Rolurile sunt **seturi editabile de permisiuni**. Un utilizator poate avea mai multe roluri, iar administratorul poate acorda/retrage permisiuni individuale (override), independent de titlul postului.
- Verificarea se face pe server printr-o dependență FastAPI `require(permission)` plus reguli de context (proprietar, separarea funcțiilor).
- **Separarea funcțiilor (SoD)** este o regulă de business ne-configurabilă: cine a creat/solicitat o operațiune nu o poate aproba. Se verifică pe server și prin constrângeri în DB acolo unde se poate.

## 7. Funcționare offline

Detaliat în [04-fluxuri.md §8](04-fluxuri.md#8-sincronizare-offline). Pe scurt:

- Ciornele și fotografiile se salvează local în IndexedDB **înainte** de orice încercare de trimitere.
- Coadă de upload cu reîncercare exponențială, `Idempotency-Key` per operațiune și hash SHA-256 calculat pe telefon (serverul îl recalculează și compară).
- Indicator permanent de sincronizare („3 elemente în așteptare”) și ecran cu lista elementelor neîncărcate. Nimic nu se șterge local până nu primește confirmare de la server.
- **Aprobările, autorizarea plecării și verificarea sigiliului la destinație cer conexiune.** Butoanele respective sunt dezactivate offline, cu mesaj clar.
- Limitare iOS cunoscută: Safari poate șterge datele site-urilor neinstalate după inactivitate; de aceea aplicația cere instalarea pe ecranul principal (PWA) și avertizează utilizatorul dacă are elemente nesincronizate.

## 8. Fișiere și dovezi foto

- Upload prin API (multipart), validare: tip MIME real (magic bytes), extensie permisă (JPEG, PNG, HEIC, PDF, XLSX), dimensiune maximă configurabilă, nume de fișier generat pe server (UUID).
- Se calculează **SHA-256** pe server; originalul se păstrează neschimbat, iar pentru afișare se generează o miniatură separată.
- Metadatele EXIF se păstrează în original dar **nu sunt prezentate ca dovadă de autenticitate**. Dovada procedurală este: utilizator autentificat + timestamp de server + hash + jurnal de audit.
- Fișierele se servesc doar prin API, după verificarea permisiunii (URL-uri semnate pe termen scurt pentru S3), niciodată din directoare publice.
- Fotografierea se face direct din aplicație (`<input capture>` / `getUserMedia`). Pentru sigilii se poate impune captura din cameră (nu din galerie) – limitare: browserul nu poate garanta 100% acest lucru, deci se bazează pe procedură + audit.

## 9. Notificări

- Web Push standard (VAPID). Pe Android funcționează în Chrome; pe **iPhone doar dacă PWA-ul este adăugat pe ecranul principal (iOS 16.4+)**.
- Conținutul notificării este generic („Ai o aprobare în așteptare – TR-2027-0042”), fără prețuri, cantități sau nume de persoane. Detaliile se văd doar după deschiderea aplicației autentificate.
- Istoric complet în tabela `notifications` + centru de notificări în aplicație (fallback când push-ul nu e disponibil).

## 10. Integrări viitoare (doar interfețe, fără simulare)

- **Cântar electronic:** interfața `ScaleAdapter` și tabela `weighing_records.source` (`manual` | `scale`). În Faza 3 se implementează doar sursa `manual`. Integrarea reală se face după alegerea modelului de cântar.
- **CCTV / NVR (ONVIF):** CCTV-ul funcționează independent. Aplicația va putea stoca doar *referințe* la evenimente (cameră, interval orar) atașate unui incident și, ulterior, link securizat către NVR pentru utilizatori autorizați. Nu se stochează video în aplicație; retenția video rămâne în NVR. Detalii în [06-deployment.md](06-deployment.md#cctv).

## 11. Profiluri de configurare

| Profil | Scop | Bază de date | Stocare | Date |
|---|---|---|---|---|
| `development` | Laptop dezvoltator | Postgres în Docker | Local FS | Seed fictiv |
| `testing` | CI (GitHub Actions) | Postgres efemer | Local FS temporar | Fixture-uri de test |
| `staging` | Cloud de test cu URL HTTPS | Postgres dedicat | S3-compatibil | **Doar date fictive** |
| `production` | Server Chiajna | Postgres local | Local FS (volum dedicat) | Date reale |

Toate setările vin din variabile de mediu validate la pornire (`pydantic-settings`). Aplicația refuză să pornească în `production` dacă lipsesc secrete, dacă `DEBUG` este activ sau dacă cheia JWT este cea din exemplu.

## 12. Decizii arhitecturale (ADR)

Deciziile importante sunt documentate în [`docs/adr/`](../adr/).
