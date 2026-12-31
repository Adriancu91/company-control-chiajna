# 06 – Strategia de deployment, securitate și migrare

Stadiu: **propunere Faza 0 – în așteptarea aprobării**.

## 1. Un singur artefact, trei locuri

```mermaid
flowchart LR
  Dev[Branch de feature] -->|Pull Request| CI[GitHub Actions\nteste + scanări]
  CI -->|merge în main| Build[Imagini Docker\nversiune = SHA git]
  Build --> Reg[(GitHub Container Registry)]
  Reg -->|deploy automat| Staging[Cloud test\ncontrol-test.domeniu.ro]
  Reg -->|deploy manual, cu tag de release| Prod[Server Chiajna\nUbuntu + Docker Compose]
```

Aceleași imagini (`backend`, `frontend`, `caddy`) rulează în test și în producție. Diferă doar fișierul `.env` (care nu se comite niciodată).

## 2. Stadiul A – mediul de test în cloud

### Recomandare: VPS în UE cu Docker Compose (nu PaaS)

| Variantă | Pro | Contra |
|---|---|---|
| **VPS UE (ex. Hetzner Cloud, Germania/Finlanda) + Docker Compose + Caddy** – recomandat | Identic cu serverul din Chiajna (repetăm migrarea de la început), date în UE, cost mic și previzibil, fără lock-in | Noi administrăm actualizările OS (automatizat cu `unattended-upgrades`) |
| PaaS (Render, Fly.io, Railway) | Mai puțină administrare | Alt mod de deploy decât în producție, risc de dependență, unele regiuni în afara UE |
| Bază de date gestionată separat | Backup gestionat | Încă un furnizor; nu exersăm backup-ul propriu |

Motivul principal: dacă testăm de la început pe **aceeași rețetă Docker Compose** pe care o vom folosi la Chiajna, migrarea din Faza 7 devine o mutare de date, nu o re-arhitectură.

### Ce este nevoie de la companie (decizii pentru Adrian)

1. Un **domeniu** (sau subdomeniu) pentru test, ex. `control-test.<domeniul-firmei>.ro`. Alternativ un domeniu nou dedicat testului.
2. Un **cont de hosting** (VPS) pe numele companiei. Costul pentru un VPS mic (2 vCPU, 4 GB RAM) plus stocare de obiecte este de ordinul a câțiva zeci de lei/lună – se confirmă la alegere.
3. ~~Secrete de deploy în GitHub~~ – nu mai sunt necesare: serverul își ia singur versiunile noi (ADR 0006).

### Protecția accesului în test

- Aplicația cere autentificare pentru orice pagină în afara ecranului de login. Nu există panou de administrare public.
- Strat suplimentar în test: **Caddy basic auth** sau listă de IP-uri în fața întregului site (configurabil), ca nici ecranul de login să nu fie indexat. `robots.txt` = `Disallow: /` și antet `X-Robots-Tag: noindex`.
- Documentația OpenAPI (`/api/docs`) doar pentru utilizatori autentificați cu rol admin; dezactivată în producție.
- Doar date fictive. Baza de test este separată și poate fi resetată oricând (`make reset-staging`).

## 3. CI/CD în GitHub Actions

| Workflow | Când | Ce face |
|---|---|---|
| `ci.yml` | fiecare PR și push | ruff + mypy (backend), eslint + tsc (frontend), pytest cu PostgreSQL real în container, vitest, build PWA, teste Playwright pe viewport-uri Android/iPhone |
| `security.yml` | fiecare PR + săptămânal | **gitleaks** (scanare secrete în tot istoricul), `pip-audit`, `npm audit`, **Trivy** pe imaginile Docker, CodeQL (gratuit pentru depozite publice) |
| Deploy (pe server, nu în GitHub) | merge în `main` + CI verde | timerul `ccc-update` de pe server construiește și pornește noua versiune, rulează migrațiile și revine automat dacă nu e sănătoasă – vezi [ADR 0006](../adr/0006-deploy-pull-fara-secrete-in-github.md) |
| Deploy pe serverul de TEST (ramură de feature, date fictive) | push pe ramura urmărită, dacă nicio verificare nu a picat deja | același timer, la 2 minute, cu poarta `fast`: suita completă rulează înainte de push, iar verificările GitHub se termină în paralel. `main` refuză poarta `fast`. Comutare o singură dată: `infra/scripts/set-fast-deploy.sh` |
| Dependabot | săptămânal | PR-uri de actualizare dependențe |

Activăm și **GitHub Secret Scanning + Push Protection** (gratuit pe depozite publice) – blochează push-ul dacă detectează o cheie.

**Protecția ramurii `main`:** fără push direct, PR obligatoriu, CI verde obligatoriu, cel puțin o aprobare, istoric liniar. (Se activează din setările depozitului de către proprietar – vezi lista de decizii.)

Testele raportate ca „trecute” sunt doar cele rulate efectiv de CI; rapoartele de fază includ link-ul la rularea din GitHub Actions.

## 4. Stadiul B – validare pe telefoane

