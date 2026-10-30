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

# Phase 8 pilot acceptance evidence — 29 October 2026

Final gate: NOT READY FOR PILOT SIGN-OFF. Physical and actual hosted application
acceptance are mandatory. Local test success must never be reported as physical evidence.
PHYSICAL PI ACCEPTANCE: PENDING.

## Evidence boundary

Both repositories' uncommitted Phase 2-7 work was preserved (cloud master, device main).
No deployment, production schema migration, commit, push or data reset was performed.
The production/runtime Supabase connection was used only for read-only SQL inventory,
private-bucket metadata, and failed read-only backup attempts. Secrets were not logged.

| Item | Result | Evidence |
|---|---|---|
| Cloud upgrade chain | PASS | test_pilot_readiness: baseline and Phases 2/3/4/5/6 to head, repeat and PostgreSQL metadata check; existing seeded migration tests cover data retention |
| Disposable PostgreSQL backup/restore | PASS | pg_dump custom format -> delete test fixture -> pg_restore into disposable test DB -> matching revision/table counts |
| Actual Supabase inventory | PASS | 3244d8fd3de0; 3 devices, 7 attempts, 30 responses, 1 published pack, 0 releases; new feature tables absent |
| Private bucket metadata | PASS | Actual Storage API HTTP 200, public=false; not a full object restore test |
| Actual cloud backup | FAIL | Current runtime role receives permission denied from pg_dump; partial files are not a verified backup |
| Hosted /health and /ready | PASS for older deployment | https://startup-cloud.onrender.com returned 200 for both; readiness applies to deployed older code, not Phase 8 |
| Hosted student/institute features | FAIL / unavailable | Backend student/me returned 404; OpenAPI has 44 paths and no student or institute paths; frontend is older admin portal |
| Device SQLite prefix preservation | PASS | Device tests migrate 2/3/4/5/6 -> 6; original profiles/attempts/responses/order/packs/pending state unchanged; repeat/no-op |
| WAL-safe device backup and restore | PASS | Live writer remains open; SQLite backup API retains committed setting, profiles/attempts/packs; separate restored DB validates |
| Legacy claim safety | PASS (local) | Explicit selected-profile code/confirmation flow; conflict/replay/error tests; legacy attempts still omit ownership after linking |
| Late assignment upload | PASS (local HTTP) | Real paired client + offline engine; remote member removal -> failed/permanent upload, attention status; exact payload retained; no new cloud history row |
| Reconciliation | PASS (local HTTP) | UUID, web/device source, StudyProfile, set/version, assignment, score, response count, retained local failed state and duplicate retry verified |
| Boot-to-app/crash recovery | NOT TESTED | X11 tty1 service + direct fullscreen xinit launcher prepared; restart limit configured; requires real OS/display/logind test |
| Maintenance exit | NOT TESTED (hardware) | Exact operator stop/start/reset-failed commands in device ROLLBACK.md; no student shell escape |
| Signed update activation | NOT TESTED (hardware) | Verification/staging/simulated metadata rollback exist; installed-package service does not consume activation metadata |
| Diagnostics/support redaction | PASS (local) | Existing diagnostics + generated support archive; added password/token/Wi-Fi/service-key/enrollment redaction tests; no DB/answers/credentials archived |
| Physical device access | FAIL | Batch-mode SSH to documented assess@assessdev-proto1.local failed DNS resolution |
| Shared unrelated-account device privacy | NOT TESTED / policy unresolved | Restrict pilot to approved single-account or supervised use; no inferred offline authentication policy |

## Local regression commands

From startup-cloud with disposable TEST_DATABASE_URL and DEVICE_REPO_PATH selecting the
independent checkout: `.venv/Scripts/python -m pytest -q`; Ruff over backend/shared/schemas/tests.
From web: `npm test`, `npm run lint`, `npm run build`, `npm run typecheck`; then all three
`tests/{student,practice,institutes}.browser.mjs` scripts with Playwright available.
From startup: `.venv/Scripts/python -m pytest -q` and Ruff. Latest totals and outcomes
are recorded below after the run completes. All database-resetting fixtures use only
explicitly guarded disposable test databases; no hosted application test fixture was created.

