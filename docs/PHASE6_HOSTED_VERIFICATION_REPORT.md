# Phase 6.1 — hosted verification publication review

> **Current publication review: BLOCKED pending refreshed inventory and review.**
>
> Authentication repair follow-up: the previous file manifest/snapshot predates
> the additional recovery service, operator command, frontend and tests. Refresh
> and review that inventory before publishing; the earlier publication proposal
> does not approve these new changes. See
> [AUTHENTICATION_RECOVERY_REPAIR.md](AUTHENTICATION_RECOVERY_REPAIR.md). No commit,
> push, deployed source change or production migration was performed.

22 November 2026.

**HOSTED VERIFICATION — READY TO PUBLISH** means the reviewed source and verification
configuration can be published to an isolated verification branch. It does **not**
mean GitHub Actions has run or that the platform is accepted.
**PRODUCTION RELEASE — NOT READY.**

Nothing has been staged, committed, pushed, merged, deployed or migrated in
production. The proposed branch has not been created. This report and its reviewed
file manifest are the concrete publication proposal awaiting explicit authorization.

## 1. Exact source revisions and branch ancestry

| Source | Observed state |
| --- | --- |
| Cloud working branch | `phase1-db-verification` |
| Cloud HEAD | `6f68a0fba78cd43b1cf544b3762ae6f3995ce4d0` plus reviewed uncommitted Phase 2–6.1 files |
| Local cloud `master` | `508f68894250fdc8ac74df9cbdfa2bdc5f0fe6ed`; stale, not switched to or modified |
| Remote cloud `master` | `56f72e2a2f9a815715d09669863c409a67a61c68`, independently read through GitHub during this review |
| Cloud HEAD / remote master source tree | Identical: `daf4c44565830bd4fa548870ae30948f47c4afb5` |
| Ancestry | Remote master is the merge of Phase 1 PR #2 and contains current HEAD; no code reconciliation/rebase is needed to preserve this working tree |
| Device source | `main`, `f3459e75a7d55d4ab6b0f8016b119add44660de3`; clean and unchanged |
| Device remote availability | Public repository; exact pinned commit confirmed through GitHub read-only access |
| Proposed branch | `verification/phase6-platform-integration` |