- Teste automate Playwright pe profiluri Pixel/Galaxy și iPhone (WebKit) + throttling de rețea (3G lent, offline intermitent).
- Sesiuni manuale pe telefoane reale Android și iPhone: instalare PWA, cameră, notificări (pe iPhone doar după „Adaugă pe ecranul principal”, iOS 16.4+), pierdere de semnal în timpul upload-ului.
- Checklist de validare inclus în raportul fazei 6.

## 5. Stadiul C – serverul propriu din Chiajna

Decizie Adrian (15 dec 2026): dezvoltarea continuă pe GitHub public **doar cu date fictive** până când aplicația este considerată gata de folosit. Abia atunci se instalează pe un **server propriu de tip workstation** (firma are deja unul și va construi încă unul asemănător).

Propunere pentru cele două mașini: una rulează producția, cealaltă primește backup-urile zilnice și poate prelua aplicația dacă prima se defectează (restaurare din backup, timp de revenire de ordinul orelor). Configurația hardware se verifică separat; nu presupunem nimic. Cerințe minime orientative pentru volumul descris (1–5 transporturi/zi, câteva zeci de poze/zi): 4 nuclee, 16 GB RAM, 2 discuri SSD în RAID 1, UPS. De validat când se alege hardware-ul.

### Arhitectură pe server

```
Internet ──443──▶ Router/Firewall ──▶ Server Ubuntu Server LTS
                                        ├── Caddy (HTTPS)
                                        ├── frontend (static)
                                        ├── backend (FastAPI)
                                        ├── worker
                                        ├── PostgreSQL (volum /srv/ccc/pg)
                                        └── fișiere (volum /srv/ccc/files)
Administrare: SSH doar prin VPN WireGuard (port SSH închis spre internet)
```

- **Acces de la distanță pentru utilizatori:** doar portul 443 public, prin Caddy cu HTTPS (Let's Encrypt). Telefoanele șoferilor și reprezentanților funcționează pe date mobile fără VPN.
- **Acces administrativ:** SSH și orice panou tehnic doar prin VPN WireGuard. Autentificare SSH doar cu chei.
- Firewall `ufw`, `fail2ban`, actualizări automate de securitate, ceas sincronizat (NTP) – important pentru timpii de audit.
- Necesită IP public fix sau DNS dinamic + port forwarding la router. Dacă furnizorul de internet nu permite, alternativa este un tunel (ex. Cloudflare Tunnel) – decizie ulterioară, cu impact GDPR de analizat.

### Backup și restaurare (regula 3-2-1)

| Ce | Cum | Frecvență | Unde |
|---|---|---|---|
| PostgreSQL | `pg_dump` format custom + (opțional) arhivare WAL pentru recuperare la un moment dat | noaptea + WAL continuu | disc local separat |
| Fișiere | `restic` incremental, criptat | noaptea | disc local + copie offsite |
| Offsite | `restic` către stocare S3 în UE sau disc extern rotit | noaptea / săptămânal | în afara clădirii |
| Configurare | `.env` și chei, criptate, păstrate de administrator | la fiecare schimbare | seif de parole al firmei |

- **Testul de restaurare** este parte din livrare: script `restore.sh` rulat lunar pe o mașină separată, cu raport.
- Nu declarăm sistemul „gata de producție” până când backup-ul și restaurarea nu au fost testate efectiv (cerință din specificație).

### Migrarea din cloud în Chiajna (Faza 7)

1. Instalare server: script `install.sh` (Docker, utilizator dedicat, firewall, WireGuard).
2. Deploy aceleași imagini, `.env` de producție generat local.
3. Baza de producție pornește **goală** (datele fictive din test nu se migrează). Se importă doar nomenclatoarele reale (parteneri, utilizatori) prin ecrane admin sau CSV local, nu prin GitHub.
4. Test de restaurare, test de acces de pe date mobile, test de notificări.
5. Mediul de test rămâne pentru dezvoltare viitoare, tot cu date fictive.

## 6. Monitorizare

- `/healthz` (aplicație + DB + stocare) verificat de Uptime Kuma (container opțional) sau monitor extern.
- Loguri JSON rotite local; fără date personale sau prețuri în loguri.
- Alerte: disc > 80%, backup eșuat, certificat HTTPS care expiră, job-uri eșuate.

## 7. CCTV

- CCTV-ul (NVR nou, compatibil ONVIF) funcționează **independent** de aplicație, în rețeaua locală separată (VLAN dedicat camerelor).
- Faza viitoare (după alegerea echipamentului): incidentele pot conține *referințe* la intervale de înregistrare; vizualizarea autorizată se face prin NVR sau un link securizat, nu prin copiere video în aplicație.
- Retenția video și semnalizarea GDPR rămân responsabilitatea NVR-ului și a procedurilor firmei. Nu simulăm nicio integrare CCTV.

## 8. GDPR – minimizare

- Vizitatori: doar nume, firmă, scop, persoană vizitată, nr. auto, ore. Fără copii de acte, fără biometrie, fără recunoaștere facială.
- Retenție configurabilă cu anonimizare automată; export și ștergere la cerere (drepturile persoanei vizate) prin ecran admin, cu audit.
- Notificările de pe ecranul blocat nu conțin date personale sau comerciale.
- Informarea vizitatorilor (afiș la poartă) și registrul de prelucrări sunt responsabilitatea firmei; furnizăm un model de text în documentația de administrare.
