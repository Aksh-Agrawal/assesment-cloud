# Assessment Cloud backend

This is the independent cloud-owned FastAPI service migrated from the device repository. See [root README](../README.md) for installation and [architecture](../docs/ARCHITECTURE.md) for provenance and responsibilities.

From the repository root:

```powershell
python -m pip install -e . pytest ruff
python -m alembic -c backend/alembic.ini upgrade head
python -m backend.tools.create_admin admin@example.com
python -m uvicorn backend.app.main:app --port 8000
```

Set DATABASE_URL and a stable ADMIN_AUTH_SECRET before those commands. Production requires PostgreSQL and HTTPS WEB_ORIGIN. The default SQLite database is a smoke-test fallback. Use `python -m alembic -c backend/alembic.ini heads` to inspect the current migration head. Private storage is selected with STORAGE_BACKEND=local or supabase. Root `pyproject.toml` is the supported cloud installation entrypoint and includes the server-local stable schema validator. `backend/pyproject.toml` is retained as migration provenance and is also read by the device release checker.

Canonical device endpoints are preserved alongside optional aliases. See [device API](../docs/DEVICE_API.md). Admin API docs are generated at /docs. The portal at localhost:3000 uses secure cookie sessions independently from device bearer credentials.

`backend.tools.publish_pack` is a retained local compatibility helper; use the protected web/API publication flow for new cloud content and remote storage. Every pack needs explicit all-device or selected-device assignment before catalogue access.

## Student Analytics demo

Run the seeder from the repository root with the intended application's database
and pack storage already configured in the environment. A local run requires an
existing SQLite database with published fixture packs. The seeder uses the normal
practice pack reader and verifies the selected versions against the catalog.
The preview reports counts and IDs without writing data or producing a password.
`--as-of` sets the exclusive end of the 90-day window in India time.

```powershell
python -m backend.tools.seed_analytics_demo --dry-run --seed 42
```

After approval for hosted writes, run the following from an interactive
operator terminal with the application's authorized database and storage
configuration loaded. Replace `PROJECT_REF` with the intended Supabase project
reference. The seeder checks it against the database URL. After commit, it
prints the login and UUIDs and displays the generated password once on the
local console. Repeating the same seed returns the existing batch.

```powershell
python -m backend.tools.seed_analytics_demo --apply --seed 42 --confirm-project-ref PROJECT_REF
```

Use an existing authorized operator database connection for password rotation
or removal. The restricted application database role can seed demo accounts
but lacks the privileges for these two operations. Rotate the password from an
interactive terminal to keep the assessment history and revoke existing sessions.

```powershell
python -m backend.tools.seed_analytics_demo --rotate-password --seed 42 --confirm-project-ref PROJECT_REF
```

Remove the isolated batch and its login sessions with the same seed and project
reference. Cleanup checks the account, profile and completed attempt identities.
Additional attempts, profiles or dependent records cause cleanup to fail and
roll back.

```powershell
python -m backend.tools.seed_analytics_demo --remove --seed 42 --confirm-project-ref PROJECT_REF
```
