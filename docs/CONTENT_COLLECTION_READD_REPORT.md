# CONTENT COLLECTION + RE-ADD RECONCILIATION REPORT

## ROOT CAUSE

Why removal survived re-add: `POST profiles/{profile}/library` restored selection
membership but retained the delivery's `operation=remove` and terminal removed state.
It explicitly rejected re-add while removal was pending. Only an additional Send
operation could restart a completed removal, leaving latest user intent disconnected.

Delivery/removal state conflict: desired Practice membership and a historical device
operation could disagree indefinitely. Install acknowledgements had no generation
binding; manifest tokens only described pack bytes, not desired-state generations.

Frontend duplicate/conflicting state: the existence of any selection row, including
`status=removed`, produced In Practice. My Library used Practice selections rather
than saved collection membership. Removal had a separate wrapper and fallback paths
that could attach the first delivery to another link and duplicate device blocks.
Completed removal still rendered a Removing badge. Timestamp serialization was not
uniform across initial mutation and subsequent reads, breaking response ordering.

## PRODUCT MODEL

- Catalog: discoverable published official content and the account's private uploads.
- My Library: account-level saved/removed membership in `saved_library_items`.
- Practice: active/removed profile membership in existing `library_selections`.
- Device: desired present/absent intent and current revision on the existing unique
  selection/link delivery row. Re-add restores delivery only for existing recipients;
  first-time device delivery remains the explicit Send to Pi action.

## MY LIBRARY

Add: PUT `/api/v1/student/collection/{set_id}`; idempotent and account scoped.

Remove: DELETE the same endpoint; only saved membership changes. My Library refetches
and the item disappears immediately. Practice and device delivery remain unchanged.

Official content behavior: unsaving never modifies global packs or publication;
All still discovers the item and saving again restores membership.

User-upload behavior: unsaving never archives bytes, content versions or history.
My Uploads retains its separate, explicitly confirmed Archive action. Private upload
ownership remains enforced; another account cannot save/read the private upload.

## REMOVE → RE-ADD

Desired state: Practice active means present for its existing delivery recipients;
Practice removed means absent. `request_present` supersedes remove state in place.

Generation/revision: every direction change increments the existing monotonic
revision. Add twice and remove twice retain one intent and one unique delivery row.

Removal superseding: pending, in-progress and completed removal become a queued
install generation on re-add. Receipt/completion/error/pack acknowledgements clear.

Late ACK handling: removal ACK requires exact operation and revision plus removed
selection intent. Install ACK carries operation ID and revision from fresh catalogue
metadata. Stale ACKs return `409 operation_superseded` without overwriting intent.
Legacy revision-less ACKs are accepted only for original revision 1; subsequent
generations require an updated device client. Deploy the device repair with cloud.

Existing stale record repair: migration backfill repairs active selections with
remove/removed delivery state into queued install, and removed selections with
install operations into removal_requested. Conditional updates are repeat-safe and
increment only contradictory rows. No delivery row or physical device data is deleted.

## PI RECONCILIATION

Latest intent: operations snapshot tokens include revisions/direction as well as pack
metadata, forcing a fresh catalogue on remove/re-add even when bytes are unchanged.

Obsolete operation handling: generation-bound ACKs cannot certify stale intent. A
race can leave one cycle partial, then the next normal automatic/manual cycle fetches
latest desired state and converges. Tests cover re-add during the final removal ACK.

Cached content re-enable: fresh grant/catalogue restores profile visibility. Verified
existing bytes are reused and ACKed against the new revision, without redownload.

Qt refresh: existing SQLite revision polling observes grant changes and refreshes
Practice/Library without restart. Completed native and browser history are retained.

## FRONTEND

One device block: one recipient function keyed by device identity, no first-delivery
fallback and no separate legacy removal renderer. Backend chooses one current link
per physical device. Each block shows one current label.

Canonical device state: `getContentDeviceState` resolves desired Practice membership
before historical operation state. Selected + stale removal renders Preparing rather
than Removed. Terminal states have no active-operation timeline.

Copy changes: Practice uses Remove from Practice. My Library uses Add/Remove from
My Library. Active online removal says Removing from device; offline says Waiting
for device, based on the actual heartbeat timestamp. No unconditional reconnect claim.

Query invalidation: collection and membership mutations refetch exact page data;
mutation responses update selection state immediately. Active operation polling
merges revision/timestamp-ordered responses and cannot restore an older removal.
Timestamps are serialized as UTC in all selection/delivery responses.

Accessibility/responsiveness: existing tokens/layout retained. Native buttons,
disabled states, labelled progress and pressed state for collection tabs. Active tab
hover contrast fixed after an Edge/axe finding. Parent renders card-shaped loading
placeholders; empty saved collection links directly to all content.

## TESTS

