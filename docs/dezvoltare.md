# Dezvoltare locală

Toate datele folosite local sunt **fictive**.

## Cerințe
Python 3.12+, Node 22, PostgreSQL 16 (sau Docker).

## Backend
```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env            # doar valori de dezvoltare
alembic upgrade head
python -m app.seed roles
CCC_DEMO_PASSWORD='Demo-Parola-2027' python -m app.seed demo   # utilizatori fictivi
uvicorn app.main:app --reload
pytest                          # necesită baza ccc_test (vezi tests/conftest.py)
```

## Frontend (PWA)
```bash
cd frontend
npm ci
npm run dev        # http://localhost:5173, /api este redirecționat spre :8000
npm test && npm run build
```

## Toată aplicația în Docker
```bash
cd infra/compose
cp .env.example .env   # completează parolele; pentru local: CCC_ENV=development, CCC_COOKIE_SECURE=false
docker compose up -d --build --wait
docker compose exec -e CCC_DEMO_PASSWORD='Demo-Parola-2027' api python -m app.seed demo
```
Teste end-to-end pe ecrane de telefon: `cd e2e && npm ci && npx playwright test`.

## Utilizatori demo (fictivi)
`demo.admin`, `demo.logistica`, `demo.receptie`, `demo.comercial`, `demo.sofer`, `demo.paza`, `demo.livrare`, `demo.aprobator` – câte unul pentru fiecare rol.

## Server de test / producție
`sudo bash infra/scripts/install-server.sh --domain <domeniu> [--demo]` pe Ubuntu Server LTS curat. Vezi [06-deployment.md](architecture/06-deployment.md) și [ADR 0006](adr/0006-deploy-pull-fara-secrete-in-github.md).
