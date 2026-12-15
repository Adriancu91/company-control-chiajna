# 07 – Roadmap de implementare

Stadiu: **propunere Faza 0 – în așteptarea aprobării**. După fiecare fază: oprire, teste, deploy pe mediul de test, demonstrație pe URL HTTPS, raport de progres, **cerere de aprobare**.

Ponderea fiecărei faze din total este estimată după volumul de muncă și se folosește pentru „progres general”.

| Fază | Conținut | Livrabile verificabile | Pondere |
|---|---|---|---|
| **0 – Arhitectură** | Inspecție depozit, arhitectură, BD, permisiuni, fluxuri, wireframe-uri, deployment | Acest set de documente + ADR-uri, în PR | 5% |
| **1 – Fundație** | Schelet backend FastAPI + PostgreSQL + Alembic; schelet PWA React/TS (instalabilă, RO/EN); autentificare (Argon2id, refresh rotativ, MFA TOTP opțional); utilizatori, roluri, permisiuni configurabile; audit append-only; stocare fișiere (local + S3); CI + scanări de securitate; Docker Compose; deploy pe mediul de test | URL HTTPS funcțional, login real, administrare utilizatori/roluri, eveniment de audit vizibil; teste: auth, permisiuni, audit, API security, integritate BD | 15% |
| **2 – Transporturi și sigilii** | Modul A (transport + mașină de stare + istoric), Modul B (sigiliu, foto, verificare origine/destinație, incident automat la nepotrivire), aprobarea plecării, ieșirea pe poartă, Modul E (anunț livrare, verificare destinație); ciorne offline + coadă de upload foto | Flux complet transport fictiv de la ciornă la finalizat, pe telefon; teste: creare transport, sigiliu, verificare, aprobare plecare, livrare, upload, sincronizare offline | 20% |
| **3 – Marfă și prețuri** | Modul C (linii marfă, brut/tara/net, bonuri cântar, PDF/Excel, foto, trimitere spre aprobare, interfață cântar viitor), Modul D (versiuni de preț, aprobare, istoric, preț aplicat automat, alerte lipsă/expirat), valoare estimată | Transport cu prețuri aplicate automat; teste: documentație marfă, aprobare preț, versiuni, gărzi de stare | 15% |
| **4 – Securitate (pază)** | Modul F (vizitatori, vehicule, excepții), Modul G (ieșiri de bunuri), Modul H (ture, predare, jurnal, alerte goluri), Modul I (incidente complete), retenție GDPR | Poartă funcțională pe telefon; raport acoperire ture; teste: vizitatori, ieșiri bunuri, incidente, SoD | 15% |
| **5 – Management** | Modul J (panou, filtre, rapoarte zilnice/săptămânale/lunare, export PDF/Excel), Modul K (Web Push + istoric), Modul L (interfață audit) | Panou cu date reale din backend; notificări pe Android și iPhone (PWA instalată); export | 12% |
| **6 – Validare** | Test funcțional complet, test de securitate (OWASP ASVS nivel 2 ca referință, scanare dinamică ZAP), teste pe telefoane reale și rețea instabilă, corecturi | Raport de testare + raport de securitate | 8% |
| **7 – Pregătire server propriu** | `install.sh`, Compose de producție, backup/restore testate, monitorizare, ghid de migrare, manual administrator, documentație utilizator RO/EN | Restaurare demonstrată pe mașină curată; documentația finală | 10% |

## Dependențe și riscuri

| Risc | Impact | Măsură |
|---|---|---|
| Push pe iPhone funcționează doar cu PWA instalată (iOS 16.4+) | Notificări ratate | Centru de notificări în aplicație + ghid de instalare + verificare la login |
| iOS poate curăța stocarea locală a site-urilor neinstalate | Pierdere ciorne offline | Cerem instalarea PWA, avertizăm la elemente nesincronizate, trimitere imediată când e semnal |
| Lipsa domeniului / contului de hosting | Blochează URL-ul de test din Faza 1 | Decizie necesară acum (vezi rezumat) |
| Acoperire pază cu 3 persoane | Goluri reale de tură | Raportul de acoperire le arată explicit |
| Depozit public | Expunere accidentală de date | gitleaks + push protection + doar date fictive + revizuire PR |
| Conectivitate internet la Chiajna (IP public) | Acces remote în Faza 7 | Se verifică cu furnizorul înainte de Faza 7 |
