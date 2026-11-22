# Questraa production release checklist

22 November 2026. **Decision: NOT READY. Production release is not approved.**

This checklist belongs to the complete Phase 2–6 working tree, based on cloud
`6f68a0fba78cd43b1cf544b3762ae6f3995ce4d0` and unchanged device
`f3459e75a7d55d4ab6b0f8016b119add44660de3`. Expected migration head:
**20261122_03**. A future source change requires a fresh evidence review.
See [the integration report](PHASE6_PLATFORM_INTEGRATION_REPORT.md) for feature
dependencies, local results and residual security/performance limitations.

Do not execute production steps until all prerequisite gates pass and the named
operator explicitly authorizes that action. Never run pytest, the disposable
database runner, a schema reset/stamp or fixtures against production Supabase.

## 1. Decision record

| Required gate | Current state | Owner / required evidence |
| --- | --- | --- |
| A PG17 migration chain | BLOCKED | DBA + QA: fresh/deployed-start/repeat/supported rollback/re-upgrade and schema parity |
| B Exact data/object preservation | BLOCKED | DBA/storage owner: synthetic exact 21-table + private-reference assertions; current protected restore reconciliation |
| C Restricted runtime role | BLOCKED | Security/DBA: current actual service operations, RLS/grants, append-only denials and browser-role denials |
| D Full HTTP/security suite | BLOCKED | QA: fresh backend summary PASSED; zero required skips/deselections/collection skips |
| E Frontend tests + production build | BLOCKED | Web owner: lockfile install, 70+ units, typecheck, lint and complete current build |
| F Rendered E2E | BLOCKED | QA/web: all five Edge suites, 1440/1024/390px, screenshots reviewed, traces, axe, console/network and overflow |
| G Library/import integration | BLOCKED | QA: real HTTP/private publication/Practice/scoring/QR and browser flows |
| H Assignments/resources | BLOCKED | QA/security: file/text/MCQ, draft privacy, immutable submit/review/resubmit and scoped downloads |
| I Knowledge Intelligence | BLOCKED | Learning/QA: evidence/mapping/recovery/retention/strategy suites + role and rendered checks |
| J Cloud/Pi sync | BLOCKED | QA/device: pinned full cross-repo suites, lost ACK/retry, one History/Analytics result, revoke denial |
| K Device compatibility | BLOCKED | Device owner: complete source/contract/offline/Qt checks on pinned commit; ARM64 requirements reviewed |
| L SQL/object backup restore | NOT RUN | DBA/storage owner signs a current isolated restore rehearsal with protected manifests |
| M Migration/deployment/rollback review | NOT RUN | Release operator approves exact builds, maintenance, credentials/origins, fallback and stop conditions |
| N Physical Pi acceptance | NOT RUN | Hardware operator records actual observations independently; PENDING |
| Explicit production approval | NOT RUN | Product/release operator, after all above evidence and risk decisions |

Record each approval with person, time, exact source SHA, device SHA, schema
revision, artifact IDs and evidence location. An old CI run or a local skip is
not a pass. This file does not grant approval by itself.

## 2. Freeze and publish source for CI — approval boundary

These inspection commands are safe now, from the cloud checkout:

```powershell
Set-Location C:\folder\mainfolder\startup-cloud
git branch --show-current
git rev-parse HEAD
git status --short
git diff --check
git diff --stat
git ls-files --others --exclude-standard -- .github backend shared schemas tests web docs
git -C ..\startup rev-parse HEAD
git -C ..\startup status --short
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini heads
```

- [ ] Review both tracked and new source for all five earlier phases and this
  integration. Exclude `.env`, tokens, private keys, credentials, database/WAL files,
  generated outputs, synthetic PostgreSQL data directories and test artifacts.
- [ ] Verify device remains clean at the pinned SHA. Changing the pin requires
  renewed device/cross-repository verification.
- [ ] Approve **commit and push only**, separately from production deployment.

Only after that approval, use the exact reviewed-file allowlist and commands in
[PHASE6_HOSTED_VERIFICATION_REPORT.md](PHASE6_HOSTED_VERIFICATION_REPORT.md),
section 9. The current proposed branch is
`verification/phase6-platform-integration`; no branch has been published yet.