## Required physical evidence ledger (all NOT TESTED)

Record Pi model/OS/architecture/Python, release artifact hash, schema revision, timestamp,
pack IDs/hashes, fixture account/profile/assignment and attempt UUIDs in a protected ledger.
Never record passwords/codes/tokens/keys. Capture these actual observations:

1. Cold boot reaches graphical app -> startup checks -> selected account/profile -> Home
   without a terminal. Boot offline and connect later. Kill app safely; observe bounded
   service restart and operator maintenance exit; recover after start-limit failure.
2. Website link code -> explicit local profile confirmation -> persistent link after restart.
   Invalid, expired, replayed, conflicting and disconnected requests fail safely.
3. Website My Library -> Send to Pi -> selected-profile catalogue -> size/hash/schema
   validated atomic import. Switch to another profile: no private grant/content exposure.
4. Disconnect Wi-Fi; complete answer/confidence/navigation/review/submit/result/review.
   Start another attempt; terminate app/reboot safely; verify original UUID/order/answers/
   confidence/version and Resume. Do not abruptly cut SD-card power.
5. Reconnect and sync completed offline work; local acknowledgement and one cloud row.
   Retry after a lost acknowledgement; History shows independent web/device attempts.
6. Institute join/group assignment/delivery/offline completion/reconnect/sync -> teacher
   sees only assigned authorized result. Personal practice remains private. Remove member
   while offline: rejected work remains local with attention and original context.
7. Revoke credential; local work survives and cloud operations request authentication.
   Re-pair same installation and verify recovery; do not transfer profile ownership.
8. Start v1, publish/download v2, resume v1; new attempt may choose v2. Invalid download
   and signature fail without altering installed content. Test actual software activation
   and failing-release rollback only once a process-level activation path exists.
9. Measure startup, Home render, question/input latency, idle/assessment/sync RAM, disk,
   temperature and throttling. Run 30-60 minutes of representative work, recording elapsed
   time, memory trend, errors, locks/crashes and thermal flags. No measurements exist yet.

## Hosted application ledger (full product flows remain NOT TESTED)

Use uniquely named disposable pilot fixtures and record IDs before any action. Verify
TLS + /health + /ready; student registration/login/profile/library/linking/practice/history/
institute/analytics/account; teacher invite/group/assignment/results; admin publication,
device/release/authorized results. Use two accounts and two institutes for direct UUID
read/write tampering, and NEET/JEE/UPSC for profile delivery/history/privacy boundaries.
Use current device endpoints with paired disposable credentials. Reconcile all evidence.
Clean up only recorded fixtures through supported archive/revoke/unpublish/leave actions;
retain historical evidence. Do not run destructive local fixture suites against hosted DBs.

## Remaining blockers

- Reachable physical Pi and actual core/stability/performance acceptance.
- Verified hosted SQL AND private-object backup/restore with an authorized backup role.
- Authorized additive production migration and reviewed cloud/web deployments; actual
  app origins and hosted product/security evidence.
- Process-level signed-update activation and rollback, or explicitly approved pilot
  exclusion of software self-update. Prepared staging is not deployed recovery.
- Reproducible rollout/previous-compatible artifacts, operator ownership and resolved
  pilot shared-device/offline-auth policy.

See MIGRATION_RUNBOOK.md, ROLLBACK.md and COMPATIBILITY_MATRIX.md for exact procedures.


## Actual local legacy database rehearsal

A protected SQLite online backup of the existing laptop var/assessment-device.db was
restored into an independent rehearsal file and migrated 2 -> 6. All original table rows
were compared, not only counts: 1 profile, 3 attempts, 9 responses and 1 installed pack
survived; question rows/order were retained and no profile was auto-claimed. The source
remains revision 2 and was not opened through Repository. This is laptop legacy evidence,
not a backup or migration of the physical Pi. Evidence: device artifacts/
phase8-local-legacy-backup/rehearsal-result.json (ignored, operator-private).


## Final local verification results

