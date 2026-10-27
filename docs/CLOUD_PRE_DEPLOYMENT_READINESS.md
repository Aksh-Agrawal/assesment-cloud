# Cloud pre-deployment readiness

Verified locally on 2026-10-28. No Render/Vercel deployment, DNS change or Pi modification occurred.

## Repository inventory

FastAPI entry point: backend.app.main:app, with create_app factory. Next.js App Router: web/app/layout.tsx and web/app/[[...route]]/page.tsx; administration UI: web/components/portal.tsx. Its central client helper web/lib/api.ts calls the same-origin proxy web/app/api/admin/[...path]/route.ts, whose single upstream variable is NEXT_PUBLIC_API_URL.

Python runtime: 3.14.5 (.python-version, Dockerfile); project minimum remains 3.11. Node verified: 24.16.0, supported engines >=22 <25. Package manager: npm with package-lock.json. Python production dependencies and transitive versions: backend/requirements.lock. Frontend versions in lockfile: Next.js 16.4.3, React 19; no broad upgrade performed.

Database: SQLAlchemy/psycopg, DATABASE_URL, PostgreSQL session pooler with TLS; bounded pool, pre-ping, recycle and parameter hiding. Transactions remain service-owned. Alembic owns the PostgreSQL schema; SQLite table creation is development-only. Storage: configurable local adapter in development, SupabaseStorageBackend required in production. Private bucket: assessment-packs. Server-only key stays in FastAPI.

Authentication: password-protected custom admin accounts, opaque HttpOnly session cookie with Secure in production and server-side session records; pairing issues hashed device credentials. Admin mutation Origin checks match CORS_ALLOWED_ORIGINS. This application does not use Supabase browser Auth.

## Backend verification

Exact command tested as a real subprocess, without reload:

    python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8001 --log-level info --no-access-log

The checker supplies PORT as the selected port argument; Docker uses ${PORT:-8000}. Environment was production with real Supabase database/storage and an explicit HTTPS test origin. backend.tools.deployment_check --port 8001 --build-web passed import/configuration, private bucket metadata, /health, /ready, current migration and admin/device authentication boundaries. Raw access logging is disabled to avoid logging sensitive query strings. Application startup/shutdown and safe error categories are logged; a regression test verifies exceptions do not expose credentials.

## Product verification

The live smoke used local FastAPI, real Supabase PostgreSQL/private Storage and the actual production-built Next.js proxy. Browser checks separately passed admin login/dashboard, file validation/upload, stored-draft validation, publication and assignment to a disposable paired device. The device catalogue then exposed that exact browser-published version; authenticated download matched its exact bytes. PostgreSQL queries confirmed publication and assignment.

Device attempt upload passed ten identical submissions yielding exactly one attempt and two responses. Browser Results and detail showed score 3, accuracy 50%, correct 1, skipped 1, duration 120 seconds, sure confidence count 1 and response rows. Pairing, approval, hashed credential issuance, authenticated requests, revocation and re-pairing passed. Heartbeat persisted safe fields/last_seen and appeared in the web device table. Immutable artifact/version guards passed.

Scoped content, attempts, assignments, devices and private objects were cleaned up. The existing bootstrap admin was retained. Browser result screenshot: backend/runtime/results-browser.png (ignored local evidence).

## Checks

- Backend suite: 44 passed, 4 skipped. Optional device-checkout/dedicated-PostgreSQL integrations were not configured; destructive fixtures were never aimed at Supabase. Live Supabase integration and both browser flows passed separately.
- Frontend: six tests passed; ESLint, TypeScript and production build passed.
- Ruff and pip dependency consistency checks passed.
- Source and generated browser JavaScript scan found no known local secret values or credential patterns. Git ignores local env files while retaining templates. Existing repository files are untracked in this checkout; no commit or push was made.
- Supabase security advisor: no findings. Performance advisor: three informational unused-index notices; no schema/index changes were made for an unused deployment. See the [unused-index advisor](https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index).

## Prepared operations

See RENDER_DEPLOYMENT.md, VERCEL_DEPLOYMENT.md, DEPLOYMENT.md and LOCAL_DEVELOPMENT.md. Templates: backend/.env.example and web/.env.example, containing names with empty values. Production checks require ENVIRONMENT, DATABASE_URL, ADMIN_AUTH_SECRET, CORS_ALLOWED_ORIGINS, STORAGE_BACKEND, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and SUPABASE_STORAGE_BUCKET; Next.js needs NEXT_PUBLIC_API_URL and WEB_ORIGIN. Optional knobs are described in the Render guide.

Migration: python -m alembic -c backend/alembic.ini upgrade head, separately with an authorized migration DATABASE_URL; runtime credentials cannot perform new DDL. Admin bootstrap: python -m backend.tools.create_admin <operator-email>, with password entered at its secure prompt.

## Remaining hosting/device work

Create actual hosts later; configure secrets and real HTTPS origins, verify TLS/Secure cookies/CORS and provider upload limits, and repeat hosted flows. Only after hosted FastAPI is verified, inject ASSESS_API_URL=https://<future-backend-host> into the Pi configuration and verify physical-device connectivity.

CLOUD PLATFORM FULLY READY FOR FINAL HOSTING: YES
