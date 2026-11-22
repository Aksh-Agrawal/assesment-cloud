# Phase 6 — platform integration and coordinated release

22 November 2026. **PHASE 6 — PLATFORM INTEGRATION: PARTIALLY READY.**
**PRODUCTION RELEASE: NOT READY. No production approval has been given.**

Implementation and locally executable checks are present. Connected PostgreSQL,
full HTTP/security, rendered Edge, staging, restore and physical-device acceptance
remain mandatory. Source inspection, fixture interception, test collection and old
CI success are not substitutes for those gates. No production query/migration,
deployment, Git commit/push, grant/RLS change, credential rotation, hardware change
or OTA publication was performed. Both existing working trees were preserved.

## 1. Source and Phase 1–5 acceptance

| Item | Observed source state |
| --- | --- |
| Cloud checkout | `C:\folder\mainfolder\startup-cloud`, branch `phase1-db-verification`, HEAD `6f68a0fba78cd43b1cf544b3762ae6f3995ce4d0` plus substantial uncommitted Phase 2–6 work |
| Device checkout | `C:\folder\mainfolder\startup`, branch `main`, HEAD `f3459e75a7d55d4ab6b0f8016b119add44660de3`; clean and unchanged |
| Intended release branches | Cloud `master`, device `main`; no branch switch, merge or push performed |
| Expected database head | `20261122_03`, one linear Alembic head; readiness requires exactly this revision |
| Current ORM inventory | 54 tables in source metadata; this is not a live production table count |
| Production starting revision | Previously observed `20261117_01` in the Phase 1 audit; not queried again here. Operator must recheck before rollout |
| Source identity | HEAD alone does not identify this work. Review all tracked and untracked source, then freeze a reviewed commit before hosted acceptance |
| Deployment declarations | `render.yaml`: Docker API, `/ready`, Supabase storage. `web/vercel.json`: Next.js on Vercel. Actual deployed artifact IDs/origins require operator confirmation |

Read all five phase reports, the Analytics/Library/product/device/institute contracts,
migration/rollback runbooks, CI and device release/sync documentation. Applicable
workspace, cloud and web AGENTS.md instructions were read. No device-specific
AGENTS.md was found in the inspected device tree.

| Phase | Earlier evidence retained | Acceptance of this combined release |
| --- | --- | --- |
| 1 Database | Audit records executed PostgreSQL 17/HTTP CI on the earlier Phase 1 revision, run `44744946235` | BLOCKED: current Phase 2–6 tree has no hosted run |
| 2 Library | Catalog/query-shape, frontend and device tests exist | BLOCKED: current HTTP/PG and rendered acceptance incomplete; current catalog review pending |
| 3 Universal upload | Parser, durable job, review, publication, QR and private-object tests exist | BLOCKED: HTTP/PG/Edge; real OCR quality and worker operations pending |
| 4 Resources/assignments | Typed work, private resources, immutable submissions and feedback tests exist | BLOCKED: HTTP/PG/Edge and hosted private-storage acceptance |
| 5 Knowledge | Canonical concepts, reviewed mappings, retained evidence and sparse-data tests exist | BLOCKED: connected curation/runtime-role and rendered acceptance |

Earlier counts belong to separate runs and are not summed. The earlier CI URL is
historical evidence only: https://github.com/Aksh-Agrawal/startup-cloud/actions/runs/44744946235.
**No Phase 6 hosted CI run exists for the uncommitted tree.**

## 2. Integration and dependency matrix

Paths below are repository-relative. `S` = `backend/app/services/`, `R` =
`backend/app/api/routes/`, `T` = `backend/tests/`, `W` = `web/components/`.
`cloud` CI runs the guarded complete backend suite; `web` CI runs units/build and
five mandatory browser suites; `device` CI runs the pinned device software suite.
All changed workflows are prepared locally, **NOT RUN** on GitHub for this tree.
“Local” below identifies limited evidence, not complete feature acceptance.

