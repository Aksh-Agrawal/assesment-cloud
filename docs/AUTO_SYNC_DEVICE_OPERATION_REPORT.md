# AUTO-SYNC + DEVICE OPERATION PROGRESS REPORT

## ARCHITECTURE
Auto-sync scheduler: app.sync.scheduler.AutoSyncScheduler; started by Qt launch and reused by the systemd entry point. Worker owns its own SQLite connection; network runs outside the GUI thread.
Default interval: 25 seconds plus 0–2 seconds jitter. Local two-second wake-up checks read settings only.
Backoff: 25 / 50 / 100 / 200 / 300 seconds maximum, reset by successful contact. Offline heartbeat retries also back off.
Concurrency protection: OS scheduler-owner lock plus cycle lock. Automatic/manual cycles serialize; repeat manual clicks join/wait through the existing worker boundary rather than overlapping reconciliation.
Startup behavior: UI launches promptly; initial worker cycle due immediately. Offline state never blocks the QML startup flow.
Network-return behavior: fresh Online evidence, Wi-Fi reconnect, successful account/profile sync and re-enabling automatic sync wake the next cycle early.

## WEB → PI DELIVERY
Queued: existing unique ProfileContentDelivery row saved by Send to Pi.
Waiting for Pi: shown from queued state and heartbeat freshness.
Device received: existing authenticated device_seen acknowledgement.
Downloading: real download phase acknowledgement.
Installed: downloaded phase is shown as Installing after verification, then installed only after durable Pi import.
Failed: real failure state and retry; no elapsed-time or invented byte percentage.

## WEB → PI REMOVAL
Removal requested: desired selection becomes removed; delivery operation changes to remove and revision advances, transactionally.
Waiting for Pi: persisted removal_requested row survives reload/navigation/offline time.
Device received: revision-bound, device-authenticated operation progress.
Removing: Pi begins authoritative catalogue reconciliation.
Removed: acknowledgement follows committed profile availability and stale partial-attempt reconciliation; does not mean storage bytes erased.
Failed: safe LOCAL_RECONCILIATION_FAILED code; browser Retry and automatic repeat are recoverable and idempotent.

## WEB UX
Library state: immediate In Practice selection feedback; concise Removing state for pending removal.
Practice & Downloads: distinct Browser Ready and Pi lifecycle; pending removal cards remain until all relevant device acknowledgements finish.
Progress bar: discrete lifecycle step counts with text, never fabricated transfer measurements.
Offline device messaging: waiting/reconnect explanation and last heartbeat time. Per-delivery heartbeat metadata avoids confusing another device's availability with the target Pi.
Toast notification: existing action toasts retained; confirmed removal updates the status message after terminal polling. No new notification infrastructure.
Live updates: active selection operation IDs poll every three seconds while visible; terminal states stop fast polling. My Uploads archival uses the same persistent operations and named-ID polling rather than reloading the entire Library.

## PI
Automatic sync toggle: persisted, default ON; Settings description and local countdown. OFF stops automatic content/profile/result refresh, while heartbeat and critical startup/account verification remain independent.
Manual Sync Now: existing Settings control calls the same locked run_cycle(refresh=True), including when automatic sync is OFF.
Catalogue refresh: compact manifest hash; unchanged snapshots reuse cached complete metadata. Downloads are bounded and rotate across profiles.
Content download: exact-byte hash/schema validation and existing atomic importer; installed acknowledgements follow durable import.
Content removal: authoritative eligibility cache transaction plus existing orphan-attempt repair; physical pack content retained.
Qt model refresh: existing SQLite revision observer clears invalid pack/resume state and emits model signals without restart. ACK attests durable profile state, not a rendered frame.
Acknowledgements: device-only completion; operation revision and terminal monotonicity reject stale cross-generation updates. Restart after lost ACK is safe.
Cloud/sync status: canonical cloud contact state stays in use; the sync label covers the whole refresh and reports content failure rather than falsely declaring success from a heartbeat.

## PROFILE ISOLATION
Profile A: removal revokes only A's selection/grants and closes invalid A partial work.
Profile B: independently selected copy remains available.
Shared physical pack: not deleted. Exact version references, metadata and historical questions remain.

## HISTORY
Completed attempts preserved: verified through real Pi SQLite integration and existing history regressions.
Partial attempt reconciliation: revoked incomplete attempt becomes abandoned and releases the active-profile lock; answers/order retained.

## SECURITY
Device acknowledgement auth: existing DeviceCredential + active owned profile-link authorization; browser student session alone cannot complete Pi operations.
Cross-account: operation-status endpoint validates profile/account ownership and selection IDs.
Cross-device: operation ID must belong to the authorized link; foreign device/link and stale revisions rejected.
RLS: existing table RLS and per-operation backend policies retained; PUBLIC/anon/authenticated access revoked; backend SELECT/INSERT/UPDATE only, no DELETE. No new public job table.
Privileged security validation: isolated PostgreSQL RLS role test was attempted but SKIPPED because the supplied test role lacks CREATEROLE/CREATEDB, and assessment_backend/anon/authenticated roles do not exist in that test cluster. This is an explicit unverified coverage gap, not a security PASS. No production role elevation or mutation was attempted.

