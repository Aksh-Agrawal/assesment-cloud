# Architecture and migration provenance

The source device checkout was found at `E:/startup` (product repository `assasement`). Its `backend/app`, Alembic history, backend tests, `docs/DEVICE_CLOUD_CONTRACT.md`, schemas and pack validator were inspected. This cloud workspace already contained the migrated backend and initial cloud extensions when implementation began. Stable pairing, bearer validation, attempt serializer validation, UUID idempotency and update contracts were retained. The original device repository was not edited.

Browser → same-origin Next.js `/api/admin/*` proxy → FastAPI `/api/v1/admin/*` → SQLAlchemy → PostgreSQL. The browser never connects to PostgreSQL or Supabase. FastAPI owns authorization; no frontend-only role check can grant access.

Device → canonical v1 FastAPI endpoints → private object storage and relational persistence. Optional `/api/v1/device/*` aliases preserve existing paths. SQLite is only a server smoke-test fallback; device SQLite execution remains in the independent repository.

Human accounts use PBKDF2-SHA256 (600,000 rounds, random salts). Opaque sessions have a 12-hour expiration and are HMAC-hashed in the database. HttpOnly SameSite=Lax cookies are Secure in production. Exact browser Origin checks protect mutations. Administrator-only actions: user creation, pairing approval, credential revocation, release publication. Teachers can manage content/assignments and read results/devices. Both roles share one organization; multi-tenant isolation is outside the current model.

Objects are exact bytes stored under server-generated safe hash keys. Publication writes storage before committing database metadata, so a failed commit may leave an unreferenced object, never a published row pointing to an intentionally deleted object. Published versions have no edit endpoint. Archive disables future catalogue/download access while preserving result references. Assignments are required, including explicitly assigning all devices.

The stable `schemas/pack.schema.json`, update schema, `shared/models.py`, `shared/hashing.py`, and `shared/validator.py` were copied from device-owned contracts (with server-local imports). Compare schema hashes and run device integration tests whenever either contract changes. There is no server import of the device package in production. The device contract copy documents canonical fields; additive server aliases do not alter v1 JSON.

Liveness `/health`; readiness `/ready` checks database connectivity and PostgreSQL migration head. No raw database errors are returned. Login/pairing throttling is process-local; deploy behind ingress rate limiting when scaling to multiple workers. Large installations should add paginated fleet/content endpoints and audit logging.
