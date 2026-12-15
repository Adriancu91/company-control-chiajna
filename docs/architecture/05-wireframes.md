# 05 – Wireframe-uri (mobil întâi)

Stadiu: **schițe de structură Faza 0**, nu design final. Designul vizual (bleumarin închis, tipografie curată) se aplică în Faza 1.

## Sistem vizual propus

| Element | Valoare propusă |
|---|---|
| Culoare principală | Bleumarin închis `#0B1F3A` (antet, navigație) |
| Fundal | `#F5F7FA` (zi) / `#0B1424` (mod întunecat) |
| Accent acțiune | Albastru `#2563EB` |
| Stări | Verde `#15803D` ok · Chihlimbar `#B45309` în așteptare · Roșu `#B91C1C` incident |
| Font | Inter (licență OFL), 16 px minim pe mobil |
| Butoane | înălțime minimă 48 px, lățime completă pe mobil |
| Contrast | WCAG 2.1 AA (vizibil și în soare, la poartă) |

Fiecare status are **culoare + text + pictogramă** (nu doar culoare).

## Navigație după rol

Bara de jos afișează maximum 4 file, alese după permisiunile utilizatorului:

| Rol | File |
|---|---|
| Șofer | Transporturile mele · Cameră sigiliu · Notificări · Profil |
| Agent pază | Poartă · Înăuntru acum · Tura mea · Incident |
| Recepționer | Marfă de documentat · Cântăriri · Notificări · Profil |
| Negociator | Prețuri · Parteneri · Aprobări · Profil |
| Reprezentant livrare | Livrări de verificat · Notificări · Profil |
| Manager / Aprobator / Admin | Panou · Aprobări · Transporturi · Mai mult |

## W1 – Autentificare

```
┌──────────────────────────────┐
│        COMPANY CONTROL       │
│           CHIAJNA            │
│                              │
│  Utilizator  [____________]  │
│  Parolă      [____________]  │
│                              │
│  [        INTRĂ           ]  │
│                              │
│  RO | EN                     │
└──────────────────────────────┘
→ dacă MFA activ: ecran „Cod din aplicația Authenticator” (6 cifre)
```

## W2 – Panou management

```
┌──────────────────────────────┐
│ ☰  Panou        ● online  🔔3│
├──────────────────────────────┤
│ Azi, 15 dec                  │
│ ┌────────┐┌────────┐┌───────┐│
│ │ 3      ││ 2      ││ 1     ││
│ │Active  ││De aprob││Incid. ││
│ └────────┘└────────┘└───────┘│
│ ┌────────┐┌────────┐┌───────┐│
│ │ 4      ││ 1      ││ 92%   ││
│ │Vizitat.││Ieșiri  ││Acop.  ││
│ │înăuntru││bunuri  ││pază 7z││
│ └────────┘└────────┘└───────┘│
│ Necesită atenția ta          │
│ ⚠ TR-0042 sigiliu nepotrivit │
│ ⏳ TR-0043 aștept. plecare   │
│ ⏳ Preț Metal Test / Cupru   │
│ [Filtre: dată·partener·stare]│
├──────────────────────────────┤
│ Panou│Aprobări│Transp.│Mai m.│
└──────────────────────────────┘
```

## W3 – Detaliu transport (pași vizibili)

```
┌──────────────────────────────┐
│ ←  TR-2027-0043              │
│ Reciclare Demo SRL · Buc.    │
│ B-01-TST / B-02-TST · Ion D. │
├──────────────────────────────┤
│ ✔ Date transport             │
│ ✔ Marfă și cântărire (3)     │
│ ✔ Prețuri aprobate           │
│ ✔ Sigiliu  SG-778812  📷     │
│ ⏳ Aprobare plecare           │
│ ○ Ieșire poartă              │
│ ○ Verificare destinație      │
├──────────────────────────────┤
│ Valoare estimată: (doar rolurile cu drept) │
│ [  APROBĂ PLECAREA  ]  (dezactivat offline)│
│ [  Respinge  ]               │
│ Istoric ▸   Fișiere (6) ▸    │
└──────────────────────────────┘
```

## W4 – Șofer: montare sigiliu (3 pași)

```
 Pas 1/3                Pas 2/3                Pas 3/3
┌───────────────┐     ┌───────────────┐     ┌───────────────┐
│ Număr sigiliu │     │ Fotografiază  │     │ Verifică și   │
│ [__________]  │     │ sigiliul      │     │ trimite       │
│               │     │  ┌─────────┐  │     │ SG-778812     │
│ (tastatură    │     │  │ CAMERĂ  │  │     │ [foto mică]   │
│  numerică)    │ →   │  └─────────┘  │ →   │ 14:32 (server │
│               │     │ [ 📷 FOTO ]   │     │  la sincron.) │
│ [ CONTINUĂ ]  │     │ [Refă]        │     │ [ TRIMITE ]   │
└───────────────┘     └───────────────┘     └───────────────┘
Offline: „Salvat pe telefon – se trimite automat” + iconiță coadă
```

## W5 – Recepționer: linie de marfă

```
┌──────────────────────────────┐
│ ← Marfă TR-0043  · linia 2   │
│ Categorie  [Cupru         ▼] │
│ Descriere  [_______________] │
│ Cantitate  [____] Unit. [kg▼]│
│ Brut (kg)  [ 12 480 ]        │
│ Tara (kg)  [  8 210 ]        │
│ NET (kg)     4 270  (calculat)│
│ Bon cântar [📷 Foto] [📄 PDF]│
│ Poze marfă [📷 +]  (2)       │
│ [ SALVEAZĂ ]  [ TRIMITE ▸ ]  │
└──────────────────────────────┘
```

## W6 – Paznic: poartă

```
┌──────────────────────────────┐
│ Poartă        Tura: 07–19 ●  │
├──────────────────────────────┤
│ [  + INTRARE VIZITATOR    ]  │
│ [  🚚 IEȘIRE TRANSPORT    ]  │
│ [  📦 IEȘIRE BUNURI       ]  │
│ [  ⚠ RAPORTEAZĂ INCIDENT  ]  │
├──────────────────────────────┤
│ Înăuntru acum (4)            │
│ M. Popescu · Firma X  [Ieșire]│
│ B-99-TST  · livrare   [Ieșire]│
└──────────────────────────────┘
```

## W7 – Reprezentant livrare: verificare la destinație

```
┌──────────────────────────────┐
│ ← Verificare TR-0043         │
│ 1. Nr. sigiliu citit         │
│    [__________]  (nu se afișează │
│     numărul original)        │
│ 2. Integritate  (●) Intact   │
│                 ( ) Deteriorat│
│ 3. Foto sigiliu [📷]         │
│ 4. Cantități primite         │
│    Cupru   net [_____] kg    │
│    Aluminiu net [_____] kg   │
│ 5. Bon cântar destinație [📷]│
│ 6. Poze marfă [📷 +]         │
│ [  CONFIRMĂ RECEPȚIA  ]      │
└──────────────────────────────┘
→ dacă nr. diferă / deteriorat / diferență > prag: ecran roșu
  „Incident creat INC-2027-0007 – managementul a fost anunțat”
```

## W8 – Indicator de sincronizare (global)

```
 ● online             – totul trimis
 ◐ 3 în așteptare     – apasă pentru listă
 ○ offline            – lucrezi local, aprobările sunt blocate
 ⚠ 1 conflict         – necesită decizia ta
```