| Feature | Backend | Frontend | Database/storage dependencies | Related tests | Cloud/Pi compatibility | Required CI | Status / remaining blocker |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 Authentication | `R/student.py`, `S/student_auth.py` | Student login/register, account | accounts, password credentials, hashed sessions | `T/test_student_identity.py`, live browser | Device bearer trust is separate | cloud/web | BLOCKED: full HTTP + real rendered login |
| 2 StudyProfiles | `R/student.py` ownership | Profiles, shared profile selector | profile/account composite ownership | identity/profile-link suites | Explicit cloud/local link; no legacy claiming | cloud/web/device | BLOCKED: HTTP/profile switching + physical shared device |
| 3 Library discovery | `R/library.py`, `S/library_catalog.py` | `W/student-library.tsx` Explore | published versions, packs, publications | catalog + `library-phase2.browser.mjs` | Existing v1 catalog and schemas 1/2 retained | cloud/web | Local query fixtures; BLOCKED rendered/current catalog review |
| 4 Private resources | `R/learning.py`, `S/learning_resources.py` | `W/library-resources.tsx` | resources, assets, profile/collection links, private bytes | assignment/resources suites | Ungraded documents excluded from Pi assessments | cloud/web | Local services; BLOCKED HTTP/storage/rendering |
| 5 Saved content | `R/library.py` collection | My Library / Save options | account/set saved membership | catalog + combined journey | Saves do not authorize Pi | cloud/web | Local independence passed; BLOCKED connected UI |
| 6 Practice selection | `R/library.py` selection | Existing Practice cards | profile/set selection, delivery intent | catalog/library/re-add suites | Explicit active profile link per delivery | cloud/web/device | Local services; BLOCKED full wire/Edge |
| 7 Browser Practice | `R/practice.py`, `S/practice.py` | setup/runner | pinned PracticeSession + revision CAS | practice + combined journey/live browser | Completed records share Attempt domain with Pi | cloud/web | Local scoring/replay passed; BLOCKED HTTP/rendered |
| 8 Question import | `R/imports.py`, durable worker | ContentImporter / shared editor | jobs, source assets, private objects, immutable publication | universal imports + combined journey | Only validated graded packs reach Pi | cloud/web | Local parser/services; BLOCKED HTTP/worker/staging |
| 9 QR mobile import | imports/mobile capability routes | quick-add page/shared editor | hashed capabilities, exact live account/device/profile link | mobile/universal-import suites | Device polls durable job; installation requires ACK | cloud/web/device | Local service cases; BLOCKED real mobile QR/rendering |
| 10 Scoring | shared scoring, practice/attempt services | result/review | canonical stored responses + pinned marking | practice/idempotency/scoring/device suites | Numerical v2 checked against exact pack; legacy trust retained | cloud/web/device | Local graded path passed; BLOCKED full HTTP/PG |
| 11 History | `S/practice.history_views`, web/device routes | history/results | owned attempts/responses, exact snapshots | combined journey + 40-attempt batch parity | Same UUID reconciles native and cached History | cloud/web/device | Local batching/preservation; BLOCKED live sync/Edge |
| 12 Knowledge Reliability Map | knowledge/concept analytics | Knowledge Map / concepts | owned observations, rebuildable metadata, reviewed mappings | knowledge + Phase 5 suites | Existing Pi topic contract retained | cloud/web/device | Local evidence projection; BLOCKED connected role/Edge |
| 13 Recovery | recovery service/routes | recovery/Home | actual wrong answers + selected fresh questions | knowledge/Phase 5/unified sync | Explicit selection eligibility applies to Pi too | cloud/web/device | Corrected stale fresh-pack test fixtures; BLOCKED connected sync |
| 14 Retention | retention replay | retention review/history | verified anchors, deterministic elapsed time | knowledge + Phase 5 + unified sync | Day 3/7/21 replay, no fabricated recall | cloud/web/device | Local deterministic services; BLOCKED live replay/Edge |
| 15 Exam Strategy | exam_strategy service | simulator | held-out prior graded/timed evidence | knowledge/Phase 5 suites | Same observations; no new device payload | cloud/web | Local calibration cases; BLOCKED rendered scenarios |
| 16 Institute assignments | institutes/assignment_work | student/teacher assignment workspaces | institute/staff/consenting recipient snapshot; typed assignment | institutes/assignment suites | Only online assessments in Pi catalog | cloud/web/device | Local typed/pinned cases; BLOCKED HTTP/PG/rendered |
| 17 File submissions | assignment_work + scoped downloads | submission editor/evidence | private assets, immutable revision/asset rows | assignment resources + migration | Online submission; no new offline file format | cloud/web | Local revision tests; BLOCKED HTTP/private storage |
| 18 Teacher feedback | assignment_work review | teacher review + student evidence | append-only feedback, active staff/enrollment | assignment resource/permissions suites | Teacher scores never enter MCQ scoring | cloud/web | Local return/resubmit/privacy; BLOCKED restricted role/Edge |
| 19 Pi downloads | profile/institute content routes | canonical delivery UI; device library | exact pack/hash/version, current links, private objects | catalog/unified/device content suites | Installed ACK differs from received/downloaded | cloud/web/device | Local device content tests; BLOCKED cross-repo HTTP/hardware |
| 20 Pi attempt sync | attempts + device SyncWorker | local History/Sync attention | stable UUID, SQLite pending queue, cloud unique response identity | idempotency + new lost-ACK scenario + device sync | Retries preserve evidence; no double counting | cloud/device | Offline subset passed; BLOCKED cross-repo scenario execution |
| 21 Authorization/revocation | device_link/account/link services | Account & Devices | active account/device/profile link, retained revocation | permissions/profile/unified suites | New unauthorized downloads rejected; local pending work retained | cloud/web/device | BLOCKED full HTTP/revocation execution |
| 22 Schema/storage | Alembic + local/Supabase storage | authorized download/preview proxies | 5 pending revisions, private object keys/hashes | migration/preservation/permissions/storage tests | Device SQLite is independently forward-migrated | cloud/device | SQLite rehearsal passed; BLOCKED PG17/real private storage/restore |
| 23 API readiness/deployment | `R/health.py`, Docker/Render declaration | same-origin Next proxies | PostgreSQL connection + exact Alembic revision | readiness/production_config + guarded CI | Preserve all v1 routes during cloud-first rollout | cloud/web | BLOCKED connected readiness, compatibility build and operator approval |

