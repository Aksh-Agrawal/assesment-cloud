# Pre-deployment checklist

Use the verification report for actual results. Required gates:

- [x] Supabase healthy; database revision current and assessment-packs private.
- [x] Production secrets prepared outside source control.
- [x] Exact production backend command passes backend.tools.deployment_check.
- [x] Lightweight /health and database-backed /ready pass.
- [x] CORS_ALLOWED_ORIGINS accepts explicit HTTPS origins; actual host origins are set later.
- [x] NEXT_PUBLIC_API_URL and WEB_ORIGIN configured.
- [x] Backend tests, frontend tests/lint/build and Ruff pass.
- [x] Content upload/validate/publish/assign/catalogue/download passes.
- [x] Attempt ingestion/results/detail/confidence passes.
- [x] Ten identical submissions persist exactly one attempt.
- [x] Pairing/revocation and heartbeat pass.
- [x] Separate privileged migration connection and command prepared.
- [x] Admin bootstrap documented; stable ADMIN_AUTH_SECRET retained.
- [x] Render manifest and Vercel web-root configuration prepared.
- [x] No secrets tracked or exposed to frontend.
- [x] Pi API configuration documented; device repo untouched.
- [x] No hosting deployment during local preparation.

After hosting only: set real HTTPS origins, verify TLS/cookies/CORS and upload limits, rerun both flows, inject ASSESS_API_URL into Pi configuration and verify physical-device connectivity.
