# Device operation lifecycle

## Desired state versus observed state

LibrarySelection remains the authoritative profile selection. ProfileContentDelivery remains the one unique selection/link delivery record; no parallel job table is introduced. Migration 94bde2efcab6 extends it with operation (install/remove), revision, safe error_code, device_seen_at and completed_at. Existing created_at/updated_at retain request/progress timing. Device automatic-sync reporting is one nullable heartbeat field. Production migration is NOT applied by this task; deploy it with a migration owner before deploying the new runtime.

Selection changes are distinct from device completion. Add to Practice immediately changes the browser selection; Send to Pi creates/reuses queued delivery. Removed selections leave the authoritative catalogue immediately, but deliveries with possible device state become removal_requested and keep a pending row visible to the browser. A selection with no delivery needs no device acknowledgement and completes server removal immediately. Existing completed historical rows previously marked removed remain terminal; upgrading cannot retroactively prove physical removal on old builds.

## Real delivery states

queued (Waiting for Pi when offline) → device_seen (Device received) → downloading → downloaded (Installing) → installed (Ready on Pi), or failed. Existing acknowledgement routes still require DeviceCredential and an authorized active profile link, exact current content and version. Only a successful durable import yields installed. Repeated Send clicks do not duplicate rows. A new version invalidates the old installed acknowledgement and queues delivery again.

## Removal states

operation=remove: removal_requested → device_seen → removing → removed; failed may be retried. Removed means the content is no longer available to this StudyProfile on this Pi. It does not mean every physical byte was erased. Another profile, exact-version history or cache retention may still require those bytes.

The web DELETE locks the selection and delivery, revokes desired selection and creates/reuses its persistent removal state transactionally. Repeated clicks do not rewind progress or create jobs. Conflicting re-add/send waits for acknowledgement. Upload deletion uses existing archival semantics and queues removal for all affected selections; immutable content and history are retained. Archived uploads with pending removals stay in My Uploads; Practice retains detailed progress until completion.

Pi fetches /api/v1/profile-content/{link}/operations using existing DeviceCredential. The endpoint returns a compact catalogue hash, installation status and pending removals. A changed hash causes complete paginated catalogue refresh. The Pi reports received/removing, commits visibility and orphan-attempt reconciliation, verifies profile absence and acknowledges removed. Local reconciliation failure reports LOCAL_RECONCILIATION_FAILED; technical exception details stay in device logs. Lost ACK and restart retries are safe. Monotonic status and revision checks stop late acknowledgements from regressing terminal state or removing a newly reactivated delivery. Completed evidence is never deleted. Partial attempts follow the existing abandonment policy.

Browser polling /api/v1/student/profiles/{profile}/library/operations?ids=... reads only named active selection operations every three seconds while visible; it does not reload the whole Library. Terminal installed/removed/failed states stop fast polling. Failed removal has Retry. The removal card survives browser reload/navigation because it is returned from persisted selection/delivery state. Progress bars represent ordered lifecycle steps, never byte-transfer percentages. Offline text explains that removal waits for reconnect and shows last device heartbeat when available.

## Heartbeat, availability and scheduler

Pi's default automatic reconciliation window is 25 seconds with small jitter, exponential offline backoff to five minutes, independent normal 60-second heartbeat and shared manual-sync operation. An OS lock elects one scheduler across Qt/systemd; another serializes automatic/manual cycles. Automatic Sync defaults ON and is locally persistent; OFF leaves manual sync and critical account verification working. Heartbeat still reports disabled state. Device online is derived from fresh last_heartbeat_at, not browser activity. Account & Devices reports Automatic Sync and pending device changes from persisted operations.

See startup/docs/AUTO_SYNC.md for scheduler, lock, shutdown and offline details. Qt model refresh follows its existing committed-SQLite-change observer; the durable acknowledgement attests profile state, not a rendered frame. Removal does not require waiting for GUI drawing or a reboot.

## Security and migration

No new public tables are introduced. The existing delivery table retains RLS and operation-specific SELECT/INSERT/UPDATE policies for the trusted server-only assessment_backend role. The migration revokes PUBLIC, anon and authenticated table access and grants no DELETE. API account ownership and device/link authorization enforce tenant boundaries; browser sessions cannot post Pi completion. Operation IDs are scoped to the authorized link and guarded by revision. Device A cannot acknowledge B's operation; Account A cannot inspect B's operation status. No secrets are part of progress payloads.

SQLite migration and PostgreSQL API/migration tests use disposable test databases only. The isolated RLS role test requires a dedicated admin test URL with CREATEROLE/CREATEDB; skipping that test is not a security PASS. Production SQL and physical Pi deployment remain separate manual actions. Supabase RLS reference: https://supabase.com/docs/guides/database/postgres/row-level-security

## Rollout

Apply 94bde2efcab6 through the established migration-owner procedure, deploy backend/web, then update the Pi. Do not apply through assessment_backend or silently elevate runtime privileges. No production migration was run here. Old Pi builds can still process installation acknowledgements but cannot finish the new removal lifecycle; the web correctly waits rather than claiming completion. Existing Pi SQLite is retained, including the previous custom-subject migration.
