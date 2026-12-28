# Conectorul Claude al administratorului

Administratorul întreabă și comandă aplicația din aplicația Claude (telefon, calculator, scris sau vocal), cu abonamentul
lui. Nu există cheie API și nici cost per mesaj pentru firmă. Angajații nu au acces.

## Conectare
1. În aplicație: **Profil → Claude, asistentul tău → Copiază adresa** (`https://<domeniu>/api/mcp`).
2. În Claude, în browser: [Connectors](https://claude.ai/customize/connectors) → **Add** → **Add custom connector** → lipește adresa.
3. **Connect** → autentificare în aplicație ca administrator → **Permite**.
4. Recomandat, la permisiunile conectorului: uneltele de citire „permite mereu”, `executa` „întreabă de fiecare dată”.

După conectare merge și în aplicația de pe telefon. Deconectarea se face din același card din Profil. Schimbarea parolei,
suspendarea contului sau pierderea rolului de administrator opresc și ele accesul. Serverul trebuie să fie accesibil din internet prin HTTPS.

## Cum funcționează
- `backend/app/assistant/server.py`: server MCP (Streamable HTTP, fără stare) la `/api/mcp`.
- `oauth.py`: OAuth 2.1 cu PKCE. Codul de autorizare se trimite **doar** la adresele Claude (`claude.ai`, `claude.com`).
  Conexiunea este o sesiune cu `kind = connector`, revocabilă, care expiră după 90 de zile fără folosire. Tokenurile ei nu
  deschid API-ul aplicației și invers.
- `tools.py`: uneltele. Fiecare apelează API-ul aplicației ca administratorul conectat, deci permisiunile, validările,
  separarea atribuțiilor și auditul sunt aceleași ca pe ecran. În audit apare „prin Claude”.
- `operations.py`: lista operațiilor, generată din OpenAPI. **Un endpoint nou apare singur la Claude**; dacă ține de conturi,
  parole sau fișiere, se adaugă în `EXCLUDED`. Descrierea în română se pune în `DESCRIPTIONS`.
- `guide.py`: ce știe Claude despre reguli și ecrane. **Se actualizează odată cu fluxurile.**

## Limite alese intenționat
- Fără conturi, parole, roluri, fotografii și fișiere. Ultimele cifre ale actului de identitate nu pleacă din aplicație.
- `executa` cere confirmare explicită. Confirmarea este o regulă pentru Claude, nu o barieră tehnică: bariera este
  aprobarea din aplicația Claude (pasul 4).
- Codul aplicației nu se poate schimba de aici. Modificările trec prin dezvoltare, teste și publicare.