Cloud backend: 148 passed (full suite; disposable PostgreSQL and cross-repository clients
configured). Frontend: 32 passed; all three production-build browser acceptance scripts
passed; build, typecheck and lint passed. Device: 301 passed. Both Ruff checks and Git
whitespace checks passed after fixing a test import ordering issue. New migration/backup
and late-upload reconciliation checks were rerun after their final changes. One existing
Starlette/httpx deprecation warning appears in Python suites; no test failed.
Kiosk launcher: Git Bash `bash -n scripts/kiosk-session.sh` passed. This is syntax-only,
not evidence of systemd/Xorg startup. LF endings are enforced for shell/service files.


## Hosted follow-up using supplied URLs

On 29 October 2026 the user supplied frontend https://startup-cloud-1.onrender.com/
and backend https://startup-cloud.onrender.com/. Read-only checks found:

- PASS: backend /health HTTP 200, status=ok; /ready HTTP 200, database=ok,
  version=0.1.0, migration=current for THAT deployed release.
- PASS: anonymous /api/v1/admin/auth/me and /api/v1/content/catalog return 401.
- FAIL (Phase 8 availability): /api/v1/student/me returns 404; OpenAPI contains 44
  paths with no student or institute routes. No registration or mutation was attempted.
- PASS (older frontend reachability only): actual browser renders the admin/teacher
  login at /login with a Sign in button; no student registration link exists.
- FAIL (Phase 8 frontend availability): /teaching and /analytics return the older generic
  admin shell. /api/student/me returns HTML rather than the current student proxy JSON.
- Physical access still blocked: both aksh@aksh and aksh@aksh.local failed DNS resolution.
  Requested the full SSH command or IP. No host trust was bypassed and no device changed.

The URLs therefore remove the unknown-origin blocker but establish a deployment-version
blocker. No deployment or production migration was authorized/performed. Full hosted
student/teacher/device flows cannot run until the reviewed implementation and additive
schema are deployed after a verified backup. Safe browser evidence is retained in ignored
artifacts/phase8/hosted-browser.json and hosted-login.png.


## Tentative Pi target supplied by user

The user supplied `aksh@192.168.1.50` as a temporary, unconfirmed address. A
batch-mode read-only SSH attempt to port 22 timed out. No device identity was
verified, no host trust was bypassed and no Pi changes were made. Use this target
only as a placeholder until the actual address is confirmed. Physical acceptance
remains PENDING; this is not evidence that the Pi itself is faulty.


## Registration failure follow-up — 29 October 2026

The hosted backend now exposes 32 student routes, indicating the newer application
is deployed. Read-only checks: /health=200; /ready=503 with database=ok and
migration=outdated; student/me=401. Both direct runtime SQL and connected Supabase
SQL confirm Alembic revision 3244d8fd3de0 and no student identity tables.
Registration therefore cannot succeed against this schema. Required reviewed chain:
20261028_01 -> 20261028_02 -> 20261029_01 -> 20261029_02 -> 20261029_03.
No production migration was run. Existing instructions require explicit authorization
for production mutation and a verified backup before rollout.


## Authorized production migration attempt — STOPPED at backup gate

User explicitly authorized backup verification followed ONLY by existing additive
migrations through 20261029_03, with an immediate stop if backup verification fails.

- Backup attempt UTC: 2026-10-29T06:57:47.903014+00:00
- Protected, ignored output directory: `artifacts/phase8/production-backup-authorized-20261029T065747Z`.
- Command path: backend.tools.backup_database.backup using installed PostgreSQL 17
  pg_dump custom format. Credentials came from ignored runtime configuration and were
  not printed or included in process arguments.
- Backup result: FAILED — PostgreSQL backup failed: permission denied.
- Partial dump is NOT a valid backup. No successful manifest or restore verification.
- Safe machine-readable evidence: artifacts/phase8/authorized-backup-result.json.
- Restore/rollback readiness: NOT CONFIRMED for this production backup. The documented
  separate-database restore procedure and prior disposable restore test remain available,
  but neither substitutes for a verified restorable production backup.
