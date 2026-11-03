# Production environment placement

Deployment is prepared for FastAPI on Render, the administration website on Vercel, and PostgreSQL plus private objects on Supabase. This task does not deploy Render or change the Raspberry Pi repository.

| Variable | Configure on | Purpose |
|---|---|---|
| DATABASE_URL | FastAPI / Alembic operator process | Secret SQLAlchemy PostgreSQL URL, using psycopg and TLS |
| SUPABASE_URL | FastAPI | Project Storage API origin |
| SUPABASE_SERVICE_ROLE_KEY | FastAPI only | Private bucket access; never pass to Next.js |
| SUPABASE_STORAGE_BUCKET | FastAPI | assessment-packs |
| STORAGE_BACKEND | FastAPI | supabase |
| ENVIRONMENT | FastAPI | production |
| ADMIN_AUTH_SECRET | FastAPI | Stable random session HMAC secret, at least 32 characters |
| WEB_ORIGIN | FastAPI and Next.js | Exact HTTPS administration website origin |
| PUBLIC_FRONTEND_URL | FastAPI | Exact HTTPS frontend origin used for QR mobile upload URLs (e.g. https://startup-cloud-1.onrender.com) |
| RELEASE_PUBLIC_KEYS | FastAPI | JSON mapping key IDs to trusted Ed25519 PUBLIC keys |
| MAX_UPLOAD_BYTES | FastAPI | Optional request cap; default 26214400 |
| NEXT_PUBLIC_API_URL | Next.js server | HTTPS FastAPI origin; browser requests use the same-origin proxy |
| CORS_ALLOWED_ORIGINS | FastAPI | Comma-separated exact HTTPS admin origins |

Set process environment variables through each host's secret settings. Do not paste secrets into chat, write them to source or examples, or put them into command arguments or logs. Python does not automatically load .env files. Ignore local secret files if an operator chooses to use one. Neither Supabase credentials nor PostgreSQL access belongs on the Pi.

Alembic command: `python -m alembic -c backend/alembic.ini upgrade head`. Repeat it to verify idempotence, then run `python -m alembic -c backend/alembic.ini check`. Do not run the normal TEST_DATABASE_URL fixture suite against the production project: it downgrades the test schema.

Run migrations separately. Container startup: `python -m uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --log-level ${LOG_LEVEL:-info} --no-access-log`. `/health` reports process liveness; `/ready` checks database connectivity and revision. Both return safe status fields.

See [Supabase setup](SUPABASE_SETUP.md), [Render](RENDER_DEPLOYMENT.md), and [Vercel](VERCEL_DEPLOYMENT.md). Live Supabase checks must use uniquely identified temporary data and clean up only rows and objects created by that run. Publish content through the existing admin API so validation, storage, assignments and metadata follow the real application path.
