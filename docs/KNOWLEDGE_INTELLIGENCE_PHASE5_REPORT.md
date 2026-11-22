# Questraa Phase 5: Knowledge Intelligence

22 November 2026. **Local implementation present; acceptance remains incomplete.**

This report describes the existing uncommitted Phase 5 implementation and the
continuation verification performed on the combined Phase 2–5 working tree.
Production readiness is not established. No database migration, deployment,
commit, push, release or Raspberry Pi installation was performed in this continuation.

## Implemented behavior

- Analytics → Knowledge Map offers recorded topics and reviewed concepts, retaining
  the existing profile and recent-attempt window. Concept results support curriculum,
  subject and chapter filters, pagination, retry and exact historical answer links.
- Canonical concepts have curriculum-scoped slugs, hierarchy, reviewed aliases,
  provenance, revisions and deprecation. Ambiguous aliases remain ambiguous.
  Neither pack titles nor student outcomes automatically establish concept identity.
- Questions map to zero or more concepts by exact published content version and
  question ID. Mapping decisions are append-only reviewed revisions; pending or
  rejected latest decisions do not contribute. Private uploaded content is excluded
  from administrative curation.
- Rebuildable question metadata records topic, difficulty, question type, source
  hash and calculation version. A complete valid index avoids loading published
  content blobs for recent evidence and selected-topic lookup. Unindexed legacy
  content retains a byte-reading fallback. Rebuilding validates bytes and identities
  without changing published content or mapping history.
- Concept projections use owned completed Attempt/AttemptResponse evidence, including
  Web and Pi sources, and preserve missing confidence, explicit Unrated, skipped and
  ungraded counts. Multiple concept mappings do not increase the whole-profile
  denominator. Mapping coverage is independent of concept display filters.
- Improvement comparisons require two disjoint groups of attempts, at least six
  graded answers and two attempts in each, matching difficulty/type distributions,
  and distinct questions. Sparse, repeated-question or stale results do not become
  claims of improvement or delayed retention. Prerequisite suggestions require
  repeated confident errors and separately reviewed relationships.
- Recovery candidates come from the active profile's authorized Practice selections
  and exclude previously seen questions. A skipped/ungraded retention check does
  not become failed recall. Archived profiles preserve evidence and disable new checks.
- Retention exposes verification time, overdue state and completed/failed review
  counts. The UI offers all completed review history beyond the recent-attempt window.
- Exam Strategy deduplicates evidence, calibrates only from earlier attempts and
  exposes coverage and assumptions. It adds stronger-subject ordering, recorded-time
  budgeting and signed correct/wrong/skip rewards. Expected marks exclude unknown
  outcomes and are not a prediction of an exam score.

Existing automatic assessment scoring, file-submission feedback and private learning
resources retain their distinct responsibilities. No new device protocol is required.
No physical Pi or hosted synchronization acceptance is claimed.

## API and schema

Student knowledge remains under the existing authenticated route:

`GET /api/v1/student/profiles/{profile_id}/analytics/knowledge`

Use `view=concepts`, `window=5|10|20`, `offset`, `limit`, and optional `namespace`,
`subject`, `chapter`, `concept_id`. The response includes `overall`, mapping coverage,
facets, concept evidence, comparison/prerequisite details and `next_offset`.
The existing `/analytics/knowledge/trend` route also accepts `concept_id`.

Administrator-only curation uses `/api/v1/admin/knowledge`:

| Method and suffix | Purpose |
|---|---|
| GET `/concepts` | Paginated catalog; optional curriculum filter |
| PUT `/concepts/{concept_id}` | Revision-checked concept creation/edit |
| POST `/concepts/{concept_id}/aliases` | Reviewed alias |
| GET `/resolve` | Explicit curriculum/subject/chapter alias resolution |
| POST `/index` | Rebuild at most ten explicit or cursor-selected published versions |
| GET `/versions/{version_id}/mappings` | Paginated mapping revision history |
| POST `/versions/{version_id}/mappings` | Append a reviewed mapping decision |
| GET `/prerequisites` | Paginated dependencies for a concept |
| PUT `/prerequisites` | Revision-checked prerequisite; reject cycles |

