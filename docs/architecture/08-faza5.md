# 08 – Faza 5: amplasament, stoc, tratare DEEE și management

Stadiu: **aprobată de Adrian pe 2026-12-15** („Da aprob”). Faza 5 din roadmap (panou, rapoarte, notificări, audit)
se extinde cu **controlul fizic al punctului de lucru**, **stocul** și **tratarea loturilor DEEE**. Contabilitatea vine mai târziu.

Ideile vin din ERP-ul propriu al lui Adrian (ERP Suran). Codul de aici este scris de la zero pentru stack-ul acestui proiect.
Nu se copiază date: totul rămâne fictiv în repo-ul public.

## Livrare în două părți

| Parte | Conținut | Demonstrație |
|---|---|---|
| **5A – Amplasament și stoc** | zone, recipiente cu QR, loturi, fișa de recepție, tratare DEEE cu fracții, „Acum pe amplasament”, jurnalul zilei, atenționări, închiderea zilei | recepție → tratare → fracții în stoc → închiderea zilei, pe telefon |
| **5B – Management** | panou cu indicatori, rapoarte zilnice/săptămânale/lunare (Excel + PDF prin tipărire), notificări Web Push cu istoric, interfață de audit | panou cu date reale, export, notificare pe telefon |

## Modelul de date (migrația 0005)

- `site_zones`: zonele amplasamentului (poartă, cântar, depozit, zonă containere, hală tratare, birou, parcare), cu capacitate opțională în kg.
- `cargo_categories.kind`: `equipment` (echipamente), `component`, `fraction` (fracții), `other`. Fracțiile sunt categorii.
- `stock_containers` (recipiente, `REC-…` cu cod QR): tip (big-bag, palet, skip, cutie, container, IBC), tară, zonă.
- `stock_lots` (`LOT-…`): categorie, kg, bucăți opționale, zonă, recipient opțional, status, proveniență
  (recepție, tratare, stoc inițial, desprindere din alt lot).
  Statusuri: `available`, `reserved`, `blocked`, `in_treatment`, `consumed`, `shipped`. Kg > 0, verificat în baza de date.
- `stock_moves`: istoricul fiecărui lot, **append-only** (trigger): cine, când, ce s-a schimbat (status, zonă, kg), cu motiv.
- `receptions` (`FR-…`, fișa de recepție): partener, transport (opțional), vehicul, șofer, brut, tară, scăzăminte
  (lemn, folie, carton, plastic, apă, altele), linii pe categorie → loturi la finalizare.
  Diferența dintre netul camionului și liniile + scăzămintele folosește aceeași regulă ca la livrare: **0,5% sau 50 kg**.
- `treatment_sessions` (o zi de lucru a halei), `treatment_ops` (`TRT-…`: dezmembrare, retratare, sortare),
  `treatment_inputs` (loturi luate din stoc, întregi sau parțial) și `treatment_outputs` (fracțiile cântărite → loturi noi).
- `site_day_closes`: închiderea zilei, cu rezumatul înghețat (JSON) și explicațiile diferențelor.

## Reguli (testate)

1. **Bilanțul tratării:** intrat = ieșit, rest **0 kg**. Pierderile (umiditate, praf) se cântăresc ca fracție „Pierderi tehnologice”.
   Operațiunea nu se închide până nu iese bilanțul.
2. **Un lot nu poate fi în două locuri:** rezervat, blocat sau în tratare = nu se mai poate lua în altă parte.
   Luarea parțială desprinde un lot nou (`parent_lot_id`), cu istoric la ambele.
3. **Tratarea se face doar în ziua ei:** o operațiune deschisă ieri blochează închiderea zilei de ieri, nu se mută singură.
4. **Fișa de recepție** nu se finalizează fără vehicul, brut ≥ tară și cel puțin o linie cu kg > 0. Diferența peste prag cere explicație și ridică incident.
5. **Închiderea zilei** cere: nicio operațiune de tratare deschisă, nicio fișă de recepție în lucru din ziua respectivă și explicație pentru fiecare
   diferență de cântar. După închidere, ziua nu se mai modifică (corecturile se fac în ziua curentă, cu trimitere la ziua închisă).
6. Toate modificările trec prin audit, ca până acum.

## „Acum pe amplasament”

Un singur ecran, actualizat la 30 de secunde:
- vizitatori în incintă (cu ora intrării), vehicule pe amplasament (transporturi sosite, încă neplecate), paznicul de tură;
- stocul pe zone (kg, loturi, recipiente), loturi blocate, operațiuni de tratare deschise;
- incidente deschise și atenționări.

## Jurnalul zilei

Cronologie pe oră, construită din evenimentele de audit, în propoziții simple („10:42 · Ion Pază a înregistrat intrarea vizitatorului …”).
Filtre: zonă, persoană, tip. Fotografiile atașate se deschid din jurnal.

## Permisiuni noi

| Permisiune | Cine |
|---|---|
| `site.read` | admin, manager logistică, recepționer, agent pază, aprobator management |
| `stock.read` | admin, manager logistică, recepționer, negociator comercial, aprobator management |
| `stock.manage` | admin, manager logistică, recepționer |
| `reception.manage` | admin, manager logistică, recepționer |
| `treatment.operate` | admin, manager logistică, recepționer |
| `day.close` | admin, manager logistică, aprobator management |

## Ce nu intră

Facturi, plăți, contabilitate, declarații către autorități (vin după ce controlul amplasamentului e stabil).
Cântarul electronic rămâne nesimulat: greutățile se introduc manual, cu bonul atașat.
