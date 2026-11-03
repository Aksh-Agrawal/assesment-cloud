# Render preparation

No deployment performed.

Root directory: repository root (leave blank).
Runtime: Docker, root Dockerfile, Python 3.14.5.
Build: Docker build; installs backend/requirements.lock.
Start (POSIX): python -m uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --log-level ${LOG_LEVEL:-info} --no-access-log
Health: /ready; lightweight liveness: /health.
Required variables: ENVIRONMENT=production, DATABASE_URL, ADMIN_AUTH_SECRET (random, 32+ characters), PUBLIC_FRONTEND_URL (e.g. https://startup-cloud-1.onrender.com), CORS_ALLOWED_ORIGINS (comma-separated exact HTTPS origins), STORAGE_BACKEND=supabase, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_STORAGE_BUCKET=assessment-packs.
Optional: LOG_LEVEL=info, DB_POOL_SIZE=5, DB_MAX_OVERFLOW=5, MAX_UPLOAD_BYTES=26214400, RELEASE_PUBLIC_KEYS (trusted Ed25519 public keys only).

Run migrations separately once: python -m alembic -c backend/alembic.ini upgrade head
Then: python -m alembic -c backend/alembic.ini check
The provisioned runtime role can read the revision and perform application DML but cannot perform schema DDL. Use a separate authorized migration DATABASE_URL for new migrations. Startup does not migrate. Never reset the working schema or set TEST_DATABASE_URL to Supabase.

Bootstrap: python -m backend.tools.create_admin <operator-email>
Password is prompted without echo (12–256 characters), never passed in argv. Existing accounts are not overwritten. Keep ADMIN_AUTH_SECRET stable.

The existing project and private assessment-packs bucket are provisioned. Transfer secrets through host secret settings later. The single worker has a bounded pool, pre-ping, 10-second checkout timeout and 30-minute recycle. Tune pool limits to session pooler capacity. Rate limiting is process-local; add shared ingress throttling before horizontal scaling.
After hosting, verify TLS, Secure/HttpOnly cookies and both product flows.