## TESTS
Automatic upload/add: custom-subject and existing private upload tests plus real browser upload remain covered.
Automatic delivery: real scheduler/shared service/Pi SQLite against authenticated cloud routes, no manual Sync Now.
Automatic removal: same integration verifies committed removal and terminal web state.
Pi offline removal: web remains removal_requested while offline; reconnect cycle completes it.
Reconnect auto-sync: unit test bypasses long backoff on local network/account wake-up; verified Online resets failure backoff.
Auto-sync disabled: persisted toggle; background refresh stops, heartbeat continues.
Manual sync: same operation reconciles with automatic mode disabled.
Restart recovery: lost removed-ACK response and recreated scheduler; no duplicate jobs or stale cards.
Profile isolation: A hidden/B retained with one physical pack.
History preservation: completed row retained, invalid partial abandoned, exact content retained.
Cloud backend: 119 passed, 71 PostgreSQL-marked/parameterized cases deselected in the broad local run (376.77 seconds). Focused current API/removal/reconciliation/device integration subset: 10 passed; migration/legacy-link/institute/readiness subset: 12 passed; PostgreSQL Library tests: 6 passed. Privileged role test skipped as described above.
Cloud frontend: 33 unit tests passed; typecheck, ESLint and production Next.js build passed.
Browser E2E: PASS, real production Next/browser/backend test, including receipt/download/install transitions, persistent removal after page reload and device-confirmed completion without manual browser refresh. Screenshots in the tool-reported temporary directory.
Pi tests: 357 passed in 47.15 seconds (full tests directory).
Qt tests: passing full/offscreen and focused toggle/model tests; no fragile asset paths introduced.
Ruff: both repositories pass. Whitespace checks pass.
Warnings: existing Starlette/httpx deprecation warning only in completed Python runs.

## MIGRATION REQUIRED
YES.
Migration name: backend/alembic/versions/94bde2efcab6_device_operation_lifecycle.py.
RLS included: existing RLS retained/enforced; public/browser grants revoked, existing operation-specific backend policies retained.
Production applied: NO.
Rollout: migration-owner applies additive migration, then backend/web deployment, then Pi update. Preserve both existing databases/history. The earlier custom-subject work was already uncommitted at task start and has been preserved; it is not undone by this task.

## FILES CHANGED

### startup

- app/api/heartbeat.py
- app/config.py
- app/content/client.py
- app/content/profile_library.py
- app/core/models.py
- app/data/db.py
- app/data/scheduler_state.py
- app/data/migrations/README.md
- app/sync/service.py
- app/ui/device.py
- app/ui_qt/controllers/settings_controller.py
- app/ui_qt/main.py
- app/ui_qt/qml/screens/SyncScreen.qml
- schemas/pack.schema.json
- tests/content/test_profile_library.py
- tests/integration/test_database.py
- tests/integration/test_student_identity.py
- tests/test_ui_qt.py
- app/data/migrations/0007_custom_subjects.sql
- app/sync/locking.py
- app/sync/scheduler.py
- docs/AUTO_SYNC.md
- docs/CUSTOM_SUBJECTS.md
- tests/integration/test_custom_subjects.py
- tests/unit/test_auto_sync.py

### startup-cloud

- backend/app/api/routes/account_devices.py
- backend/app/api/routes/health.py
- backend/app/api/routes/heartbeat.py
- backend/app/api/routes/library.py
- backend/app/api/routes/uploads.py
- backend/app/db/models.py
- backend/app/services/library.py
- backend/tests/test_content.py
- backend/tests/test_end_to_end.py
- backend/tests/test_institute_e2e.py
- backend/tests/test_library.py
- backend/tests/test_library_e2e.py
- backend/tests/test_migration_repair.py
- backend/tests/test_migrations.py
- backend/tests/test_pilot_readiness.py
- backend/tests/test_profile_link_e2e.py
- backend/tests/test_workflow_permissions.py
- backend/tools/smoke_supabase.py
- schemas/pack.schema.json
- shared/models.py
- web/components/account-devices.tsx
- web/components/student-library.tsx
- web/components/student-uploads.tsx
- web/lib/student-api.ts
- web/tests/library.test.mjs
- web/tests/student.browser.mjs
- backend/alembic/versions/94bde2efcab6_device_operation_lifecycle.py
- backend/app/services/device_operations.py
- backend/tests/test_auto_sync_e2e.py
- backend/tests/test_device_operations.py
- docs/CUSTOM_SUBJECTS.md
- docs/DEVICE_OPERATION_LIFECYCLE.md
- tests/test_custom_subjects.py

## PHYSICAL PI VALIDATION
NOT YET VERIFIED. Real Pi touchscreen, network/power interruption and production cloud/web acceptance are still manual follow-ups. Automated browser + real device SQLite/HTTP tests do not imply a physical Pi PASS.

## FINAL STATUS
Implementation and automated validation complete. Broad local cloud suite: 119 passed; PostgreSQL Library subset: 6 passed; Pi suite: 357 passed; web unit tests: 33 passed; production browser E2E: passed. Build/typecheck/lint/Ruff/whitespace checks pass. The isolated privileged RLS role test is unverified due missing test-admin privileges; physical Pi validation is not yet verified. No deployment, production migration or commit was performed.

AUTO-SYNC + DEVICE OPERATION PROGRESS: PASS
