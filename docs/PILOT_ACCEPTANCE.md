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