- Migration output: NONE; no migration was started, no Alembic revision was changed,
  and no production reset/recreate/truncate/delete or additional deployment occurred.
- Post-migration checks: NOT RUN because the backup gate failed. Earlier read-only
  evidence remains revision 3244d8fd3de0, /health=200, /ready=503 migration=outdated,
  database connectivity OK and student/institute schema absent.

Required to resume: a privileged backup connection provided through local secret
configuration (not chat), or a provider production backup with accessible timestamp,
revision and successful isolated restore/reconciliation evidence. Keep the runtime role
least-privileged; do not grant it broad access merely to bypass the backup gate. Once
backup/restore is verified, use the authorized privileged migration connection to apply
existing revisions in order, stopping on the first failed revision. Production migration
remains unexecuted and registration remains blocked until that prerequisite is satisfied.


## Production migration authorized with backup waived

The user explicitly waived the backup prerequisite and authorized ONLY the existing
additive migrations through 20261029_03. No valid production backup is claimed.
Captured UTC: 2026-10-29T07:02:40.129790+00:00

Before: revision ['3244d8fd3de0']; expected head 20261029_03;
/health=200; /ready=503 (migration=outdated).

| Existing table | Before |
|---|---:|
| admin_users | 1 |
| admin_sessions | 4 |
| devices | 3 |
| device_credentials | 3 |
| pairing_sessions | 4 |
| subjects | 1 |
| chapters | 1 |
| question_sets | 1 |
| content_versions | 1 |
| question_packs | 1 |
| assignments | 2 |
| attempts | 7 |
| attempt_responses | 30 |
| software_releases | 0 |

SQL is generated directly from the existing Alembic PostgreSQL upgrade functions,
including their normal conditional alembic_version update. No hand-written schema
replacement, destructive operation or data claiming is included. Each revision is
applied separately with transactional DDL, and the resulting revision is checked
before proceeding. The privileged connected Supabase migration tool is used because
the runtime role cannot perform DDL. Supabase records its execution metadata separately;
Alembic remains the application schema revision authority.

Preflight issue: existing production tables grant explicit access/RLS policies to
assessment_backend; the new migrations do not provision that deployment-specific role
on new tables. No extra privilege policy is silently added to the authorized SQL.

- 3244d8fd3de0 -> 20261028_01; SQL SHA-256 `f8aa7cc310dfea5d29f414de6133ef6e74a5ad6e9535368ac30f9b1dd4039384`.
- 20261028_01 -> 20261028_02; SQL SHA-256 `8d8967688c7245eeebe2176b230850304f111f95c60466c127fe1072d5848ca1`.
- 20261028_02 -> 20261029_01; SQL SHA-256 `4d1d3960a24d829a607b6d7401fa78078c77b5587b3fd606a7b11b0215027548`.
- 20261029_01 -> 20261029_02; SQL SHA-256 `e3d16992514de16ac39ea63d40268938b3a3d8058d6d64fa31cd38ae2f510efc`.
- 20261029_02 -> 20261029_03; SQL SHA-256 `c0a0134a51a0573f03ef1a92b0d24d46f053131ae9e87045f5e6c4d5a926562b`.


### Authorized migration results (backup waived)

- `3244d8fd3de0 -> 20261028_01`: connected migration tool returned `{"success":true}`; subsequent SELECT verified `20261028_01`.
- `20261028_01 -> 20261028_02`: connected migration tool returned `{"success":true}`; subsequent SELECT verified `20261028_02`.
- `20261028_02 -> 20261029_01`: connected migration tool returned `{"success":true}`; subsequent SELECT verified `20261029_01`.
- `20261029_01 -> 20261029_02`: connected migration tool returned `{"success":true}`; subsequent SELECT verified `20261029_02`.
- `20261029_02 -> 20261029_03`: connected migration tool returned `{"success":true}`; subsequent SELECT verified `20261029_03`.

