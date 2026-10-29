# Phase 8 rollback and recovery

These are operator procedures, not approval to execute production actions. Local tests
verify transactional device migration, WAL backup/restore and disposable PostgreSQL
restore. Hosted restore and Pi service recovery remain NOT TESTED.

## Cloud migration failure

1. Keep maintenance/writes paused; preserve backup, safe inventory and failing revision.
2. Run `python -m alembic -c backend/alembic.ini current` with the migration connection.
   Do not stamp, drop tables, reset, or downgrade populated student/library/institute data.
3. Fix the failed additive migration and rerun `upgrade head`; completed earlier revisions
   remain applied. The migration tests cover preservation and populated-downgrade guards.
4. If restoration is necessary, restore the verified dump to a NEW database using
   MIGRATION_RUNBOOK.md. Validate counts and retained object hashes. Switch the backend's
   secret DATABASE_URL through its host settings only after approval and reconciliation.
   Preserve the failed database for investigation. Reconcile any post-backup writes before
   cutover; never restore an older snapshot over newly accepted work.

## Cloud/web deployment or compatibility failure

1. Stop new rollouts and Pi updates; enable host maintenance mode if required.
2. On Render open the service Deploys page, select the recorded successful deployment,
   choose Rollback and confirm Rollback to this deploy. On a linked Vercel project use
   `vercel rollback` then `vercel rollback status` for the previous production deployment.
   These are explicit operator actions;
   no configured deployment IDs or authorized host CLI are available in this checkout.
3. Keep the additive database. Select a build PROVEN compatible with its current revision;
   an old build whose /ready only recognizes the old head may not be usable. Do not
   downgrade the database to satisfy readiness. Record the tested compatibility build
   before production rollout; this is an unresolved deployment gate.
4. Preserve ADMIN_AUTH_SECRET, device credentials, API namespaces and private objects.
   Verify /health, /ready, old v1 device routes, same-origin proxies and exact WEB_ORIGIN.
5. On a browser-only failure, promote the previous web deployment; retain cloud APIs and
   existing attempts. Do not remove compatibility fields or modify stored ownership.

## Pi migration failure / bad release

Use the device repository's ROLLBACK.md. Stop both service writers, preserve the failed
DB including sidecars, restore only into a separate path first, and validate before
explicit cutover. Code rollback requires a build compatible with the existing SQLite
revision. Signed metadata rollback is simulated locally; automatic process activation
and health-based service rollback on hardware are not implemented/verified.

## Failed content sync or revoked authorization

Retain immutable installed bytes and historical attempts. Interrupted/invalid downloads
never replace a valid pack; refresh/retry only after connectivity and authorization are
restored. Keep active attempts on their original version. Never clear pending uploads,
regenerate their UUIDs or relabel institute work as personal. Permanent rejection and
credential revocation show sync attention; see the device runbook for operator recovery.


Provider procedure references checked for this run:
[Render rollbacks](https://render.com/docs/rollbacks),
[Vercel production rollback](https://vercel.com/docs/deployments/rollback-production-deployment),
[PostgreSQL 17 restore](https://www.postgresql.org/docs/17/app-pgrestore.html).
Review target deployment environment variables and environment-group bindings before
traffic switch: rollback artifacts can use prior environment settings. Verify that the
intended DATABASE_URL, stable session secret and exact web origin are still selected.
These procedures have not been executed against a hosted application in Phase 8.