Architecture stays account → StudyProfile → authorized selection/assignment →
immutable content version → web or Pi attempt → common History → evidence-derived
analytics. Files use private SourceAsset references and a separate submission
domain; teacher feedback is never converted into automatically scored attempts.

## 3. Implemented corrections and regression additions

1. **History query amplification:** web and device History summaries previously
   queried retained practice/content snapshots per attempt. `history_views` batches
   owned profile metadata, exact versions, content ownership and institute labels
   for one bounded page. Existing single-detail serialization remains in use.
   New 40-attempt test compares every summary with the previous serializer,
   checks pinned version/title after a new publication, one content-blob query,
   a bounded total query count, and foreign-account denial.
2. **Missing combined workflow regression:** new private-import journey verifies
   explicit answer review, idempotent publication, save/Practice independence,
   actual server scoring/confidence/timing, immediate History, actual Analytics,
   submit replay, retained bytes and cross-account/profile denial.
3. **Private references across migrations:** new reflected fixtures seed all 21
   old domain tables at the deployed revision, then seed Phase 3 job/source/resource
   records. Every prior column and original object byte survives Phase 4/5,
   repeated upgrade, supported empty-Phase-4/5 downgrade and re-upgrade.
4. **CI omission gaps:** the backend gate now has `--require-device`, pins and
   records the exact device commit, requires all cross-repository suites, and
   rejects a skipped required class even when other tests in its file execute.
   Existing required-skip/deselection/collection-error checks remain in force.
5. **Incomplete rendered CI:** all four earlier phase browser fixtures and a new
   real local Next → FastAPI → SQLite student journey are required. Earlier
   fixtures retain screenshots, traces, console and network diagnostics on success
   or failure. The live journey registers/logs in, creates a profile, saves/selects,
   answers, checks scoring/History/Analytics, removes Practice while retaining the
   save/history, and checks axe/overflow at 1440/1024/390px.
6. **Stale fixtures:** Library opens the current Create or Import flow. Fresh Pi
   recovery/retention fixtures explicitly add their new question packs to Practice,
   matching Phase 5's authorized-candidate rule. No eligibility rule was relaxed.
7. **Lost-acknowledgement regression:** the new cross-repository scenario verifies
   exact downloaded size/hash/version, offline SQLite completion/reopen, stable
   payload, cloud commit with lost ACK, queue retry/ACK, exact replay, one History
   entry, one Analytics observation, cache reconciliation and revoked download.
   Its authenticated setup is synthetic; transport pairing has separate mandatory
   pairing/profile tests. This new scenario is collected, not locally accepted.

No device application, signing, display, touchscreen, boot, X11 or power setting changed.