All five existing upgrades completed successfully in order. Exact generated SQL,
checksums, tool outputs and observed revisions are retained in ignored artifacts/phase8/
{migration-plan.json,production-migration-output.json,20261028_01.sql,20261028_02.sql,
20261029_01.sql,20261029_02.sql,20261029_03.sql}. No later or unrelated migration applied.
No code deployment, commit or push. No reset/recreation/truncation/drop/manual data
rewrite. The additive migrations initialize old attempts as source=device and
ownership_state=legacy_unclaimed without assigning a StudyProfile. All 7 old attempts
remain unclaimed; student/StudyProfile/institute tables are empty.

Post-check UTC: 2026-10-29T07:05:16.025672+00:00; revision `20261029_03`.

| Existing table | Before | After |
|---|---:|---:|
| admin_users | 1 | 1 |
| admin_sessions | 4 | 4 |
| devices | 3 | 3 |
| device_credentials | 3 | 3 |
| pairing_sessions | 4 | 4 |
| subjects | 1 | 1 |
| chapters | 1 | 1 |
| question_sets | 1 | 1 |
| content_versions | 1 | 1 |
| question_packs | 1 | 1 |
| assignments | 2 | 2 |
| attempts | 7 | 7 |
| attempt_responses | 30 | 30 |
| software_releases | 0 | 0 |

No critical table count decreased. This verifies row-count preservation, not a
byte-for-byte backup. No valid production backup exists; the user waived that gate.

| Verification | Result |
|---|---|
| Alembic current revision | PASS: 20261029_03, expected head |
| /health | PASS: HTTP 200, status=ok |
| /ready | PASS: HTTP 200, database=ok, migration=current |
| Student tables | PASS: all created |
| Institute tables | PASS: all eight created |
| New tables protected with RLS | PASS: 18 tables; anon/authenticated grants revoked by migrations |
| Student registration/login | FAIL: both HTTP 503; backend role lacks permissions on new identity tables |
| StudyProfile/link/library/practice/history/institute user flows | BLOCKED: cannot obtain a student session until runtime permissions are provisioned |
| Anonymous student routes | PASS auth boundary: HTTP 401 for profiles, library, institute, links, practice, history |
| Anonymous admin routes | PASS auth boundary: HTTP 401 for auth/me, devices, content and institutes |
| Authenticated device catalogue | PASS: existing local device credential returned HTTP 200; credential never logged |
| Device claim/current/heartbeat/attempt route boundaries | PASS: anonymous requests HTTP 401 |
| Pairing status contract | HTTP 422 for missing X-Pairing-Claim header; expected validation; no pairing created |
| Admin authenticated CRUD / new pairing / attempt upload / heartbeat write | NOT TESTED end-to-end: avoided additional production records/writes; auth-boundary checks alone do not establish full operation |

Production issue: assessment_backend is a trusted server-only role with no BYPASSRLS.
Existing tables have explicit grants and policies for that role; all 18 new tables
have neither SELECT/INSERT grants nor runtime policies. Readiness only verifies DB
connectivity/schema revision and does not detect this configuration gap. Supabase
security advisor confirms 18 informational RLS-enabled/no-policy findings:
https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy
RLS remains enabled and no public/client access is granted.

The unsuccessful registration used a generated disposable example.test identity;
privileged post-check confirms zero student accounts/profiles, so no fixture was
persisted and no cleanup deletion was performed. No real user's credentials were used.

A scoped deployment-permission follow-up is necessary to make the already-deployed
backend operate: grant required DML on exactly these new tables to assessment_backend
and add policies restricted to that server role, mirroring the existing trusted backend
boundary. Do NOT grant anon/authenticated, disable RLS, grant BYPASSRLS or broaden DDL.
This is outside the exact existing migration SQL, so it was not silently applied.
Functional acceptance remains FAIL until that follow-up is authorized and verified.

Evidence: artifacts/phase8/waived-pre-migration.json, waived-post-migration.json,
post-migration-boundaries.json and production-migration-output.json. Backup failure
and earlier blocked attempts remain in this chronological evidence log; this authorized
waiver supersedes their backup gate only for the five migrations executed here.


## Authorized Phase 2-6 scoped backend access