Do not use `git add -A`: old untracked `output/` work is intentionally outside
the explicit staging scope. This task did not create a commit or push anything.
The ordinary push starts prepared CI; do not dispatch an older remote workflow
and present it as validation of the local tree.

On a terminal with authenticated GitHub CLI, find runs for the exact commit:

```powershell
$phase6Commit = git rev-parse HEAD
gh run list --repo Aksh-Agrawal/startup-cloud --commit $phase6Commit --json databaseId,headSha,workflowName,status,conclusion,url
```

- [ ] Record actual run URLs and head SHA; download `cloud-backend-verification`,
  `phase6-edge`, `phase6-device-software` and database Python3.13/3.14 artifacts.
- [ ] Backend summary `status=PASSED`; `required_not_passed`,
  `required_collection_skips`, `deselected_required`, `missing_mandatory_files`,
  `duplicate_nodes`, `unexpected_reports`, `collection_errors` all empty.
- [ ] Review **counts and names** in `skipped`/`optional_collection_skips`.
  Image-preparation tests are now mandatory because Pillow is locked; all device
  suites become mandatory with `--require-device`. The dedicated device runner
  requires every discovered device test, including its cloud-dependent fault test.
- [ ] Browser `summary.json` has every suite PASSED, not just a successful server
  startup. Inspect screenshots and failure traces; do not approve from file existence.
- [ ] Verify required checks/branch protection with the repository administrator.
- [ ] Obtain separate PR/merge approval. Merging is not deployment approval.

## 3. Isolated verification commands

On an environment supporting loopback sockets, Python event loops and Edge, provision
a **fresh disposable PostgreSQL17 server** with CREATEDB/CREATEROLE test operator,
database `questraa_phase1_test`, no Supabase roles/credentials and no existing user
tables. Set both URLs through a test-only shell. Example for a disposable local
service on port5432 (never substitute a hosted endpoint):

```powershell
$env:PHASE1_DISPOSABLE_SERVER = 'questraa-phase1-disposable-v1'
$env:WORKFLOW_TEST_ADMIN_URL = 'postgresql+psycopg://assessment:assessment@127.0.0.1:5432/questraa_phase1_test'
$env:TEST_DATABASE_URL = $env:WORKFLOW_TEST_ADMIN_URL
$env:DEVICE_REPO_PATH = 'C:\folder\mainfolder\startup'
$env:PHASE6_DEVICE_REVISION = 'f3459e75a7d55d4ab6b0f8016b119add44660de3'
$env:PG_BIN = 'C:\Program Files\PostgreSQL\17\bin'
.\.venv\Scripts\python.exe -m backend.tools.verify_database_phase1 --require-device --output artifacts/phase6/backend
```

Use a clean shell without inherited PG routing/auth overrides. The guard checks
database identity, server version, absence of Supabase roles and an empty/disposable
marker before destructive fixtures. Do not “fix” an unsafe-target rejection by
weakening the guard. Current Windows environment is blocked; do not retry endlessly
or exclude HTTP cases to get a green result.

For the independent device environment (with its dependencies installed and the
cloud package importable from the current cloud directory):

```powershell
..\startup\.venv\Scripts\python.exe -m backend.tools.verify_device_phase6 --device ..\startup --output artifacts/phase6/device
```

For current frontend checks:

```powershell
Set-Location C:\folder\mainfolder\startup-cloud\web
npm ci
npm test
npm run lint
npx next typegen
npm run typecheck
npm run build
npx playwright install msedge
```

The CI script installs Edge system dependencies, starts the production server on
127.0.0.1:3105, sets all four fixture URLs/outputs and runs
`node tests/platform.browser.mjs`. Its real journey additionally starts private
local API/web servers on8116/3116 and uses the configured Python executable.
For manual reproduction, set `LIBRARY_TEST_URL`, `IMPORT_TEST_URL`,
`LEARNING_TEST_URL`, `KNOWLEDGE_TEST_URL` to `http://127.0.0.1:3105`; start
`npm start -- --hostname 127.0.0.1 --port 3105` in another terminal, then run
`node tests/platform.browser.mjs`. Set `PLATFORM_TEST_PYTHON` if the cloud `.venv`
is elsewhere. These fixture URLs must remain loopback-only.