## 4. Migration verification and schema safety

Actual pending chain:

```text
20261117_01
→ 20261120_01  targeted indexes
→ 20261120_02  assessment evidence checks
→ 20261122_01  jobs, private sources, learning resources
→ 20261122_02  resource organization, typed assignments, immutable submissions
→ 20261122_03  reviewed concepts and exact-version mapping history
```

Phase 2 added no migration. The source graph is linear with no competing head;
the graph/readiness regression checks agreement. SQLite migration checks use
Alembic metadata comparison and exact synthetic historical snapshots. They do not
prove PostgreSQL types, grants, RLS, constraint validity or production compatibility.

A fresh PostgreSQL 17 test cluster initialized under `artifacts/phase6/pg-*` on
port 55496. `psql` was denied by Windows socket policy (`10013`). The guarded
runner produced `connected/summary.json` with **BLOCKED / OperationalError**;
no connected migration or restricted-role case passed. The temporary cluster was
stopped; no existing cluster was reset or reused. Test target checks reject remote
hosts, Supabase server roles, wrong database names, libpq routing overrides,
unmarked nonempty databases and non-17 servers before destructive fixtures.

Production `current` must be observed afresh. If it differs from the planned
starting revision, stop and review the actual graph and schema. Never stamp,
reset, replay old Supabase ledger DDL or reconcile history by deleting evidence.
The reviewed operator migration target is explicitly **20261122_03**, not a
future moving `head`. Populated Phase 4/5 downgrade guards must not be bypassed.

## 5. Actual verification evidence

Artifacts are under `artifacts/phase6/` and ignored by Git. They use synthetic data.
Individual results overlap; they are not an aggregate full-suite count.

| Check | Actual outcome / evidence |
| --- | --- |
| New service journeys / migration / gate tests | Final run: **36 passed, 1 skipped**, 24.124s (`new-tests-final.xml`). The PostgreSQL migration variant is explicitly skipped without disposable connectivity. Earlier overlapping run: 35 passed, 1 skipped |
| Focused current backend selection | **93 passed, 1 failed, 3 skipped**, 78.67s (`backend-focused.xml`, `backend-focused.log`). The failure is the resource/submission HTTP event-loop prerequisite; skips are the Phase 4/5/6 PostgreSQL migration cases. This is not the complete backend gate |
| Broader backend regression attempt | BLOCKED at the explicit 420-second process limit (`backend-process.json`, `backend-local.log`); last captured stack was inside JSON-schema validation. Large-library acceptance remains incomplete. No complete-suite result accepted; do not rely on a JUnit left by an interrupted/overlapping attempt |
| Frontend unit suite | 70 passed, zero skips (`web-tests.log`) |
| Route type generation, TypeScript, ESLint | Passed (`web-types.log`, `web-lint.log`) |
| Production frontend build | BLOCKED: compile and TypeScript completed, static generation failed `EPERM` creating `_global-error.segments/_global-error` (`web-build.log`) |
| Edge rendered launch | BLOCKED: Windows Edge Elevator `80070005`, named-pipe/process closure (`browser-launch.log`). No new rendered screenshots or axe acceptance |
| Selected device software regressions | 82 passed, one explicitly deselected cloud integration case (`device-local.xml`, `device-local.log`) |
| Python asyncio / minimal TestClient | Both bounded 12-second probes timed out (`environment.json`); full HTTP gate BLOCKED |
| Guarded PostgreSQL/device preflight | BLOCKED before tests (`connected/summary.json`); records pinned device SHA |
| Cross-repository new sync scenario | Collection only (`device-cloud-collection.xml`); NOT RUN through real HTTP |
| Exact cloud/device schema copies and graph/readiness | **2 passed**, zero skips (`contracts.xml`) |
| PostgreSQL offline SQL generation | Passed for `20261117_01:20261122_03` (`migration-review.sql`); compilation only, no database connection or execution |
| Ruff / pip dependency consistency / workflow parsing | Passed locally. All three YAML workflows parsed and no continue-on-error step exists; no hosted execution implied |
| Current hosted CI | NOT RUN; changes are uncommitted/unpushed |
| Staging and production smoke | NOT RUN; no deployment authorized |

### Required gates