User explicitly authorized minimum DML grants and role-restricted RLS policies on
exactly the 18 new Phase 2-6 tables. Application authorization remains in FastAPI.
Applied via connected Supabase migration `phase_2_6_scoped_backend_runtime_access`;
tool returned `{"success":true}`. Exact SQL: docs/PRODUCTION_BACKEND_ACCESS.sql.
The application Alembic revision remains 20261029_03. No application deployment.

| Table | Granted table privileges | Additional column privilege | Backend need |
|---|---|---|---|
| student_accounts | SELECT, INSERT | UPDATE(status) | Registration/auth lookup; UPDATE(status) is required solely for PostgreSQL FOR UPDATE joined locks during device profile claim/authorization. |
| student_password_credentials | SELECT, INSERT | None | Password enrollment and verification; no reset/delete API. |
| student_sessions | SELECT, INSERT, DELETE | None | Authenticate, create session, delete exact session on logout. |
| study_profiles | SELECT, INSERT, UPDATE | None | Create/list/edit/archive profiles; joined row locks. |
| profile_link_sessions | SELECT, INSERT, UPDATE | None | Create, cancel, expire and consume one-time linking intents. |
| profile_device_links | SELECT, INSERT, UPDATE | None | Claim, read and revoke mappings; row locks. |
| student_library_publications | SELECT, INSERT, UPDATE | None | Read and explicitly toggle library publication. |
| library_selections | SELECT, INSERT, UPDATE | None | Select and soft-remove/re-add content; row locks. |
| profile_content_deliveries | SELECT, INSERT, UPDATE | None | Queue, acknowledge and soft-remove deliveries. |
| practice_sessions | SELECT, INSERT, UPDATE | None | Create/read/save/complete browser drafts with revision locks. |
| institutes | SELECT, INSERT | None | Create institute and read scope; no edit/delete backend operation. |
| institute_staff_memberships | SELECT, INSERT, UPDATE | None | Create role memberships, edit role and revoke. |
| institute_memberships | SELECT, INSERT, UPDATE | None | Invite, accept, leave, revoke, re-enroll; row locks. |
| institute_invitations | SELECT, INSERT, UPDATE | None | Create/read/cancel/consume/reject invitations. |
| institute_groups | SELECT, INSERT | None | Create/list groups; no edit/delete endpoint. |
| institute_group_members | SELECT, INSERT | None | Add/list group membership; no removal endpoint. |
| institute_assignments | SELECT, INSERT | None | Create/list fixed-version assignments; no mutation/delete endpoint. |
| institute_assignment_recipients | SELECT, INSERT | None | Create immutable recipient snapshot; read results/authorization. |

For each granted operation a policy named assessment_backend_select/insert/update/delete
(as applicable) is created FOR that operation TO assessment_backend only. SELECT/DELETE
use USING(true); INSERT uses WITH CHECK(true); UPDATE uses USING(true) WITH CHECK(true).
These policies trust only the existing server role; end-user account/institute isolation
is enforced by the existing FastAPI ownership/membership checks, tested below. No FOR ALL
policy is added. There are 48 operation-specific policies across 18 tables.

The student_accounts column UPDATE(status) is required for the existing joined SELECT
FOR UPDATE used by profile claims and device authorization. No table-wide account UPDATE
is granted. StudentSession deletion is needed for logout; all other new tables have no
DELETE grant. No TRUNCATE/REFERENCES/TRIGGER, schema CREATE, role membership, ownership,
SUPERUSER, BYPASSRLS, CREATEROLE or CREATEDB is added. No sequence/identity privileges are
added: catalogue inspection found zero owned serial/identity sequences on the 18 tables
(they use application-generated UUIDs or foreign/composite keys).

The operation grants affect no legacy table or policy. RLS stays enabled. Nothing is
granted to PUBLIC, anon or authenticated. Existing Supabase trusted service-role defaults
are not broadened; server keys remain private. No reset/truncate/drop/recreate/data rewrite
or unrelated code deployment is performed. Named example.test API fixtures are used only
for this authorized hosted verification and their IDs/status are recorded separately.


### Scoped access post-change verification — PASS