## 4. Environment and dependency review

- [ ] Record current Render API artifact/service and Vercel frontend deployment IDs;
  confirm actual domains rather than inferring active deployment from source config.
- [ ] Check runtime DATABASE_URL uses the restricted role; migration and backup
  roles stay separate. Do not broaden runtime permissions to obtain a backup.
- [ ] Stable ADMIN_AUTH_SECRET, exact WEB_ORIGIN/CORS/PUBLIC_FRONTEND_URL and server
  API_URL verified; production cookies/HTTPS/origin rejections tested.
- [ ] Private Supabase bucket `assessment-packs` verified; no public source/submission
  URLs or service credentials in browser responses/build artifacts.
- [ ] Durable extraction worker provisioned separately; same schema/bucket and
  reviewed runtime role. `render.yaml` currently declares only the API service.
- [ ] Worker subprocess/lease/retry limits, storage capacity/retention, outbound
  network/filesystem isolation and resource limits reviewed. Real OCR installed and
  quality checked, or scan/photo extraction remains explicitly unavailable.
- [ ] Content provenance, curriculum identities and canonical mappings academically
  reviewed. Unknown topics and sparse results remain honestly labelled.
- [ ] Shared-role tenant isolation and broad legacy grants reviewed as documented
  debt; no production privilege revocation is authorized by this checklist.

## 5. Current protected backup and restore — DBA/storage approval

Use an approved operator terminal. Load migration/backup secrets from approved
secret storage; do not put credentials into argv, this document or CI artifacts.
Choose a new protected backup destination, for example `C:\secure\phase6-backup`.
Pause writers and stop/drain the worker before the consistent inventory/backup.

```powershell
Set-Location C:\folder\mainfolder\startup-cloud
# DATABASE_URL is now the approved production BACKUP-role URL, loaded privately.
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.\.venv\Scripts\python.exe -m backend.tools.backup_database C:/secure/phase6-backup --pg-bin 'C:/Program Files/PostgreSQL/17/bin'
& 'C:\Program Files\PostgreSQL\17\bin\pg_restore.exe' --list C:/secure/phase6-backup/database.dump
```

- [ ] Capture protected record counts/fingerprints and revision; confirm backup
  command succeeded and manifest checksum matches. Partial failed dumps are not backups.
- [ ] Back up **object bytes separately**: source originals, resource/submission
  attachments, immutable packs and figures. Record storage key, size/hash and all
  database references in a protected manifest. SQL backup does not contain them.
- [ ] Restore the dump into an **empty isolated PG17 destination** using the backup
  runbook. Provision required test roles/extensions without granting new production
  rights. Restore bytes into a separate private destination.
- [ ] Reconcile old IDs, ownership, source/version, timing/confidence/results, all
  submitted revisions/feedback/file references and exact bytes. Test authorized and
  unauthorized download paths on the restored copy.
- [ ] Rehearse the exact upgrade to20261122_03, restricted role, readiness and a
  compatible fallback build on that restored copy.
- [ ] DBA/storage owner signs restore outcome and retention/recovery destination.

Protected restored inventory can be generated with `python -m backend.tools.inventory`
after DATABASE_URL is deliberately switched to that isolated destination. Verify
destination identity before restore; `pg_restore --list` alone is insufficient.
Do not export private backup content into the public repository or CI artifacts.

## 6. Production migration — explicit operator approval

Preconditions: A–M accepted, physical acceptance plan agreed, current production
revision actually rechecked, backup/restore signed, writes paused, workers stopped,
compatible API/fallback staged. If production is not at the rehearsed starting
revision `20261117_01`, stop and review its actual chain; never stamp it.