Remote source observations:
[cloud master](https://github.com/Aksh-Agrawal/startup-cloud/commit/56f72e2a2f9a815715d09669863c409a67a61c68),
[pinned device](https://github.com/Aksh-Agrawal/assasement/commit/f3459e75a7d55d4ab6b0f8016b119add44660de3).
Recheck remote refs before authorized publication; do not overwrite an existing
unrelated verification branch or move `master`.

Phase 1 is already present in the four commits following local master: `d9177ad`,
`e1598df`, `e12ff30`, `6f68a0f`. It is already merged remotely. Its implementation
must not be reconstructed or duplicated. The new verification snapshot carries all
intentional Phase 2–6.1 source on top of that complete Phase 1 ancestry.

## 2. Review scope and source hygiene

Reviewed workspace/cloud/web AGENTS.md, the complete changed-file inventory,
combined tracked diff, new route/service/model/migration/test boundaries, all three
cloud workflows, device declarations and the Phase 1–6 reports/checklist. The five
prior phase reports have unchanged SHA-256 values relative to the Phase 6 review
snapshot; their historical results remain dated evidence, not new acceptance.

The exact proposed paths and per-file SHA-256 values are in
[PHASE6_HOSTED_VERIFICATION_FILES.json](PHASE6_HOSTED_VERIFICATION_FILES.json).
The complete human-readable path inventory is at the end of this report. Every
required untracked migration, service, component, schema and test is included.

Security and hygiene findings:

- No binary file, file larger than 500 KB, `.env`, credentials file, private key,
  database/WAL/SHM, virtual environment or generated build directory is in the
  proposed changed-source set. The scan covered every proposed text file; matches
  were recorded as path/line/category without printing secret values.
- No recognizable GitHub/OpenAI/AWS/Google token, long JWT or private-key header
  was found. Nine credential-URI candidates were reviewed: four isolated CI URLs,
  four explicit runner rejection/test URLs and one disposable operator example.
  They are synthetic test values, not working production credentials. This is a
  publication hygiene review, not a proof that the whole product has no security bugs.
- Fixed workspace paths are confined to operator instructions or negative test
  fixtures. CI uses `${{ github.workspace }}`, repository-relative paths and the
  configured Python executable. Browser fixture targets are loopback-only; the live
  journey constructs private temporary SQLite/storage paths and scrubs live settings.
- Original private uploads, question archives, screenshots/traces, backup files and
  PostgreSQL data directories are not proposed source. Prior local output is retained,
  not deleted. Narrow ignore rules cover `output/*-results.xml`, `output/*-pg-*/`
  and `output/*.phase*-before`; existing artifacts/build/runtime ignores remain.
- Removed only whitespace-only drift from `web/tsconfig.json`. The tracked generated
  `web/next-env.d.ts` intentionally uses the standard `.next/types` paths generated
  by `next typegen`; no temporary Phase 5/6 build path is committed.
- No unrelated product change was added in Phase 6.1. The earlier Library, imports,
  resources, assignments, knowledge and History work remains intact.

Local review evidence: `artifacts/phase61/source-hygiene.json`,
`combined-tracked.diff`, `migration-test-boundaries.json`, `workflow-review.json`.
These files are ignored and are not publication contents. The manifest excludes
its own hash to avoid a self-reference; all other proposed files are hashed.

## 3. Migration dependency result

The actual 24-revision Alembic graph has one head, **20261122_03**, matching `/ready`.
Revision IDs are unique and every declared parent resolves. The five pending
revisions from the last observed production starting point are linear:

| Revision | Parent | Responsibility | Publication state |
| --- | --- | --- | --- |
| `20261120_01` | `20261117_01` | Targeted database indexes | Already committed in Phase 1 ancestry |
| `20261120_02` | `20261120_01` | Assessment evidence constraints | Already committed in Phase 1 ancestry |
| `20261122_01` | `20261120_02` | Durable imports, sources and resources | Required new file in manifest |
| `20261122_02` | `20261122_01` | Typed assignments and retained submissions | Required new file in manifest |
| `20261122_03` | `20261122_02` | Canonical concepts and mapping history | Required new file in manifest |

Phase 2 adds no revision. Production's last recorded `20261117_01` was not queried
again and no production migration was run. A safe source forward path exists;
its PostgreSQL17 execution remains a required hosted gate. SQLite preservation and
offline SQL generation from Phase 6 are partial evidence only.

Both database jobs provision `postgres:17` and call the guarded runner. The guard
requires a loopback `questraa_phase1_test` target, explicit disposable marker,
matching test URLs, PostgreSQL17, appropriate disposable operator privileges,
an empty/marked database, and no Supabase server role. It rejects libpq routing
overrides, remote hosts and production URL fallbacks before destructive fixtures.
Child environments strip application/Supabase/device credentials and pytest
selection overrides. No GitHub production secret is referenced by these workflows.

## 4. CI readiness and verified preparation fixes

| Workflow/job | Required execution | Readiness |
| --- | --- | --- |
| `ci.yml` / backend | Python3.14, locked cloud runtime/tools, isolated PG17, full backend/HTTP/security/migrations/RLS/preservation and pinned device integration | Prepared; `--require-device` makes all discovered backend/contract files mandatory |
| `database-phase1.yml` / verify | Python3.13 and3.14, locked runtime/tools, PG17/client17, complete core runner | Prepared; dispatch or PR required; device-dependent suites are separately mandatory in platform job |
| `ci.yml` / web | Node22, committed npm lock, units, typecheck, lint, production build, Edge and five rendered suites | Prepared; units now generate JUnit and reject skipped/failed/error cases |
| `device-cloud-integration.yml` / device-cloud | Python3.13, exact device SHA, separate locked compatibility environment, entire independent device test tree | Prepared; full execution recorder rejects skipped/deselected/missing cases |

Actual Phase 6.1 fixes:

1. **Device cloud-dependent fault test could silently skip:** the independent
   runner did not set DEVICE_REPO_PATH. Its required fault test imports the cloud
   end-to-end helper, whose module explicitly skips without that setting. The runner
   now passes the validated device path while retaining offline data isolation and
   credential scrubbing. A regression checks the exact child environment.
2. **Floating verification dependencies:** added `requirements-ci-tools.lock` for
   pytest/Ruff/transitive tools, Segno and matching PySide6/Shiboken versions.
   Added `requirements-device-ci.lock` for the separate device environment. It
   matches the cloud runtime pins except cryptography46.0.7, admitted by both
   project ranges; the cloud job independently retains its runtime lock's48.0.1.
   Editable application installs use `--no-deps`, followed by `pip check`.
   No production application dependency range or runtime lock was changed here.
3. **Obsolete optional image test:** Pillow is already a locked mandatory runtime
   dependency. Image-preparation tests now belong to the mandatory core set.
4. **Frontend skip loophole:** the new `npm run test:ci` writes JUnit; CI requires
   nonzero case count and no skipped/failure/error records, in addition to Node's
   exit code. The JUnit artifact uploads even when the test step fails.
5. **Hygiene:** ignored specific retained local snapshots and removed only an
   incidental TypeScript configuration newline. No application feature changed.

All three workflow YAML documents parse; literal/substituted job test targets pass
the real target guard. Device checkout refs and expected revision variables agree
with the report's exact SHA. No continue-on-error/test-ignore/selection bypass is
present in mandatory workflow commands. `npm` dependency/engine metadata agrees
with the committed lockfile. Linux package download, system dependency installation,
and actual runner execution are still unproved until hosted CI runs. Actions base
images/build tooling are identified in hosted logs; exact source/dependency pins
do not imply a byte-identical OS image across future runs.

## 5. Required, optional and environment-dependent test matrix

| Group | Mandatory in hosted acceptance? | Environment / omission rule |
| --- | --- | --- |
| All `backend/tests/test_*.py` and `tests/test_*.py` | Yes in platform backend | 54 current files; phase-by-phase passed execution required. Core-only matrix requires44 files and permits the10 named device files separately |
| PG17 migration/preservation/readiness/role/RLS cases | Yes | Dedicated disposable database; missing connection or skip fails acceptance |
| FastAPI TestClient and real HTTP/security cases | Yes | Loopback/event loop must work; Windows prerequisite failures do not waive them |
| Image/pack preparation | Yes | Locked Pillow is provided; no longer optional in core runner |
| Device/cloud suites and schema copies | Yes in platform job | Exact device source checked out and DEVICE_REPO_PATH set |
| Full independent device suite | Yes | Includes cloud-dependent crash/offline/lost-ACK case; no `-m` exclusion |
| Frontend `tests/*.test.mjs` | Yes | Every current test file; fresh JUnit and zero skips |
| Five rendered suites | Yes | Production build + installed Microsoft Edge, three viewport widths |
| Core database matrix's device-dependent files | Optional only in that core-only job | Ten names below; all are mandatory in the separate platform job |
| Actual physical touchscreen/display/power/Wi-Fi | Separate pending gate | Cannot be proved by mocks or desktop Qt; no hardware acceptance claimed |
| Real OCR quality/private hosted object storage | Separate staging acceptance | Synthetic/adapted tests do not prove recognition quality or hosted storage behavior |

Ten files optional **only** in the core database job without a device checkout:

```text
backend/tests/test_auto_sync_e2e.py
backend/tests/test_content_end_to_end.py
backend/tests/test_end_to_end.py
backend/tests/test_institute_e2e.py
backend/tests/test_library_e2e.py
backend/tests/test_postgresql.py
backend/tests/test_profile_link_e2e.py
backend/tests/test_unified_device_sync.py
backend/tests/test_workflow_e2e.py
tests/test_contract_files.py
```

The single prior local offline deselection was
`tests/faults/test_reliability.py::test_full_crash_offline_lost_ack_recovery_has_one_server_attempt`.
It needs the cloud source, HTTP server and loopback. It was excluded only from the
82-test local offline selection and was never represented as passed. It is now
included without deselection in the hosted full device suite and remains a required
regression. **Intentionally deselected hosted mandatory tests: none.**

The required rendered dispatcher runs `library-phase2`, `universal-import`,
`assignment-resources`, `knowledge-phase5`, and `platform-live`. The older standalone
`student`, `practice`, `quick-add`, `institutes`, `dashboard`, and `content-lifecycle`
browser scripts, and `verify-production-ux.mjs`, remain optional manual diagnostics;
they are not counted as hosted passes. Their overlapping scenarios are covered by
the current phase fixtures, the live student journey and full backend/device suites;
hosted failure investigation must check gaps rather than silently claim every old
manual script was executed.

## 6. Actual results and evidence boundaries

**Current verification branch hosted CI: NOT RUN. No run URL or browser screenshot
from this branch exists.** No dispatch was performed on an older remote ref.

Current preparation checks:

- Runner safety, child-environment and CI configuration regressions: **36 passed**,
  zero skips (`artifacts/phase61/prepublication-tests.xml`). This is a different
  selection from the Phase 6 “36 passed +1 skip”; do not add their counts.
- Backend/contract collection with the device source: **460 collected**, zero
  collection errors (`backend-collection.log`). Collection is not execution.
- Frontend CI JUnit: **70 passed**, zero skipped/failure/error cases. Reporter
  output is `artifacts/phase6/web-unit.xml`; its verification/log is local only.
- Graph/readiness/SQLite preservation check: **2 passed, 1 PostgreSQL skip**
  (`artifacts/phase61/migration-source-check.xml`); not connected acceptance.
- Current TypeScript, ESLint, Ruff, pip consistency, workflow parsing/target checks,
  npm-lock consistency and diff checks passed. Evidence is in `artifacts/phase61/`;
  connected PostgreSQL remains unaccepted.

Earlier Phase 6 results remain separate: focused backend93 passed/1 HTTP-prerequisite
failure/3 PG skips; new regressions36 passed/1 PG skip; frontend70; selected device82
with1 explicit deselection. Full local build hit EPERM, PostgreSQL socket10013,
TestClient/Edge prerequisites were blocked, and one broad backend attempt timed out.
None is promoted to hosted success. Earlier Phase 1 hosted success validates only
its old exact tree and does not accept this combined six-phase candidate.

## 7. Security review and staging/release prerequisites

Publication is to a verification branch in the existing private cloud repository.
The device dependency is a read-only checkout of a public exact commit. Workflow
permissions are contents:read, checkout credentials are not persisted, and no
workflow step deploys, publishes an OTA tag, rotates secrets, or changes production.

The product's shared runtime-role isolation and broad legacy grants remain recorded
security debt. Full current restricted-role/RLS and cross-account/profile HTTP tests
must actually pass. Original uploads, source extraction, file previews, teacher
recipient scope, immutable submissions and curation require staging/private-storage
acceptance too. Malware scanning/real OCR quality and operational worker limits are
not certified by this publication hygiene review.

After CI succeeds, staging still needs the approved API/frontend artifacts, actual
private bucket and scoped downloads, durable import worker/OCR decisions, current
catalog/academic mapping review, protected SQL+object backup/restore rehearsal,
exact-readiness-compatible deployment/fallback plan and physical Pi observations.
These are not prerequisites to publishing a verification branch, but remain release
blockers. Refer to the integration report and production checklist for details.

## 8. Proposed commit contents

One coherent source snapshot commit is proposed because routes, models, migrations,
proxies, frontend components and acceptance tests depend on one another:

`Prepare Questraa phases 1-6 hosted platform verification`

It contains the complete reviewed changed-file manifest: Phase 2 Library/taxonomy,
Phase 3 imports/review/QR/private publication, Phase 4 resources/typed assignments/
submitted evidence, Phase 5 reviewed concepts/retention/strategy, Phase 6 History
batching/integration tests/release documentation, and the Phase 6.1 CI-only fixes.
Phase 1 code remains in ancestry. All three new migration files and new test fixtures
are explicitly included. No separate device commit or OTA tag is proposed.

No staged patch exists yet. The manifest records the reviewed working-file bytes;
if anything changes after approval, re-review the changed files and regenerate it.
Do not blindly stage a directory or add new files outside the approved list.

## 9. Exact publication commands — only after explicit approval

These commands are a proposal, not actions performed in this task. Use an operator
terminal with Git authentication. Keep the old branch and master untouched.

```powershell
Set-Location C:\folder\mainfolder\startup-cloud
if ((git rev-parse HEAD) -ne '6f68a0fba78cd43b1cf544b3762ae6f3995ce4d0') { throw 'Source base changed: review again' }
if (@(git diff --cached --name-only).Count) { throw 'Index is not empty: inspect existing staging first' }
$phase61Review = Get-Content -Raw docs/PHASE6_HOSTED_VERIFICATION_FILES.json | ConvertFrom-Json
foreach ($entry in $phase61Review.files) {
    if ($entry.sha256) {
        $actualHash = (Get-FileHash -LiteralPath $entry.path -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualHash -ne $entry.sha256) { throw "Reviewed file changed: $($entry.path)" }
    }
}
git status --short
git diff --check
$observedMaster = @(git ls-remote origin refs/heads/master)
if ($LASTEXITCODE -ne 0 -or $observedMaster.Count -ne 1 -or -not $observedMaster[0].StartsWith('56f72e2a2f9a815715d09669863c409a67a61c68')) { throw 'Remote master changed or could not be verified: review again' }
$existingVerificationBranch = @(git ls-remote origin refs/heads/verification/phase6-platform-integration)
if ($LASTEXITCODE -ne 0 -or $existingVerificationBranch.Count) { throw 'Remote verification branch exists or lookup failed: inspect before proceeding' }
git switch -c verification/phase6-platform-integration
if ($LASTEXITCODE -ne 0) { throw 'Branch creation failed' }
New-Item -ItemType Directory -Force artifacts/phase61 | Out-Null
$approvedPathspec = Join-Path (Get-Location) 'artifacts/phase61/approved-pathspec.nul'
[System.IO.File]::WriteAllBytes($approvedPathspec, [System.Text.Encoding]::UTF8.GetBytes(($phase61Review.files.path -join [char]0) + [char]0))
git --literal-pathspecs add --pathspec-from-file=$approvedPathspec --pathspec-file-nul
if ($LASTEXITCODE -ne 0) { throw 'Staging failed' }
$stagedPaths = @(git diff --cached --name-only)
if (Compare-Object ($phase61Review.files.path | Sort-Object) ($stagedPaths | Sort-Object)) { throw 'Staged paths differ from approved inventory' }
git diff --cached --stat
git diff --cached --check
if ($LASTEXITCODE -ne 0) { throw 'Staged whitespace check failed' }
# Inspect the staged patch and confirm it is exactly the approved snapshot.
git commit -m "Prepare Questraa phases 1-6 hosted platform verification"
if ($LASTEXITCODE -ne 0) { throw 'Commit failed' }
git push -u origin HEAD:refs/heads/verification/phase6-platform-integration
```

There is no `git add .`, `git add -A`, force push, master push, tag push or merge.
If Git refuses a step, preserve the working tree and investigate; do not reset it.
The file manifest's self-entry has no hash; approval includes review of the manifest
itself. A private local final snapshot also hashes the manifest for next-turn checks.

## 10. After authorized publication

The push starts cloud backend/web and device compatibility workflows. Run the
database matrix on the **same pushed branch**, not the previous default tree.
From an authenticated terminal with GitHub CLI:

```powershell
$phase61Commit = git rev-parse HEAD
gh workflow run database-phase1.yml --repo Aksh-Agrawal/startup-cloud --ref verification/phase6-platform-integration
gh run list --repo Aksh-Agrawal/startup-cloud --commit $phase61Commit --json databaseId,headSha,workflowName,status,conclusion,url
```

If dispatch is not available until the workflow definition is on the default
branch, use the already-existing database-phase1 workflow with this ref; it exists
on default today. Do not merge merely to make a check runnable. Any PR creation or
merge decision is separate; no automatic master merge is authorized.

Required artifact locations after actual execution:

| Artifact | Expected evidence |
| --- | --- |
| `cloud-backend-verification` | `artifacts/phase6/backend/summary.json`, JUnit/log and nonce-bound per-test execution phases; exact cloud/device SHAs |
| `phase1-python-3.13`, `phase1-python-3.14` | Core matrix summaries/JUnit/logs; all required cases passed, optional omissions explicitly named |
| `phase6-web-unit` | `artifacts/phase6/web-unit.xml`, complete zero-skip unit results |
| `phase6-edge` | Browser dispatcher logs/summary; Library/import/assignment/knowledge/live screenshot PNGs, trace ZIPs, console/network diagnostics and server logs |
| `phase6-device-software` | Full independent device summary/JUnit/log/execution phases, exact pinned device SHA; physical_hardware remains NOT RUN |

Download artifacts for each real run, inspect failed jobs and names of every skip,
verify backend required-not-passed/deselection/missing-file/collection/duplicate
arrays are empty, and inspect rendered screenshots/traces. Record actual URLs and
run attempts here. Fix only confirmed CI defects, rerun affected checks and retain
the failing evidence. Report every Phase 6 gate A–N independently. No present
browser evidence is implied by these expected artifact paths.

## 11. Stop point and remaining blockers

The current stop point is **explicit approval to create, stage, commit and push
only `verification/phase6-platform-integration` and execute its verification jobs**.
No publication approval has yet been received. The review is complete enough to
request that bounded action; actual hosted acceptance remains NOT RUN.

No production approval is requested or implied. Remaining release blockers are
successful current PG17/HTTP/RLS/preservation, complete frontend build/rendered
acceptance, full cloud/Pi execution, staging/private storage/worker acceptance,
backup/restore signoff, deployment/fallback review and recorded physical Pi results.

**HOSTED VERIFICATION — READY TO PUBLISH**

**PRODUCTION RELEASE — NOT READY**

## Follow-up — shared JSON build resolution

The reported `../../schemas/learning-content.json` import points to an existing
canonical file outside `web/`. Next's inferred Turbopack root excluded it. Updated
`web/next.config.ts` to resolve both Turbopack and output tracing from the repository
root, using a portable path derived from the config directory. The contract is not
copied or duplicated.

The new regression loads the actual production Next configuration and checks that
the JSON dependency is inside both roots. It failed before the fix and passes now.
The current frontend suite has **71 passing tests**, zero failures/skips; TypeScript
and ESLint pass. A Webpack production **compile-mode** run compiled all routes and
finished successfully; compile mode is not a complete production generation/build
gate. The local Turbopack compile attempt did not complete and was stopped. Edge
still fails at launch with Windows Elevator80070005/named-pipe errors, so no new
rendered browser acceptance or screenshots are claimed. Hosted CI is still NOT RUN.

The reviewed file inventory and hashes below have been refreshed for this build
fix. No staging, commit, push or publication approval has occurred.

## Final reviewed changed-file inventory

The following inventory is generated from the reviewed working tree; `M` means
modified tracked source and `A` means new source proposed for the commit. Ignored
verification outputs are not included. The accompanying JSON provides sizes/hashes.

<!-- BEGIN REVIEWED INVENTORY -->

**125 files: 63 modified, 62 added.**

```text
M .github/workflows/ci.yml
M .github/workflows/database-phase1.yml
M .github/workflows/device-cloud-integration.yml
M .gitignore
A backend/alembic/versions/20261122_01_universal_imports.py
A backend/alembic/versions/20261122_02_assignment_resources.py
A backend/alembic/versions/20261122_03_knowledge_concepts.py
A backend/app/api/routes/concepts.py
M backend/app/api/routes/health.py
A backend/app/api/routes/imports.py
M backend/app/api/routes/institutes.py
A backend/app/api/routes/learning.py
M backend/app/api/routes/library.py
M backend/app/api/routes/mobile_upload.py
M backend/app/api/routes/practice.py
M backend/app/db/models.py
M backend/app/main.py
A backend/app/services/assignment_work.py
A backend/app/services/concept_analytics.py
A backend/app/services/concepts.py
A backend/app/services/document_import.py
M backend/app/services/exam_strategy.py
A backend/app/services/import_jobs.py
M backend/app/services/institute_analytics.py
M backend/app/services/institutes.py
M backend/app/services/knowledge.py
A backend/app/services/learning_resources.py
M backend/app/services/library.py
A backend/app/services/library_catalog.py
M backend/app/services/pdf_parser.py
M backend/app/services/practice.py
M backend/app/services/recovery.py
M backend/app/services/retention.py
A backend/requirements-ci-tools.lock
A backend/requirements-device-ci.lock
M backend/requirements.lock
M backend/requirements.txt
A backend/tests/test_assignment_resource_migration.py
A backend/tests/test_assignment_resources.py
A backend/tests/test_hosted_verification_config.py
A backend/tests/test_library_catalog.py
M backend/tests/test_phase1_verification.py
M backend/tests/test_phase1_verification_runner.py
A backend/tests/test_phase5_intelligence.py
A backend/tests/test_phase5_migration.py
A backend/tests/test_phase6_journeys.py
A backend/tests/test_phase6_migrations.py
M backend/tests/test_unified_device_sync.py
A backend/tests/test_universal_imports.py
M backend/tests/test_workflow_permissions.py
A backend/tools/audit_library_catalog.py
A backend/tools/import_extract.py
A backend/tools/import_worker.py
M backend/tools/verify_database_phase1.py
A backend/tools/verify_device_phase6.py
M docs/ANALYTICS_CONTRACT.md
A docs/ASSIGNMENT_RESOURCE_API.md
A docs/ASSIGNMENT_RESOURCE_MANAGEMENT_REPORT.md
M docs/DEVICE_CLOUD_CONTRACT.md
M docs/INSTITUTE_ASSIGNMENT_CONTRACT.md
A docs/KNOWLEDGE_INTELLIGENCE_PHASE5_REPORT.md
A docs/LIBRARY_RESTRUCTURING_REPORT.md
M docs/PACK_FORMAT.md
A docs/PHASE6_HOSTED_VERIFICATION_FILES.json
A docs/PHASE6_HOSTED_VERIFICATION_REPORT.md
A docs/PHASE6_PLATFORM_INTEGRATION_REPORT.md
A docs/PRODUCTION_RELEASE_CHECKLIST.md
M docs/PRODUCT_STATE_CONTRACT.md
M docs/QR_MOBILE_UPLOAD_ARCHITECTURE.md
M docs/STUDENT_LIBRARY_CONTRACT.md
M docs/STUDENT_USER_JOURNEYS.md
A docs/UNIVERSAL_IMPORT_API.md
A docs/UNIVERSAL_UPLOAD_IMPLEMENTATION_REPORT.md
A schemas/learning-content.json
M shared/reliability.py
M web/app/api/admin/[...path]/route.ts
M web/app/api/mobile-upload/[...path]/route.ts
M web/app/api/student/[...path]/route.ts
M web/app/quick-add/[token]/page.tsx
A web/components/content-importer.module.css
A web/components/content-importer.tsx
M web/components/institute-portal.tsx
A web/components/learning-workspace.module.css
A web/components/library-resources.tsx
A web/components/personal-study-tasks.tsx
M web/components/student-analytics.tsx
A web/components/student-assignments.tsx
A web/components/student-concepts.tsx
M web/components/student-exam-strategy.tsx
M web/components/student-institutes.tsx
M web/components/student-knowledge.tsx
M web/components/student-library.tsx
M web/components/student-recovery.tsx
M web/components/student-retention.tsx
M web/components/student-shell.module.css
M web/components/student-uploads.tsx
A web/components/submission-evidence.tsx
A web/components/teacher-assignment-manager.tsx
M web/eslint.config.mjs
A web/lib/learning.ts
M web/lib/student-api.ts
M web/next-env.d.ts
M web/next.config.ts
M web/package.json
A web/tests/assignment-resources.browser.mjs
A web/tests/assignment-resources.test.mjs
A web/tests/browser-evidence.mjs
A web/tests/concepts.test.mjs
M web/tests/content-lifecycle.browser.mjs
M web/tests/dashboard.browser.mjs
A web/tests/import-proxy.test.mjs
M web/tests/institutes.test.mjs
A web/tests/knowledge-phase5.browser.mjs
A web/tests/learning-contract.test.mjs
A web/tests/library-browser-actions.mjs
A web/tests/library-phase2.browser.mjs
M web/tests/library.test.mjs
A web/tests/platform-live.browser.mjs
A web/tests/platform.browser.mjs
M web/tests/practice.browser.mjs
M web/tests/proxy.test.mjs
M web/tests/student.browser.mjs
A web/tests/universal-import.browser.mjs
A web/tests/universal-import.test.mjs
M web/tests/verify-production-ux.mjs
```
<!-- END REVIEWED INVENTORY -->
