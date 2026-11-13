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
