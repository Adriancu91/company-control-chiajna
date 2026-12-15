# Faza 0 – Rezumat și decizii pentru aprobare

Data: 15 decembrie 2026 · Stadiu: **în așteptarea aprobării**. Nu s-a început implementarea.

## Ce am găsit în depozit

Depozitul `company-control-chiajna` era **public și complet gol** (fără commit-uri, fără ramura `main`). Am creat ramura `main` cu un commit inițial minim (`README.md`, `.gitignore` extins pentru secrete și date reale) ca să putem lucra prin Pull Request-uri. Restul documentației este pe o ramură de feature, în PR.

## Documente

| # | Document | Conținut |
|---|---|---|
| 1 | [Arhitectura](architecture/01-arhitectura.md) | Componente, stack, API, autentificare, RBAC, offline, fișiere, notificări, profiluri |
| 2 | [Baza de date](architecture/02-baza-de-date.md) | Diagrama entităților, ~45 tabele pe module, constrângeri, audit append-only |
| 3 | [Permisiuni](architecture/03-permisiuni.md) | Permisiuni atomice, matricea pe 8 roluri, reguli fixe de separare a funcțiilor |
| 4 | [Fluxuri](architecture/04-fluxuri.md) | Mașini de stare: transport, sigiliu, preț, ieșire bunuri, incident; poartă; ture; sincronizare offline |
| 5 | [Wireframe-uri](architecture/05-wireframes.md) | 8 ecrane mobile cheie, navigație pe rol, sistem vizual |
| 6 | [Deployment](architecture/06-deployment.md) | Test în cloud, CI/CD și scanări, server Chiajna, backup 3-2-1, migrare, CCTV, GDPR |
| 7 | [Roadmap](architecture/07-roadmap.md) | Fazele 1–7, livrabile verificabile, ponderi, riscuri |
| – | [ADR-uri](adr/) | 5 decizii arhitecturale documentate |

## Decizii-cheie propuse

1. **Monolit modular** FastAPI + PostgreSQL + worker în același cod; fără Redis la început.
2. **PWA React + TypeScript** cu IndexedDB pentru ciorne și coadă de upload; aprobările doar online.
3. **Autentificare internă** (Argon2id, MFA TOTP opțional), fără furnizor extern.
4. **Stocare fișiere portabilă**: disc local pe serverul Chiajna, S3-compatibil în test (MinIO exclus – a intrat în mentenanță).
5. **Mediu de test pe VPS în UE cu aceeași rețetă Docker Compose** ca producția.
6. **Notificări Web Push standard** (fără Firebase), fără date sensibile pe ecranul blocat.
7. **Audit append-only** protejat la nivel de drepturi PostgreSQL, trigger și lanț de hash-uri.

## Ce am nevoie de la tine

1. **Aprobarea arhitecturii** (sau modificări).
2. ~~Server de producție~~ – **decis**: GitHub public cu date fictive până la gata de folosit, apoi server propriu de tip workstation (existent + unul nou asemănător, propus ca rezervă/backup).
2b. ~~Hosting de test~~ – **decis**: VPS mic în UE cu Docker Compose, doar date fictive (contul se deschide la Faza 1).
3. **Domeniu** pentru URL-ul de test (ex. `control-test.<domeniul-firmei>.ro`).
4. **Protecția ramurii `main`** și **Secret Scanning + Push Protection** din setările GitHub (doar proprietarul le poate activa; îți dau pașii exacți la Faza 1).
5. **Praguri implicite** (le poți schimba oricând din admin): diferență de greutate **decis: 0,5% sau max. 50 kg, oricare e atinsă prima → incident + evidențiere**; retenție date vizitatori **decis: 90 de zile**; alertă tură neîncepută **decis: după 15 minute**.
6. **Limba documentației**: propun documentația tehnică în română, iar codul și numele din baza de date în engleză.

## Progres

- Progres general estimat: **5%** (Faza 0 din roadmap, ponderată).
- Teste rulate: **0** – Faza 0 este doar documentație; nu există cod de testat.
- Următorul pas după aprobare: **Faza 1 – Fundație**.