The additive Alembic revision is `20261122_03`, following `20261122_02`.
It adds `knowledge_concepts`, `concept_aliases`, `concept_prerequisites`,
`question_metadata` and `question_concept_mappings`. Readiness expects this new head.
PostgreSQL grants/RLS policies restrict access to the backend role; mapping history
permits SELECT/INSERT only and has UPDATE/DELETE rejection triggers on PostgreSQL
and SQLite. Other taxonomy/index records are editable, not immutable audit journals.

An empty curation schema may downgrade. Once concepts, aliases, prerequisites or
mapping decisions exist, downgrade refuses to discard that evidence. Preserve the
additive schema and use a compatible application rollback after student use.

## Verification evidence

| Check | Observed result |
|---|---|
| Continuation: Phase 5 intelligence, migration and existing knowledge tests | **39 passed, 1 skipped**, 23.33 seconds. PostgreSQL migration case skipped without disposable `WORKFLOW_TEST_ADMIN_URL`; SQLite migration, preserved domain snapshot, drift/rebuild and immutable mapping checks passed. |
| Frontend tests | **70 passed**, zero failures/skips. Includes four concept/retention tests plus uploads, assignments, Library, proxies and existing student flows. |
| TypeScript, ESLint, Ruff | Passed. |
| Alembic graph | One head: `20261122_03`. |
| Whitespace validation | `git diff --check` passed; existing LF/CRLF notices remain. |
| Production frontend build | **Blocked**: Windows EPERM creating `.next-phase5-continue-20261122/types/app/api/student`. No build pass. |
| Edge rendered verification | **Blocked before navigation**: Edge elevator `80070005`, named-pipe closure. No responsive, keyboard, axe, touch-target, interaction or console/overflow acceptance pass. |
| Earlier broad backend result already on disk | **162 passed, 2 failed, 10 skipped**, 335.930 seconds, from `output/phase5-backend-results.xml`. Not a new full-suite run. |

The earlier broad failures are the resource/submission and upload HTTP tests: their
Python event-loop/socketpair prerequisites failed or timed out before application
assertions. Ten skips cover connected PostgreSQL migration/preservation/readiness
and restricted-role checks. These remain unresolved requirements, not passing tests.

The focused intelligence tests cover synthetic volumes of 0/5/100/500 attempts,
bounded recent projection SQL (at most eight statements in the fixture), no indexed
content-blob reads, profile isolation, taxonomy ambiguity/cycles, exact-version
mapping revisions, conservative comparisons, retention and strategy behavior.
This is not a production latency or throughput benchmark.

## Reproduction

