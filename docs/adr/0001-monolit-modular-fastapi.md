# ADR 0001 – Monolit modular FastAPI + PostgreSQL

- Stare: propus (Faza 0)
- Context: 1–5 transporturi/zi, o singură locație, server propriu cu administrare redusă.
- Decizie: un singur serviciu backend FastAPI, împărțit în module cu granițe clare, plus un proces worker din același cod. Coada de joburi în PostgreSQL (`SKIP LOCKED`), fără Redis/RabbitMQ la început.
- Consecințe: deploy și backup simple; dacă volumul crește, modulele pot fi separate ulterior. Mai puține componente de securizat pe serverul din Chiajna.