| Gate | Status | Acceptance still required |
| --- | --- | --- |
| A Alembic chain on PG17 | BLOCKED | Execute fresh/deployed/repeat/downgrade/re-upgrade/metadata checks on PG17 |
| B Exact historical preservation | BLOCKED | SQLite evidence exists; require connected exact records/object references and dump/restore |
| C Restricted runtime role | BLOCKED | Execute current curation/submission/RLS/grant fixtures under restricted role |
| D Mandatory backend HTTP/security | BLOCKED | Complete guarded suite; no required skips/deselection |
| E Frontend tests + production build | BLOCKED | Units/typecheck/lint pass; full current build must pass |
| F Rendered browser E2E | BLOCKED | All five suites + screenshots/trace/axe/console/overflow/interaction review |
| G Library/upload integration | BLOCKED | Local services are partial evidence; real HTTP/storage/browser flows remain |
| H Assignment/resource integration | BLOCKED | Local services/migrations are partial evidence; restricted-role/HTTP/Edge remain |
| I Knowledge Intelligence | BLOCKED | Local deterministic coverage exists; require full current suite, role and rendered gates |
| J Cloud/Pi synchronization | BLOCKED | Run mandatory pinned cross-repo suites and exact lost-ACK/revocation scenario |
| K Device compatibility | BLOCKED | Offline subset passes; full device/contract suites and target ARM64 acceptance still required |
| L Backup/restore review | NOT RUN | DBA/storage owner review and current isolated SQL + object restore rehearsal |
| M Deployment plan review | NOT RUN | Operator must review exact artifacts, maintenance plan and compatible fallback |
| N Physical Pi acceptance | NOT RUN | PENDING physical observations, recorded separately below |

## 6. Student journeys and remaining acceptance

| Journey | Existing/new evidence | Complete acceptance |
| --- | --- | --- |
| New student → profile → Library → assessment → History → Analytics | New service journey passes; real browser/API journey prepared | BLOCKED: registration/login and rendered execution |
| Saved My Library ↔ profile Practice | Catalog/service independence plus retained History; rendered fixtures prepared | BLOCKED: rendered/current HTTP |
| Upload → extraction → review → private publication → assessment | New combined service path; existing explicit-key/immutable/QR tests | BLOCKED: real HTTP/worker/Edge |
| Resources → collection/metadata/download/archive/restore | Existing bounded private-resource tests and immutable reference fixtures | BLOCKED: restricted role/private cloud storage/browser |
| Typed assignment → draft → submit → review → feedback | Existing file/text/MCQ and return/resubmit tests; submission journals retained | BLOCKED: full HTTP/role and real-session staging |
| Mistakes → recovery → fresh check → delayed retention | Deterministic replay fixtures; selected fresh-candidate rule retained | BLOCKED: current cross-device/rendered execution |
| Strategy calibration/comparison/sparse warnings | Held-out calibration/marking/time-exclusion fixtures | BLOCKED: full current run and rendered comparison |

API-intercepted browser fixtures establish UI behavior only. The new live browser
journey uses real application HTTP and synthetic SQLite; it still does not replace
PostgreSQL/RLS or staging/private-storage acceptance. Real teacher/student staging
sessions, phone QR expiry/revocation, and supported file previews remain to be observed.

Exact skipped focused cases:

- `backend/tests/test_phase5_migration.py::test_phase5_upgrade_rebuild_rollback_preserves_existing_domain[postgres]`
- `backend/tests/test_assignment_resource_migration.py::test_phase4_migration_preserves_domain_and_guards_submitted_evidence[postgres]`
- `backend/tests/test_phase6_migrations.py::test_combined_upgrade_preserves_private_objects_and_legacy_domain[postgres]`

The failed focused case is
`backend/tests/test_assignment_resources.py::test_real_http_resource_and_submission_boundary`;
its child Python `asyncio.run(asyncio.sleep(0))` probe timed out after five seconds.
The inherited import HTTP prerequisite also failed in the interrupted broader run;
neither failure is waived. The direct new cross-repository scenario was attempted
with a 25-second bound and timed out in TestClient setup
(`device-cloud-process.json`); collection of ten integration tests is not execution.
The one intentionally deselected offline device case is
`tests/faults/test_reliability.py::test_full_crash_offline_lost_ack_recovery_has_one_server_attempt`.

## 7. Security validation and residual debt