From the cloud repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_phase5_intelligence.py backend/tests/test_phase5_migration.py backend/tests/test_knowledge_intelligence.py -q -r a --junitxml=output/phase5-continuation-results.xml
.\.venv\Scripts\python.exe -m ruff check backend shared schemas tests
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini heads
git diff --check
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run lint
```

The continuation build used a dedicated output directory and one build worker:

```powershell
Set-Location web
$env:QUESTRAA_NEXT_DIST_DIR = '.next-phase5-continue-20261122'
$env:CIRCLE_NODE_TOTAL = '2'
npm run build -- --webpack
Remove-Item Env:QUESTRAA_NEXT_DIST_DIR
Remove-Item Env:CIRCLE_NODE_TOTAL
```

`node web/tests/knowledge-phase5.browser.mjs` attempts Edge launch before navigation.
For the full fixture run, first start the local web application on 127.0.0.1:3105
or set `KNOWLEDGE_TEST_URL` to its local URL. The script covers 1440/1024/390px,
concept filters, retry, profile switching, evidence links, recovery/retention,
axe, target sizes, console errors and horizontal overflow. API fixtures establish
UI behavior only; they do not replace real HTTP authorization verification.

## Remaining acceptance work

1. Run the exact combined tree's guarded PostgreSQL 17/HTTP/security verification in
   an environment that permits loopback connections and Python event-loop creation.
   The existing `backend.tools.verify_database_phase1` gate discovers new backend
   test files and fails required skips/deselections. Do not use production credentials.
2. Obtain a production build and rendered Edge/axe acceptance at all three widths.
3. Review curriculum taxonomy and question mappings before presenting populated
   concept results. No production curriculum was seeded and no academic correctness
   of mappings is established by the synthetic tests.
4. Rehearse the additive migration, readiness and runtime grants on an authorized
   disposable PostgreSQL database. Retain historical attempts, files and curation.
5. Review the combined Phase 2–5 diff and earlier reports before any production rollout.
   Earlier build/browser/HTTP/database blockers have not been waived by this report.

## Follow-up: mandatory CI acceptance and runtime curation checks

The follow-up changes `.github/workflows/ci.yml` so ordinary push/PR verification
uses the same guarded disposable PostgreSQL/HTTP runner as the dedicated database
workflow. Its database name, service health check and both connection URLs match
the runner's exact target restrictions. Required skips and deselections therefore
fail this job rather than allowing a plain pytest run to look successful. The
runner's mandatory-file regression assertion explicitly includes Phase 5 tests.

The web job now installs Microsoft Edge, starts the production Next.js server on
loopback, requires readiness and runs the existing Phase 5 fixture at all three
widths. Failure propagates to the job. A shell trap stops its server. Screenshots
of Concepts/Recovery/Retention, per-width traces and request/error diagnostics,
and server logs are uploaded even after a failure when those files exist.
The fixture opens concept evidence with the keyboard and ignores only the
deliberately injected 503 URL, rather than suppressing every console 503.

CI generates Next.js route types before typechecking. Stale temporary Phase 5 build
paths were removed from `web/tsconfig.json`, and the installed `next typegen`
command successfully regenerated `next-env.d.ts` against the default `.next` path.

The restricted-role PostgreSQL test now invokes actual curation services under
`assessment_backend`: create/update concepts, resolve a reviewed alias, save a
prerequisite, rebuild metadata and append approved/rejected/reapproved mappings.
It checks that mapping UPDATE/DELETE remain denied and all three revisions survive.
This supplements grant/policy inspection with real service operations; **this new
connected path has not executed successfully in the local environment**.

Follow-up validation:

| Check | Actual result |
|---|---|
| Runner safety, Phase 5 intelligence/migration, runtime-role test collection | **59 passed, 2 skipped**, 29.55 seconds. Skips are PostgreSQL migration and restricted-role cases without disposable connections. Evidence: `artifacts/phase5-verification-update.xml`. |
| Frontend unit regressions | **70 passed**, zero failures/skips, 6.41 seconds. |
| Ruff, ESLint, Python compilation, browser-script syntax | Passed. No application TypeScript changed in this follow-up. |
| Default-path route generation and TypeScript | `next typegen` and the subsequent `npm run typecheck` both passed after removing stale build references. |
| Final mandatory-file regression assertion | **29 passed**, 14.40 seconds, after explicitly including Phase 5. This overlaps the 59-test run, not an additional disjoint total. |
| CI YAML and actual runner target guard | Passed local parsing and `target_url` validation against the job environment, including exact service/database identity and matching URLs. This is not a hosted CI execution. |
| Isolated Linux availability | WSL returned `Wsl/E_ACCESSDENIED`; Docker was not found. No usable local Linux environment established. |
| Shell syntax execution | Git Bash failed before parsing with `NtCreateDirectoryObject ... 0xC0000022`. No Bash syntax-execution pass claimed. |
| Hosted CI / rendered acceptance | Not run. Changes remain local and uncommitted; no push or workflow dispatch was performed. Earlier build/Edge/connected checks remain blocked locally. |

The CI changes make the remaining verification executable and mandatory; they
do not establish acceptance until the exact tree actually passes those jobs.
