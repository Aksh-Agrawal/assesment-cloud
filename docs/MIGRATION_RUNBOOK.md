# Phase 8 migration runbook

Production mutation and deployment are separate operator actions. None was performed.
Use a maintenance window, an authorized migration role, and a verified backup. Never
set TEST_DATABASE_URL to a hosted database: fixtures intentionally destroy test schemas.

## Actual inventory (29 October 2026)

Read-only Supabase inventory found revision 3244d8fd3de0, 3 devices, 7 attempts,
30 responses, 1 published pack and 0 releases. Student/profile/link/library/institute
tables are absent (reported null, not zero). The private bucket metadata returned
HTTP 200 with public=false. These initial observations did not verify hosted app endpoints. Subsequent checks of
https://startup-cloud.onrender.com and https://startup-cloud-1.onrender.com verified
older-version liveness/login only; student and institute APIs are absent. See PILOT_ACCEPTANCE.md.
The current runtime connection cannot complete pg_dump: permission denied. Partial
files in ignored artifacts/phase8/remote-cloud-backup* are NOT backups. An authorized
backup role or provider backup is required; never broaden runtime grants to bypass this.

## Exact preflight and backup

From startup-cloud, load DATABASE_URL from approved secret storage into the operator
process; use the intended connection role, never a credential in command arguments.
Create an operator-only backup parent directory and pause writes during inventory,
backup and reconciliation. On Windows restrict its ACL to the operator; on Linux use
umask 077. Commands below assume PostgreSQL client binaries are on PATH.

```sh
python -m backend.tools.inventory > /secure/phase8-inventory-before.json
python -m alembic -c backend/alembic.ini current
python -m alembic -c backend/alembic.ini heads
git rev-parse HEAD
git status --short
python -m backend.tools.backup_database /secure/phase8-backup
pg_restore --list /secure/phase8-backup/database.dump > /secure/phase8-backup/toc.txt
```

On Windows pass --pg-bin "C:/Program Files/PostgreSQL/17/bin" to backup_database.
The tool refuses an existing output directory, uses a repeatable-read inventory,
pg_dump custom format, and records UTC time, schema revision and SHA-256. No password
appears in argv/output. The inventory precedes the dump; it is not an exported snapshot
shared with pg_dump. Keep writers paused when comparing these counts.

Preserve private content objects separately: obtain a provider-side bucket snapshot or
export exact object bytes with the authorized storage operator, record object paths,
sizes and SHA-256 in a protected manifest, and verify an isolated download against each
published pack hash. A SQL dump does not contain Storage object bytes. This provider
backup/restore is NOT TESTED in Phase 8. Retain existing immutable content objects.
Keep stable session secrets and trusted public keys in secret/config management.

## Restore validation before rollout

Provision an EMPTY isolated PostgreSQL database, with required application roles
provisioned by the DBA and extensions available. Never target the active hosted DB.
Set libpq PGHOST, PGPORT, PGUSER, PGPASSWORD, PGSSLMODE and PGDATABASE through approved
secret storage for that isolated destination; PGDATABASE is a database name, not a URL.

```sh
pg_restore --no-owner --no-acl --exit-on-error --dbname "$PGDATABASE" /secure/phase8-backup/database.dump
python -m backend.tools.inventory > /secure/phase8-inventory-restored.json
```

For the inventory command, DATABASE_URL must also select the isolated destination.
Compare revision, table counts, selected attempt UUIDs/responses/content versions and
pack object hashes with the original protected record. Do not approve a backup from
pg_restore --list alone. The disposable LOCAL PostgreSQL dump/restore and count/revision
reconciliation passed; an actual hosted full restore remains NOT TESTED.

## Additive upgrade and release order

Current chain: 3244d8fd3de0 -> 20261028_01 -> 20261028_02 -> 20261029_01 ->
20261029_02 -> 20261029_03. Phases 7 and 8 add no schema migration.

1. Verify SQL AND content backup restore, inventory, release artifact checksum, and
   a reproducible release manifest including dirty/untracked source. HEAD alone does
   not identify this uncommitted implementation. Record previous deploy artifact.
2. Rehearse the upgrade on the restored copy and run compatibility/reconciliation.
3. Stage the compatible cloud release without traffic. Keep the old service or a
   maintenance response active until the schema is upgraded: new /ready requires head.
4. With the authorized migration DATABASE_URL loaded, execute:

```sh
python -m alembic -c backend/alembic.ini upgrade head
python -m alembic -c backend/alembic.ini upgrade head
python -m alembic -c backend/alembic.ini check
python -m backend.tools.inventory > /secure/phase8-inventory-after.json
```

5. Switch traffic to the staged cloud only after /health and /ready return 200 and
   runtime-role permissions cover new tables. Keep old v1 routes enabled. Verify the
   existing device's pairing, catalogue, download, upload retry and heartbeat.
6. Deploy web with API_URL (or NEXT_PUBLIC_API_URL) and WEB_ORIGIN; verify real
   student, teacher and admin sessions, HTTPS, Secure/HttpOnly cookies and origin policy.
7. Back up and update one Pi using the device runbook; verify physical core scenarios.
8. Reconcile UUID/source/profile/version/assignment/score/response count and local
   acknowledgement for every fixture, then widen pilot rollout. Retire old routes only
   in a later explicitly approved release after client inventory proves readiness.

## Production go/no-go checklist

- [ ] Restorable SQL and private-object backups verified; current revision recorded.
- [ ] Reproducible new/previous release artifacts and hashes recorded.
- [ ] Restored-copy migration dry-run, repeat/no-op, compatibility and reconciliation pass.
- [ ] Authorized migration role available; runtime stays least-privileged.
- [ ] Rollback trigger, maintenance operator, previous compatible cloud/web builds recorded.
- [ ] Backend/web deployment environment and actual origins verified.
- [ ] Old-client compatibility window and cloud-before-client order confirmed.
- [ ] Physical Pi acceptance and post-deploy reconciliation signed off.

Stop on schema drift, count mismatch, privacy failure, missing bytes, duplicate UUIDs,
/ready failure or failed restore. Follow ROLLBACK.md; do not reset data or stamp revisions.