Hosted verification UTC: 2026-10-29T07:13:31.648432+00:00 through 2026-10-29T07:15:28.607680+00:00.
Run `p8-846400ba46be`: 113 HTTP checks matched their expected status.

- PASS: registration 201; login, /student/me and logout 200; logged-out session 401.
- PASS: StudyProfile create 201, list/edit/archive 200.
- PASS: one-time link generate/read/cancel; real device-authenticated claim/current/list;
  later revoke succeeds. The claim exercises joined row locks with column-only account UPDATE.
- PASS: library catalogue/list/select, Send to Pi, linked-profile catalogue and download
  acknowledgement. Original publication eligibility was restored after verification.
- PASS: personal and assigned browser practice start 201, save/submit 200, idempotent
  repeated submit, result and History 200. Two completed test attempts remain retained.
- PASS: institute creation, teacher membership/list, invitation preview/consent, group
  membership, assignment, student work, teacher assignment results, leave and staff revoke.
- PASS: cross-account profile/library/link/history/practice/institute-work/analytics access
  denied 404; foreign linking denied; foreign invitation and membership mutation denied.
- PASS: teacher scoped to Institute A cannot see Institute B members/groups/assignments/
  content/analytics/results (404), and cannot see global results (403) or personal attempt
  via assigned-result route (404). Teacher access stops after its membership is revoked.
- PASS: existing admin login, auth/me, devices, content, assignments, results, dashboard,
  releases, settings and institutes all 200 with the existing operator credential.
- PASS: existing authenticated device catalogue 200 both before and after all verification.
- PASS: final /health=200 and /ready=200, migration=current; Alembic remains 20261029_03.

Explicit database checks verify exactly the planned table-level privileges on all 18
new tables. Non-required UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER privileges are absent;
student_accounts UPDATE is limited to status. Each of the 48 new policies targets only
assessment_backend. PUBLIC has no table ACL grant; anon/authenticated have no table OR
column DML/REFERENCES privileges. RLS remains enabled on every new table and owners
remain postgres. Backend SUPERUSER/BYPASSRLS/CREATEDB/CREATEROLE are all false.
All legacy table ACLs/owners/RLS and legacy policies were compared to the pre-change
snapshot and are byte-for-byte unchanged in the captured metadata. No sequence grants
were needed or added. Supabase security advisor returns zero findings after this change.

Exact privilege and policy evidence (including each policy's table/name/command/roles/
USING/WITH CHECK): artifacts/phase8/runtime-access-verified.json. Before snapshot:
artifacts/phase8/runtime-access-before.json. Apply result: runtime-access-apply-result.json.
Per-table operation justification: runtime-access-plan.json. HTTP status evidence and
named fixture UUIDs: hosted-runtime-acceptance.json. No passwords, sessions, raw link
codes or device tokens appear in these evidence files.

First verification run was interrupted by a transport ReadError after 50 successful
HTTP status checks; it is retained separately in hosted-runtime-acceptance-first.json.
No database permission failure occurred. Its fixture device link was explicitly revoked
(first-run-retention.json); its two named test accounts/profiles and one unfinished draft
remain as historical verification fixtures. No credential/token was disclosed; sessions
from that interrupted run expire under the existing 12-hour policy. The subsequent run
used bounded retries for GET only and completed successfully. It revoked its device link,
removed its library selection through soft-removal, archived its profiles, left the test
institute, revoked the teacher membership and logged out its student/admin/teacher sessions.
The named test accounts, two test institutes, one teacher account, assignment, group and
completed results remain retained rather than deleting evidence. Teacher account has no
active institute membership. Publication eligibility was restored to its original value.
Temporary fixture access details for the completed run are stored only in an ignored,
operator-private NTFS-restricted directory; they are not included in documentation or logs.

No application code changed or deployed. No existing/legacy policy was weakened. No
production table reset/truncate/drop/recreation or ownership/role elevation occurred.
This resolves the registration runtime-permission blocker. It does not establish full
physical Pi acceptance or retroactively verify the waived production backup.

Applied SQL file SHA-256: `19aab4f347aaf93b64937fea91775a2f171e16e730cf65462b74c0ee3e1f4c60`.
