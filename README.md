# agent-orchestrator-playground

Monorepo con dos apps:

```
.
├── frontend/           # Next.js 16 (App Router, Tailwind v4) — UI
├── backend/            # FastAPI + SQLAlchemy + Alembic — API (por ahora solo auth)
└── docker-compose.yml  # Postgres 17 para desarrollo
```

## Requisitos

- Docker Desktop (o un Postgres local en `localhost:5432` con usuario/clave/db `app`/`app`/`app`)
- Python 3.12+ 
- Node 20+ (ver `frontend/.nvmrc`)

## Cómo levantar todo

```bash
# 1. Base de datos (desde la raíz)
docker compose up -d            # Postgres en localhost:5432 (crea también app_test)

# 2. Backend  (http://localhost:8000, docs en /docs)
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env            # y generá un JWT_SECRET
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000

# 3. Frontend (http://localhost:3000) — en otra terminal
cd frontend
npm ci
cp .env.example .env.local      # API_URL=http://localhost:8000
npm run dev
```

## Auth

El frontend llama al backend desde server actions / server components (variable server-only `API_URL`).
El JWT devuelto por `POST /auth/login` o `POST /auth/register` se guarda en la cookie httpOnly `session`;
`/dashboard` valida la sesión con `GET /auth/me`. Detalle de endpoints en [`backend/README.md`](backend/README.md).

## Tests

```bash
cd backend && .venv/bin/pytest -q       # usa la base app_test
cd frontend && npx tsc --noEmit && npm run lint && npm run build
```