New combined tests explicitly reject foreign private packs, attempts, profile
History and import jobs. Existing suites cover owner-only originals, teacher/staff
scope, recipient-scoped downloads, draft privacy, immutable submitted revisions,
withdrawal/re-enrollment, QR expiry/revocation, unclaimed legacy attempts and
profile-isolated Analytics. These require current full HTTP/PG execution before a
security gate can pass.

New tables revoke PUBLIC/browser-role access and enable RLS; append-only evidence
has narrower grants and mutation triggers. Existing **shared backend-role tenant
isolation and broad legacy UPDATE/DELETE/migration grants remain security debt**.
No grant was changed. A safe later change needs an operation inventory of existing
services, restricted-role compatibility tests, a staging rehearsal and separate
operator permission before production revocation. Blanket revocation here would
break retained services without connected evidence.

Uploads use signature/archive/XML/size/page/pixel bounds, private ownership, source
hashes and bounded child parsers. Malware scanning and a complete hostile-document
sandbox are absent. Restrict worker network/filesystem/CPU/memory and decide supported
OCR availability before enabling those inputs. Do not advertise verified OCR quality
from mocked adapters. Storage cleanup must inventory every resource/submission/pack
reference and retain referenced originals; no blind object purge is authorized.

## 8. Performance and reliability findings

| Path | Synthetic evidence / practical limit |
| --- | --- |
| History | New bounded 40-attempt parity regression; exact version bytes loaded once rather than per attempt. No production latency claim |
| Library discovery/facets | Existing 1,000-added-pack fixture: one bounded catalog query, one facet query, no content-blob reads; details remain lazy |
| Saved/Practice lookup | Account/profile/set keys and batched selection serialization; saves remain distinct from selection |
| Knowledge | Existing 0/5/100/500-attempt fixtures; indexed evidence has bounded queries, legacy fallback remains available |
| Resource and teacher dashboard | Existing list fixtures assert bounded pagination and at most four SQL statements per tested operation |
| Import processing | Existing restart/lease/retry/cancel/storage-failure tests, parser subprocess timeout and bounded queue concurrency |
| Device delivery | Existing hash/size/version/retry/installed-ACK and removal-race fixtures; current full wire run pending |

Remaining measurements: representative PG17 EXPLAIN/buffers for all listed paths,
large-history full replay cost, upload/import poll throughput, large supported-file
limits under the actual worker resource policy, object-storage failure/recovery and
capacity/retention. No new production benchmark or SLO is claimed. Rebuild concept
metadata from retained exact bytes; never change attempts, responses or mapping
history to force projections to agree.

## 9. CI and release configuration

`.github/workflows/ci.yml` now requires PostgreSQL17 + complete backend/API/security
and cross-repo suites, with the exact device SHA checked out. It retains the cloud
lockfile and `pip check`; device imports get their explicit Python/Qt prerequisites.
The web job runs `npm ci`, tests/lint/type generation/typecheck/build, installs Edge,
starts a bounded local server and runs every mandatory browser suite. Each suite's
exit code is retained and any incomplete execution fails the job. Failure artifacts
are uploaded with `if: always()`; there is no `continue-on-error` acceptance bypass.

`device-cloud-integration.yml` now pins the same device SHA and runs the complete
device software suite through a phase-by-phase evidence recorder. It uses its own
dependency environment: cloud lockfile cryptography48 and device `<47` must not be
forced into one installed lock. The device job resolves the declared compatible
intersection separately and runs `pip check`; the backend job retains its own lock.
GUI simulation is not hardware acceptance. The separate database-phase1 workflow
still runs Python3.13/3.14 against the current discovered mandatory backend files.

No branch-protection setting was changed. A repository administrator must require
the cloud backend/web, database Python matrix and device compatibility jobs on the
**same reviewed cloud commit and pinned device commit**. Hosted execution cannot
start with these changes until a reviewed commit/push is approved. YAML parsing and
JavaScript/Python syntax checks are not CI execution.

The API declaration has no separate durable import worker service. Provision and
review a worker running `python -m backend.tools.import_worker` with the same schema,
private bucket and approved runtime credentials before enabling imports. Do not run
extraction in the Pi or rely on a transient web request to drain the queue.

## 10. Production migration and coordinated deployment sequence

These are operator instructions, **not authorization**. See
[PRODUCTION_RELEASE_CHECKLIST.md](PRODUCTION_RELEASE_CHECKLIST.md) for executable
commands, evidence and approval owners.

