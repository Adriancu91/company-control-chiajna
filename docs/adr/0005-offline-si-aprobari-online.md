# ADR 0005 – Ciorne offline, aprobări doar online

- Stare: propus (Faza 0)
- Context: semnal mobil instabil la poartă și pe drum; aprobările trebuie să fie de încredere.
- Decizie: PWA cu IndexedDB + coadă de sincronizare idempotentă (`Idempotency-Key`, hash, optimistic locking). Aprobările, autorizarea plecării și verificarea la destinație se acceptă doar cu validare pe server în timp real.
- Consecințe: utilizatorii pot documenta fără semnal, dar nu pot „aproba offline”. Conflictele se rezolvă explicit de utilizator.
