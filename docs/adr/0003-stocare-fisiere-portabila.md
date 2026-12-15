# ADR 0003 – Stocare de fișiere prin interfață portabilă

- Stare: propus (Faza 0)
- Context: în test vrem stocare în cloud, în producție stocare locală. MinIO Community Edition a intrat în regim de mentenanță/arhivare la sfârșitul lui 2025.
- Decizie: interfață `StorageBackend` cu implementările `LocalFileStorage` (implicit pe serverul Chiajna) și `S3Storage` (orice furnizor S3-compatibil sau Garage/SeaweedFS). Originalele nu se modifică; SHA-256 calculat pe server.
- Consecințe: nu depindem de un produs anume; migrarea fișierelor = copiere + verificare hash.
