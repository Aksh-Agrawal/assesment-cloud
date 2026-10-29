# Assessment Cloud (`assasement-cloud`)

Cloud half of the offline assessment product: migrated FastAPI server, PostgreSQL/Alembic, private object storage, and a Next.js administration portal. The device checkout is separate and is never a runtime dependency.

## Run locally

Production uses Python 3.14.5, Node 22/24 and PostgreSQL 17 (or provisioned Supabase).

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.lock
.venv/Scripts/python -m pip install -e . --no-deps
.venv/Scripts/python -m pip install pytest ruff
docker compose up -d postgres
$env:DATABASE_URL="postgresql+psycopg://assessment:assessment@localhost:5432/assessment"
$env:ADMIN_AUTH_SECRET="replace-with-a-random-secret-of-at-least-32-characters"
.venv/Scripts/python -m alembic -c backend/alembic.ini upgrade head
.venv/Scripts/python -m backend.tools.create_admin admin@example.com
.venv/Scripts/python -m uvicorn backend.app.main:app --reload --port 8000
```

In another terminal: `cd web`, copy `.env.example` to `.env.local` and configure `NEXT_PUBLIC_API_URL=http://localhost:8000` and `WEB_ORIGIN=http://localhost:3000`, then run `npm ci` and `npm run dev`. Open http://localhost:3000/login. FastAPI OpenAPI: http://localhost:8000/docs. See [.env.example](.env.example); environment files are examples and must be loaded into each process. A development-only SQLite fallback supports smoke tests; PostgreSQL is required in production.

## Verification

```powershell
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m ruff check backend shared schemas tests
cd web
npm test
npm run lint
npm run typecheck
npm run build
```

Optional integration: set `DEVICE_REPO_PATH` to the independent device checkout and `TEST_DATABASE_URL` to a disposable PostgreSQL database containing `test` in its name. Integration tests downgrade and recreate that test schema. Never use a production database. Normal CI uses local adapters and mocked Supabase requests.

## Documentation

- [Architecture and migration provenance](docs/ARCHITECTURE.md)
- [Device API](docs/DEVICE_API.md) and [copied device contract](docs/DEVICE_CLOUD_CONTRACT.md)
- [Web platform](docs/WEB_PLATFORM.md)
- [Local development](docs/LOCAL_DEVELOPMENT.md)
- [Supabase](docs/SUPABASE_SETUP.md), [Render](docs/RENDER_DEPLOYMENT.md), [Vercel](docs/VERCEL_DEPLOYMENT.md)

No hosting account is necessary for local development. Deployment configuration is supplied; no remote deployment has been performed.

## Student identity foundation

See [Phase 2 implementation and migration notes](docs/STUDENT_IDENTITY.md) and the
[shared identity contract](docs/STUDENT_IDENTITY_CONTRACT.md).


## Phase 8 migration and pilot gate

See [pilot evidence](docs/PILOT_ACCEPTANCE.md), [migration runbook](docs/MIGRATION_RUNBOOK.md),
[rollback](docs/ROLLBACK.md) and [compatibility](docs/COMPATIBILITY_MATRIX.md). Local test
success is recorded separately from hosted and physical evidence. Physical Pi acceptance
is pending; no production migration or deployment was performed.