With the approved **migration-role** DATABASE_URL loaded privately:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade 20261122_03
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade 20261122_03
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
.\.venv\Scripts\python.exe -m backend.tools.inventory > C:/secure/phase6-inventory-after.json
$env:DATABASE_AUDIT_URL = $env:DATABASE_URL
.\.venv\Scripts\python.exe -m backend.tools.database_audit > C:/secure/phase6-database-audit.json
Remove-Item Env:DATABASE_AUDIT_URL
```

- [ ] One revision20261122_03; no schema drift, invalid indexes/unvalidated
  constraints, ownership violation or unexpected old-row/object fingerprint change.
- [ ] Actual restricted runtime-role reads/writes/immutability and browser-role
  denials verified after migration. Do not serve with the privileged migration role.
- [ ] Any failure: keep maintenance, preserve diagnostics/backups/current revision;
  stop traffic cutover. Do not reset/stamp/drop tables or auto-correct old scores.

## 7. API, worker, frontend and device-compatible rollout

- [ ] Old API is drained/maintenance active. Old exact-readiness code will reject
  the new revision; new code will reject the old revision. No unsupported mixed
  application/schema state receives traffic.
- [ ] Deploy the approved API artifact using the actual provider process; record
  artifact ID/SHA and environment bindings. Docker startup does not run migrations.
- [ ] Check the actual API with the approved origin already in the operator shell:

```powershell
$phase6Health = Invoke-RestMethod "$env:APPROVED_API_ORIGIN/health"
$phase6Ready = Invoke-RestMethod "$env:APPROVED_API_ORIGIN/ready"
if ($phase6Health.status -ne 'ok' -or $phase6Ready.status -ne 'ready' -or $phase6Ready.migration -ne 'current') { throw 'Stop rollout: API not ready' }
```

- [ ] Deploy/start compatible worker: `python -m backend.tools.import_worker`.
  Do not use `--cleanup` as an indiscriminate recovery command.
- [ ] Deploy the matching Next build with reviewed runtime API_URL and web origins.
  Confirm actual proxy target, secure cookies and new/old endpoint compatibility.
- [ ] Smoke separate synthetic student/teacher/accounts on staging first, then
  approved small production pilot: import/review/private publish/practice/history/
  analytics, resource archive/restore, file/text submit/review/resubmit, denied
  cross-account/profile access, exact Pi download and duplicate replay.
- [ ] Confirm all old v1 device routes, schema1/schema2 packs and v1/v2 payloads
  remain available. Pending offline attempts retain UUIDs and profile ownership.
- [ ] No device OTA/tag/signing/configuration change in this release procedure.
- [ ] Observe readiness/errors, queue leases/age/retry, source/file failures,
  download/install states, sync ACK latency/duplicates and submission references;
  compare protected pre/post inventory before widening traffic.

## 8. Rollback decision

Stop/cut back the rollout on readiness failure, new authorization leak, corrupted
bytes, lost evidence, duplicate accepted UUID, unacknowledged pending sync growth,
failed extraction recovery or broken submission download/review.

- [ ] Pause new work and workers; preserve failing artifact, revision and logs.
- [ ] Select the **already tested** fallback artifact compatible with retained
  schema20261122_03 and v1 device APIs. If none exists, remain in maintenance and
  fix forward. Do not blindly roll back to an old `/ready` constant.
- [ ] Keep additive schema and private objects. Do not downgrade populated imports,
  submission journals or concept mapping history; do not remove rows to defeat guards.
- [ ] Preserve pending Pi payloads and exact UUIDs. Authorization requeue is an
  explicit operator action after scope is restored, never reassignment to another profile.
- [ ] Recover failed imports through compatible worker lease/retry rules, retaining
  original sources/corrections/publication identity.
- [ ] If restore is essential, restore SQL and bytes into new destinations, reconcile
  every post-backup accepted write and pending upload, then obtain cutover approval.
  Never overwrite newer evidence with an old snapshot or reset production.

## 9. Physical acceptance and final approval

Use the separate hardware checklist in the integration report. Record actual
boot/touch/navigation/database integrity/offline completion/restart/pending survival/
reconnection/ACK/one History/one Analytics count/download progress/content update/
revoked-link observations on a real Pi Zero2W. Current result: **PENDING / NOT RUN**.

- [ ] All required gates have actual evidence and named review; no required skip.
- [ ] Current staging, restore and physical results recorded separately from CI.
- [ ] Release operator explicitly approves production migration/deployment and risk
  decisions for the exact artifacts. Record approval here before execution.

**Current final decision: PRODUCTION RELEASE — NOT READY.**