| Requested check | Result |
|---|---|
| My Library remove / re-add | PASS: API/unit/Edge; Practice unaffected |
| Practice remove / re-add | PASS: same selection and device record, newer revision |
| Remove → re-add after completion | PASS: queued → installed, cached bytes reused |
| Immediate re-add | PASS: pending removal superseded |
| Late remove ACK | PASS: old revision rejected, latest present intent retained |
| Offline toggle | PASS: final present intent reconciled on reconnect |
| Online toggle | PASS: automatic scheduler and real HTTP/Edge flow |
| Repeated toggles | PASS: no duplicate jobs or stale current state |
| Profile isolation | PASS: another profile cannot see pack visibility/private collection |
| Frontend E2E | PASS: msedge, six clean axe audits, zero overflow/page errors |
| Pi regression | 380 passed; additional generation test and 14 profile-library tests passed |
| Device/cloud integration | 6 passed, including cache reuse and ACK race |
| Frontend tests | 42 passed |
| TypeScript / ESLint / production build | PASS |
| Ruff / diff whitespace checks | PASS |
| Cloud regression | 174 passing cases across broad run + corrected rerun; 19 skipped |

Cloud execution detail: the broad run had 168 passing cases and six failures from an
upload fixture missing Content-Type and assertions for the previous migration head.
After correction, all six failed cases passed on rerun. PostgreSQL migration schema
checks and the backup/restore matrix pass. The separate privileged restricted-role
test was skipped because its required environment was unavailable; production role
permissions are not claimed verified. No other failures remain in executed coverage.

New cloud coverage: saved/unsaved membership, double save/remove, official discovery,
private upload preservation/account isolation, immediate/completed re-add, late remove
ACK, stale install ACK, legacy ACK rejection after generation changes, unique delivery
identity, repeat-safe data repair and migration backfill.

Device/cloud coverage: repeated online/offline toggles, automatic reconciliation,
completed-removal re-enable from cache, no extra download, profile isolation, and
re-add racing the removal completion ACK.

Frontend coverage: canonical current state, recipient deduplication, old poll ordering,
saved collection independence, actual Edge browser using real Next/cloud HTTP routes
and the device sync service backed by SQLite. Desktop 1440, tablet 1024, mobile 390;
axe WCAG AA audits, no horizontal overflow and no unhandled page errors.

## DATABASE MIGRATION: YES

Migration: `backend/alembic/versions/20261031_01_collection_readd.py`
(`20261031_01`, after `94bde2efcab6`). Adds only account saved membership, backfills
the union of active old Practice selections to preserve prior My Library contents,
and repairs contradictory delivery intent. No new delivery schema is needed.

Security: saved membership table enables RLS; browser roles/PUBLIC have no access;
the existing restricted backend role gets SELECT/INSERT/UPDATE policies only.
API ownership predicates continue to enforce account/profile/device isolation.

Production applied: **NO**. No production migration, database reset or re-pairing.
Run through the existing release migration workflow only when explicitly authorized.
Coordinate cloud/device deployments: old device clients cannot ACK later install
generations. The updated Pi sends revision fields when provided by cloud catalogue
metadata and remains compatible with older catalogues that omit those fields.

## PHYSICAL PI VALIDATION: NOT YET VERIFIED

After authorized deployment/migration, use Cell Biology Basics (or another existing
installed pack): remove from Practice; re-add immediately and after removal completes;
confirm Preparing → Ready on Pi without restarting. Unsave/save an official pack;
confirm it leaves/returns to My Library and remains in All. Repeat offline then online.

```bash
cd ~/assasement
source .venv/bin/activate
export ASSESS_API_URL="https://startup-cloud.onrender.com"
python -m tools.diagnose --network
python -m tools.diagnose --json
tail -n 200 var/log/assessment-device.log
```

No physical device access was provided; local HTTP integration is not hardware acceptance.

## FILES CHANGED

startup-cloud:

- `backend/alembic/versions/20261031_01_collection_readd.py`
- `backend/app/api/routes/health.py`
- `backend/app/api/routes/library.py`
- `backend/app/api/routes/profile_links.py`
- `backend/app/db/models.py`
- `backend/app/services/device_operations.py`
- `backend/app/services/library.py`
- `backend/tests/test_collection_readd.py`
- `backend/tests/test_library.py`
- `backend/tests/test_migration_repair.py`
- `backend/tests/test_pilot_readiness.py`
- `backend/tests/test_unified_device_sync.py`
- `backend/tests/test_workflow_permissions.py`
- `web/app/globals.css`
- `web/components/assessment-device-status.tsx`
- `web/components/student-library.tsx`
- `web/components/student-uploads.tsx`
- `web/lib/student-api.ts`
- `web/tests/content-lifecycle.browser.mjs`
- `web/tests/device-status.test.mjs`
- `web/tests/library.test.mjs`
- `DESIGN.md`
- `docs/CONTENT_COLLECTION_READD_REPORT.md`
- `output/content-lifecycle/verification.json` and six responsive screenshots

startup:

- `app/content/catalog.py`
- `app/content/client.py`
- `app/content/profile_library.py`
- `tests/content/test_profile_library.py`

## Verification artifacts

`output/content-lifecycle/verification.json` records the msedge run with six clean
axe audits, zero page errors and PASS. Screenshots were visually inspected. The
successful browser run exercises the production-built Next application and cloud
HTTP server plus the actual device reconciliation service and local SQLite cache.
It does not substitute for physical Pi deployment testing.

## FINAL STATUS

Implementation repaired locally; production migration/deployment and physical-Pi
acceptance are outstanding. No physical end-to-end PASS is claimed.

CONTENT COLLECTION + RE-ADD RECONCILIATION: FAIL