1. Review/freeze complete source and dependency locks. Obtain green hosted jobs on
   that exact commit and pinned device SHA. Confirm current production revision,
   provider artifact IDs/origins, runtime grants and private bucket configuration.
2. DBA/storage owner takes protected SQL and private-object backups with writers
   paused or a reviewed consistent-snapshot procedure. Include originals, figures,
   published packs, source references, submission files, feedback and offline-queue
   reconciliation metadata. Do not expose private records in CI artifacts.
3. Restore to a new isolated PG17 database/private bucket; reconcile exact synthetic
   rehearsal first, then securely review current-backup record/object hashes.
   `pg_restore --list` is not a restore. Test a previous compatible app against the
   retained new schema and record its artifact before authorizing rollout.
4. Schedule maintenance and stop/drain import workers and new starts/submissions.
   Prevent old/new API processes serving during schema transition. Keep Pi attempts
   queued locally; never clear queues or regenerate UUIDs to simplify migration.
5. With migration-role secrets loaded only in the approved operator process:
   `alembic -c backend/alembic.ini current`, verify expected starting revision,
   then `upgrade 20261122_03`, repeat the same upgrade, `check`, and protected
   inventory/audit reconciliation. Stop on drift, failed constraints, row/hash mismatch
   or unsupported revision. Do not run pytest/disposable verification on production.
6. Deploy the approved matching API artifact without production traffic. Verify
   `/health` 200 and `/ready` 200 with `migration=current` and `database=ok` under
   the actual restricted runtime role. Run permission/private-byte smoke tests.
7. Start the compatible worker with reviewed OS/container limits; enable approved
   OCR only after known-source quality verification. Deploy the matching Next frontend
   with runtime `API_URL`, exact `WEB_ORIGIN`/CORS and stable secrets.
8. Switch traffic only after API/schema/web compatibility and smoke checks pass.
   Exercise private import, scored practice, resources, text/file submission/review,
   account/profile denial, exact device download and UUID retry reconciliation.
9. Observe error rates, database readiness, storage failures, queue age/retries,
   sync ACKs/duplicate UUID conflicts, delivery failures and preserved submission
   references during the agreed pilot. Widen only after recorded reconciliation.

**Readiness transition:** old code expecting `20261117_01`/`20261120_02` reports
outdated after migration; new code expecting `20261122_03` reports outdated before
it. A maintenance window or proven compatible bridge build is mandatory. Do not
relax `/ready`, stamp revisions, or start new code against an old schema.
No device release is required by this patch; any future OTA assessment is separate.

## 11. Rollback and failure recovery

- API/web rollback must select a recorded build proven compatible with retained
  `20261122_03` and unchanged v1 device APIs. A historical artifact with an older
  exact-readiness constant is not a usable fallback without compatibility testing.
  Keep maintenance on if no compatible fallback exists; prefer a reviewed fix forward.
- Retain additive schema after student use. Phase 4/5 guards prevent destructive
  downgrade of submissions/curation. Phase 3 downgrade drops import/resource tables
  and is unsafe once populated. Do not delete rows to satisfy downgrade guards.
- Stop extraction workers before reverting importer code. Preserve sources, drafts,
  corrections and publication retry keys. Reclaim expired leases through the normal
  bounded retry path after a compatible worker returns; do not zero live leases or
  recreate deterministic published sets indiscriminately.
- Keep pending Pi attempts, UUIDs, ownership, timing, confidence and pinned content.
  On authorization failure retain sync attention; operator requeue grants nothing
  and must use the same UUID after authorization is resolved. Previously accepted
  identical retries remain acknowledgable; newly unauthorized downloads stay denied.
- Preserve immutable assignment revisions, revision-file links and feedback. Restore
  SQL and private bytes coherently into **new** destinations; reconcile post-backup
  writes and pending uploads before any approved cutover. Never restore an old dump
  over newly accepted attempts or submissions. Never reset production as rollback.

## 12. Physical Pi acceptance — PENDING

Gate N is **NOT RUN**. There were no physical observations in this task. Record
device serial/operator/time, installed release, cloud commit/revision, exact pack
hash/version, local attempt UUID and final cloud ACK for the following checklist.

- [ ] Boot the currently installed release into the application; record running
  version and effective data path without changing boot/display/touch configuration.
