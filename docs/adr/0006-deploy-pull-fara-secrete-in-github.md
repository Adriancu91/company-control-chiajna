# ADR 0006 – Deploy „pull” fără chei de server în GitHub

- Stare: acceptat (Faza 1)
- Context: depozitul este public; nu vrem chei SSH sau parole ale serverului stocate în GitHub. GitHub Environments/Secrets nu sunt necesare pentru deploy.
- Decizie: serverul (test sau producție) rulează un timer systemd (`ccc-update`, la 10 minute) care verifică `main`, cere statusul check-urilor CI prin API-ul public GitHub și face deploy doar dacă toate au trecut. Dacă noua versiune nu devine sănătoasă (`docker compose up --wait`), revine automat la commit-ul anterior. Imaginile se construiesc pe server din codul public (nu folosim registry).
- Consecințe: zero secrete de infrastructură în GitHub; aceeași procedură în cloud și la Chiajna. Deploy-ul are o întârziere de până la ~10 minute după CI. Construirea pe server durează câteva minute pe un VPS mic.
- Înlocuiește partea „deploy-staging.yml prin SSH + GHCR” din [06-deployment.md](../architecture/06-deployment.md).
