# ADR 0004 – Mediul de test pe VPS UE cu aceeași rețetă Docker Compose

- Stare: propus (Faza 0) – necesită decizia proprietarului privind furnizorul și domeniul
- Context: producția va fi Ubuntu + Docker Compose pe server propriu. Vrem ca migrarea să fie repetată de la început.
- Decizie: mediul de test rulează pe un VPS în UE cu Docker Compose + Caddy, deploy automat din `main` prin GitHub Actions (Environment protejat).
- Consecințe: paritate test/producție; administrare OS minimă automatizată. Alternativă respinsă: PaaS (alt model de deploy decât producția).
