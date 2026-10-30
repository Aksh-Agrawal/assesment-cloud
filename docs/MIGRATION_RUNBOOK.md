## Production migration repair — 29 October 2026

Root cause: deployed workflow backend expects `20261029_04`; production remained at
`20261029_03`. `/ready` reads the single Alembic revision and compares it with
`ALEMBIC_HEAD = "20261029_04"`. The Docker entrypoint starts Uvicorn without migrations.
Database connectivity and liveness were healthy. No readiness code change was needed.

Initial Git state: clean, master, commit `7bdcfba83e3d3683ae7ec8e0e1f34e7948a89e61`,
matching origin/master. All twelve migration files were inspected: one linear chain,
one head, no duplicates, wrong parents or missing links. Hosted and local OpenAPI matched
exactly (107 paths). This verifies the API contract, not the deployed container hash.

Only pending migration: `20261029_04_student_workflow.py`, parent `20261029_03`.
Additive changes: account_device_links with restrictive ownership foreign keys, UUID key,
state/timestamps and two active-only uniqueness indexes; question_sets.owner_account_id
(nullable restrictive FK) and archived (false default). No demo seeding or resource-type
change. Existing profiles, attempts, packs and ownership are not reassigned or deleted.

Local tests: six passed. Fresh -> head and 20261029_03 -> head on SQLite/PostgreSQL,
repeat/no-op, exact seeded data preservation, graph/readiness agreement and restricted-role
RLS/grants tests. Evidence: artifacts/migration-repair-local.txt. No backup was required,
created or attempted, per the user's explicit instruction for this repair.

Production target verified: Supabase project `zauazasjyylluogrxkjw`, assessment-cloud,
ap-south-1. Runtime assessment_backend lacks CREATE/table ownership; it was not elevated.
The user enabled Supabase; its postgres operator applied Alembic-generated SQL once:

```sh
python -m alembic -c backend/alembic.ini upgrade 20261029_03:20261029_04 --sql
```

Supabase migration: `20261029091611`, `alembic_20261029_04_student_workflow`.
This executed the actual migration DDL and Alembic-generated conditional version update
in the same transaction. No stamp or independent version-table edit was used.
SQL SHA-256: `F37B64AE2060E6DC7233004B8CEB5B8C0B1A81EB46D8C236D6E61A27DB703707`.

RLS: enabled on new table; PUBLIC has no grants; anon/authenticated blocked.
assessment_backend: SELECT/INSERT/UPDATE only, with separate operation-specific policies;
DELETE/TRUNCATE/REFERENCES/TRIGGER denied. Account updated_at UPDATE grant supports serialized
profile creation. No new sequence exists. Existing ownership SELECT/INSERT and archive/title
UPDATE permissions verified. Runtime remains NOSUPERUSER/NOBYPASSRLS.

Production after: Alembic current and heads both `20261029_04 (head)`.
Backend https://startup-cloud.onrender.com/health: 200, status ok.
Backend https://startup-cloud.onrender.com/ready: 200, status ready, database ok, migration current.
Frontend https://startup-cloud-1.onrender.com/health and /ready return catch-all HTML and are
not backend readiness evidence.

All 32 pre-existing application tables retained identical counts and row fingerprints
immediately after migration, before intentional hosted validation fixtures. Only aggregate
counts/checksums were recorded; no row backup was made. New nullable/default columns were
excluded from old-row fingerprint comparison.

Hosted API checks passed: registration/login/me; profiles 1/2/3 and clean fourth rejection;
Account & Devices; Pi code request, student preview/confirm, credential claim and automatic
profile sync; heartbeat/catalogue; private upload preview/save, owner catalogue/selections;
browser practice/save/submit/history; private Pi download with size/hash/schema validation,
offline practice/resume and idempotent attempt upload; institute/work and analytics placeholder;
foreign profile/upload/history/device ownership rejection; existing admin login/content read,
new validation content upload/validate/publish/read and device-specific assignment/download.
No global demo seed or public library publication was made. Explicitly labeled validation
accounts/profiles/devices/content/results remain retained. No physical Pi changes occurred.

Browser check: PASS. Hosted profile-limit UI, manual MCQ preview/private save, Account &
Devices, Practice & Downloads, History, Institute and Analytics loaded without nonempty
application errors. Earlier test-fixture issues (required explanation, heading encoding,
empty Next.js alert region) were corrected without changing application/validator logic.

No migration source fix, application deployment, commit, push, data reset, truncate, drop or
production schema recreation was performed. This resolves migration readiness, not physical
Pi acceptance. Earlier evidence below is historical and superseded where stated above.

---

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

## Production migration repair — 30 October 2026

Production was at 20261029_04 while readiness expected 20261030_01.
The Docker command starts Uvicorn only; privileged migrations are an operator
step because assessment_backend cannot perform DDL on postgres-owned tables.
Inspected the linear Alembic history and single head, production revision,
existing delivery constraint, RLS and policies. Rehearsed upgrades locally on
SQLite and disposable PostgreSQL databases: migration-repair and restricted-role
permission suites passed (6 tests). Applied the pending delivery-status constraint
change and its RLS/revoke/grant statements through the privileged Supabase
migration connector; existing three backend policies were retained. Updated
Alembic revision in the same migration to 20261030_01.

Verified production revision 20261030_01, delivery RLS enabled, three backend
policies, SELECT/INSERT/UPDATE allowed, DELETE denied, anon SELECT denied.
https://startup-cloud.onrender.com/ready returned HTTP 200 with database=ok and
migration=current. No production database reset or recreation occurred.
Local PostgreSQL test servers were stopped after verification.