- [ ] Check touch accuracy, all navigation targets and display safe area.
- [ ] Check local database integrity using the application's diagnostic/backup tools.
- [ ] Pair to synthetic pilot account, link the intended StudyProfile only.
- [ ] Send one compatible private pack; verify exact hash/version and download/install
  progress. Test interruption/retry without replacing valid bytes with partial data.
- [ ] Disconnect Wi-Fi, complete a scored assessment with confidence/timing, restart
  the application/device and verify pending attempt/UUID/answers survive.
- [ ] Reconnect, observe durable cloud ACK and one local/unified History result.
- [ ] Repeat upload; confirm one cloud attempt and one set of Analytics observations.
- [ ] Publish a separate approved test content version; an old attempt remains pinned.
- [ ] Revoke the link; new downloads fail, cached eligibility refreshes, existing
  historical evidence and pending queue remain preserved with clear sync attention.
- [ ] Record display/touch/power/Wi-Fi behavior separately from software CI results.

## 13. Outstanding blockers and final release checklist

1. Approve review/commit/push of the combined source so real hosted gates can run.
2. Resolve any actual hosted failures; require PG17 preservation/role/HTTP and all
   five rendered suites. Source and syntax readiness alone are insufficient.
3. Run staging on the actual private-storage/worker configuration, including real
   student/teacher isolation, QR, file-preview and failure-recovery paths.
4. Review current catalog provenance/taxonomy and academically review concept/mapping
   curation. Preserve unknown/unmapped states rather than seeding invented mastery.
5. Review/execute protected current backup and SQL/object restore rehearsal.
6. Approve maintenance/deployment order and compatible rollback artifact; confirm
   repository required-check enforcement and operational owners.
7. Record physical-device acceptance. Obtain explicit production approval only
   after all mandatory gates have actual evidence.

The detailed checklist is the release decision record. No unchecked or blocked
gate is waived by this report. **PRODUCTION RELEASE: NOT READY.**

## 14. Phase 6 changed-file inventory and reproduction

Only the following source changes belong to this phase; the earlier Phase 2–5
uncommitted implementation is retained and remains subject to combined review.

```text
.github/workflows/ci.yml
.github/workflows/device-cloud-integration.yml
backend/app/api/routes/library.py
backend/app/api/routes/practice.py
backend/app/services/practice.py
backend/tools/verify_database_phase1.py
backend/tools/verify_device_phase6.py
backend/tests/test_phase1_verification_runner.py
backend/tests/test_unified_device_sync.py
backend/tests/test_phase6_journeys.py
backend/tests/test_phase6_migrations.py
web/tests/browser-evidence.mjs
web/tests/platform.browser.mjs
web/tests/platform-live.browser.mjs
web/tests/library-phase2.browser.mjs
web/tests/universal-import.browser.mjs
web/tests/assignment-resources.browser.mjs
web/tests/knowledge-phase5.browser.mjs
docs/ANALYTICS_CONTRACT.md
docs/DEVICE_CLOUD_CONTRACT.md
docs/PHASE6_PLATFORM_INTEGRATION_REPORT.md
docs/PRODUCTION_RELEASE_CHECKLIST.md
```

Next type generation also regenerated `web/next-env.d.ts`; temporary Phase 6 build
references were removed from `web/tsconfig.json`. No product UI redesign or device
source change was made. Test artifacts remain ignored. A final source hash manifest
and revision graph are recorded under `artifacts/phase6/` for local review.

Reproduce the focused local checks from the cloud root (these still report missing
PG/HTTP prerequisites honestly):

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml backend/tests/test_phase6_journeys.py backend/tests/test_phase6_migrations.py backend/tests/test_phase1_verification_runner.py -q -r a --junitxml=artifacts/phase6/new-tests-final.xml
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml backend/tests/test_assignment_resources.py backend/tests/test_phase5_intelligence.py backend/tests/test_phase5_migration.py backend/tests/test_assignment_resource_migration.py backend/tests/test_knowledge_intelligence.py -q -r a
.\.venv\Scripts\python.exe -m ruff check backend shared schemas tests
```

The full current PostgreSQL/HTTP/device runner and complete rendered commands are
in the release checklist. Do not replace those required gates with these focused
local selections. Next action is approval of the reviewed source publication for
real CI, followed by actual staging/restore/hardware evidence and separate release
approval. No production action is approved now.
