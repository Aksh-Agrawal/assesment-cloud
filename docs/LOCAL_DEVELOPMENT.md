# Local development

## Verified runtime and production smoke

Use Python 3.14.5 and Node 22/24 (locally tested on 24.16.0). Install backend/requirements.lock, then install the root package editable with --no-deps; install pytest and Ruff for verification. Use npm ci in web/.

For the provisioned Supabase full stack, load ignored root .env.local into the process environment without printing it. Set ENVIRONMENT=development and WEB_ORIGIN=http://localhost:3000, retaining the existing database/storage values. Start python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --log-level info --no-access-log.

Copy web/.env.example to ignored web/.env.local and set NEXT_PUBLIC_API_URL=http://localhost:8000 and WEB_ORIGIN=http://localhost:3000. Run npm run build followed by npm start in web/. Python does not auto-load env files; Next.js reads web/.env.local.

To check production mode locally, set ENVIRONMENT=production and CORS_ALLOWED_ORIGINS=https://admin.example.invalid in the configured backend shell, then run python -m backend.tools.deployment_check --build-web. The example origin is only a validation value. This read-only checker launches the exact production command and checks private storage metadata, health, migration revision and authentication boundaries.

Repeat live regression with python -m backend.tools.smoke_supabase. Set SMOKE_WEB_URL=http://localhost:3000 when Next.js is running to route all admin operations through the actual proxy. SMOKE_BROWSER_PAUSE=1 pauses for browser checks; create backend/runtime/continue-browser to resume cleanup. Ten identical submissions must persist one attempt. Never configure TEST_DATABASE_URL to use provisioned Supabase.

Use the commands in the root README from the repository root. PostgreSQL can run with `docker compose up -d postgres`, or a local PostgreSQL 17 installation. Local development uses private files in `backend/runtime/content`; no Supabase account or cloud secret is required.

Set DATABASE_URL in the same terminal as Alembic, bootstrap and Uvicorn. Run migrations before creating an administrator. `python -m backend.tools.create_admin email@example.com` prompts securely for a 12–256 character password. Do not put the password on a command line. Keep ADMIN_AUTH_SECRET stable across restarts/workers or sessions are invalidated.

FastAPI runs at localhost:8000; Next.js at localhost:3000. The portal forwards `/api/admin` to NEXT_PUBLIC_API_URL. Origins must match exactly (localhost and 127.0.0.1 differ). WEB_ORIGIN defaults to http://localhost:3000. CORS allows only that configured origin. Environment examples are not automatically loaded by Python; set process variables or use your environment manager. Next.js reads `web/.env.local` automatically.

`python -m pytest` runs API loops, authorization, storage mocks, migrations and legacy tests without external accounts. Set DEVICE_REPO_PATH for the separate real device client tests, and TEST_DATABASE_URL for PostgreSQL tests. Both variables enable the legacy combined integration suite. Use only disposable test databases; the suite resets schemas.

A development-only SQLite fallback is available when DATABASE_URL is unset. It creates tables on application startup and does not prove PostgreSQL migration correctness. Production rejects SQLite. Never copy device runtime SQLite files into this server.
