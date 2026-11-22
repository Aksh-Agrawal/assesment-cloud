# Questraa Phase 2 — Library restructuring report

Status: **PARTIALLY READY**. Local functional slices are implemented. Production deployment is **not ready/authorized**. Rendered Edge verification, a successful production build, and the current catalog metadata review remain outstanding. No commit, push, deployment, production query/migration, Supabase mutation, or OTA publication was performed.

## 1. Baseline and implementation map

Inspected both repositories, applicable AGENTS.md files, the requested Library/upload/portal/home/API/model files, the five requested contracts/audit, tests, JEE preparation/publication code, and device profile-library/client/controller code. Both working trees were clean initially. Cloud checkout is `phase1-db-verification`, baseline `6f68a0f`; this work stays in that checkout without switching branches. Device checkout remains unchanged.

The Phase 1 audit now records connected CI success on `e12ff30db86229198ca607cab270785b53441f36`, run `44744946235`, for Python 3.13/3.14 and PostgreSQL 17. That is prior recorded evidence, not a new Phase 2 CI result. Its rollout and exact-commit review requirements still apply. No Phase 1 migrations, workflow, runner, or audit file were edited.

Implementation map: display-only taxonomy and catalog query service → extend existing discovery/detail routes → one Explore/My Library flow and reusable card → retain canonical Practice/device statuses → batch Practice reads → add isolated regression/performance tests and an Edge browser workflow → update contracts and document blockers.

## 2. Existing architecture and confirmed problems

| Entity | Responsibility retained |
|---|---|
| QuestionSet | Stable identity, ownership, archive status |
| QuestionPack | Immutable artifact identity, original metadata, SHA-256/storage key |
| ContentVersion | Exact bytes and publication state |
| StudentLibraryPublication | Explicit public discovery permission |
| SavedLibraryItem | Account-scoped saved membership |
| LibrarySelection | StudyProfile-scoped practice eligibility |
| ProfileContentDelivery | Exact linked-device delivery/removal intent and acknowledgements |

Code confirms separate Browse/General, IAT, Sample, NEET preview, My Library and My Uploads paths. JEE chapters and IAT packs used different presentation paths. JEE chapter details fetched every linked pack's versions; Browse also fetched a separate IAT preview. Card source labels inferred Sample/Demo from title text and treated other publisher content as Official without provenance evidence. Existing saved filtering materialized every saved set and every profile selection before paginating. Practice selection serialization performed per-selection pack, recipient and device queries.

The saved and selected database entities themselves are correct; their distinction needed clearer UI. The retained fallback metadata for unavailable selections did not expose a reliable availability flag. That is now fixed without deleting fallback metadata or historical content.

Inspected existing `output/audit-screenshots/03-library-390-mobile.png`: it confirms overlapping tabs, a development fixture marked Official, verbose version language and a long card list. This is an **older screenshot**, not proof of the current or newly rendered layout. No new screenshot is claimed.

## 3. Content taxonomy and catalog quality

No local catalog database/snapshot exists in this checkout; credentials and production databases were not used. Historical observations (721 sets/packs, 711 publications, 710 enabled, 620 JEE packs split Mathematics 210/Chemistry 205/Physics 205) are **not reverified current counts**.

Actual checked-in source files:

| File | Explicit subject/chapter | Questions | Version |
|---|---|---:|---:|
| content/sample_biology.json | Biology / Cell: The Unit of Life | 20 | 1 |
| content/sample_set_1.json | Biology / Cell: The Unit of Life | 5 | 1 |
| content/sample_set_2.json | Biology / Cell: The Unit of Life | 5 | 1 |
| content/sample_set_3.json | Biology / Cell: The Unit of Life | 5 | 1 |
| content/sample_set_4.json | Biology / Cell: The Unit of Life | 5 | 1 |

These are five source fixtures, **not five currently published sets**. They contain 40 question entries with overlap; this is not a unique-question count. Biology has 20 explicit cell topics; each sample contains the first five. They provide no verified examination category or official-paper provenance. Private upload counts/versions and deployed IAT metadata cannot be established from these files.

`prepare_jee_pi.py` explicitly writes `JEE Main <subject>`; the new taxonomy normalizes these to JEE Main → Physics/Chemistry/Mathematics. Explicit `IAT Physics/Chemistry/Mathematics/Biology` labels normalize similarly. The existing public publisher namespace `iat-` plus a recognized subject is an explicit legacy IAT mapping. Title-only legacy labels remain Other until reviewed. Mathematics includes exact Math/Maths aliases. Private uploads always retain My upload source and Other exam classification, even if their author enters an exam-like subject. Their subject can still be normalized for display.

Only categories present in authorized facet results appear as filter choices. NEET and JEE Advanced are not invented from titles. Exact checked-in sample identities are allowlisted as Sample. Other public content is labelled Published question bank, **never Official**. Original subject/chapter/title fields, bytes, storage keys and hashes remain unchanged. `origin=official` remains only as an existing compatibility wire field and is not rendered as provenance.

Quality gaps: topics, difficulty and marking live inside immutable ContentVersion bytes, not searchable catalog columns; publisher provenance is not a verified source field; some legacy rows may have only title-derived exam hints; no current full snapshot is available. Unknown chapter/subject metadata is retained, not fabricated.

A new read-only audit command accepts an explicitly supplied local SQLite snapshot, uses `mode=ro`, ignores DATABASE_URL, and cannot connect to production PostgreSQL/Supabase:

```powershell
.\.venv\Scripts\python.exe -m backend.tools.audit_library_catalog --snapshot C:/tmp/reviewed-catalog.db
```

It reports raw record/version/publication totals, private-set counts without private titles, authorized latest public exam/subject/chapter groups, question sums and quality flags. Snapshot acquisition/restore is intentionally outside this task. Do not treat aggregate question sums as deduplicated questions.

## 4. Student navigation

| Previous entry | New responsibility |
|---|---|
| Browse/General, IAT, Sample, separate JEE panel | Explore, with one paginated catalog and exam/source filters |
| Selected-labelled saved tab, My Uploads | My Library: union of account saves and owned uploads, deduplicated by set |
| Practice & Downloads | Existing `/practice/{profile}` route: selections, unfinished practice, Pi operations |
| Institute assignments | Assignments link to existing `/institutes/{profile}`; no duplicate records/screens |
| NEET upcoming preview | Removed from Library navigation; compatibility API/legacy routes retained |

The application's primary Home/Library/Practice/History shell and visual tokens are retained. My Library explains that saving is account-level and does not select Practice. Create/manage uploads opens the existing JSON uploader and manual builder within My Library; the normal cards are hidden while managing uploads, avoiding duplicate representations in one view. Recently added sorts saved timestamps/own publication timestamps. Explore defaults to subject/chapter grouping.

## 5. Backend and API changes

- `library_catalog.py` centralizes SQL display taxonomy, owner-scoped saved/selection subqueries, filters and sorting. No pack deserialization for listing/facets.
- Existing `GET /api/v1/student/library` retains items/next_offset, original fields, max limit 100, legacy category/general/iat behavior and original-subject filtering. Added `exam`, `source`, `collection`, `sort`; title/subject/chapter search escapes wildcard input. `selected` still requires an owned profile. Current UI requests 24 sets/page.
- New `GET .../library/facets` addresses the verified gap of browsing subjects/chapters without downloading all packs. Grouped metadata is paginated at max 100 groups; optional exam/subject/collection scoping. Question counts sum latest eligible sets only.
- Existing detail route adds owned-profile saved/selection state, safe topic/difficulty aggregates, marking, edit authorization, and Pi compatibility. It reads **one authorized current version** on demand and never returns questions, answers, explanations or storage paths.
- Existing versions endpoint is fetched only when a student expands Published versions. No per-card version requests.
- Existing mutation routes and Pi endpoints preserve request/response identity and authorization semantics.
- Practice serialization batches eligible packs and recipients/devices. One optional fallback query handles unavailable metadata. Pending removals use one subquery rather than per-selection probes.
- Retained selection metadata now includes explicit availability/web_practice state. Hidden/archived content cannot offer a browser-start action or a new Pi send action in the UI. Removing it remains possible.

## 6. Frontend details and state handling

One reusable QuestionSetCard supports Explore, My Library and Practice. It shows title, verified category, normalized subject, chapter, count, safe source, saved/Practice state; Add to Practice and Open Practice are mutually exclusive. Save/Unsave is secondary, inside save options or details. Details show available distributions and clearly state unknown information.

Filters include exam, subject, chapter, search, source, saved and profile Practice status; four sort modes; previous/next pages; expandable chapter grouping with question/set counts. Filter changes reset pagination; exam changes clear subject/chapter; profile switching clears stale selection/device/details data and selected filtering. There are labelled native controls, 48px summary targets, existing button styles, focus indicators, loading cards, persistent mutation messages, retryable errors and empty-state actions. No animation or new design system is introduced.

Canonical AssessmentDeviceStatus is reused, including failed retry, installed, revoked, version-update and removal states. Polling refreshes only active operations while visible. It does not reload the whole discovery catalog. Failures remain visible. Unavailable cards show retained history text instead of raw IDs.

## 7. Database and Pi compatibility

**No migrations, tables, columns, indexes or production data changes.** Revision history through `20261120_02` is untouched. Taxonomy is a SQL projection; published artifacts are not rewritten.

Device repository was inspected read-only. Its catalog/download/status, exact hash verification, local profile eligibility, bounded cache refresh, offline cache retention, retry and removal behavior remain unchanged. New display fields do not alter the device wire catalog. Device tests run against temporary local SQLite fixtures and mocked transports, not physical hardware. No display, touch, kiosk, OTA, credential or hardware settings were changed.

Historical assessments retain pinned set/version evidence. New tests compare complete attempt/response rows and original content bytes after a private version update and removal. History/scoring routes are unchanged.

## 8. Performance findings

| Path | Baseline from inspected code | New measured assertion |
|---|---|---|
| Catalog without profile | Pack query + all saved sets + (when applicable) all profile selections | One SQL query, 24 returned sets + one lookahead |
| Profile-scoped catalog | Adds owned-profile validation and materialized selections | Owned-profile validation + one correlated metadata query |
| Facets | Separate archive/IAT data and client-derived groups | One aggregate SQL query, bounded groups + lookahead |
| Selection metadata | Latest/recipient/device queries per card | Two metadata queries for all rows; one optional unavailable fallback |
| JEE details | Version requests for every pack in a chapter | One set detail request; versions only when expanded |

The representative fixture creates 1,000 additional sets (1,004 visible to the account). Tests assert 24 results, next_offset=24, exactly one catalog SQL statement, one facet SQL statement, and no ContentVersion.data selection on either path. This is a query-shape/size benchmark, **not a production PostgreSQL latency claim**. Indexed owner/profile/set keys support the correlated lookups. A production query-plan/latency comparison remains outstanding. No speculative search index or external search service was added.

## 9. Verification results

Results are updated at completion below. Temporary databases use explicit fixture URLs; no command reads application production DATABASE_URL.

- New backend catalog/service tests: **12 passed**, zero skipped, SQLite foreign keys enabled (93.32 seconds including creation of the 1,000-set fixture). Includes legacy taxonomy, audit privacy, save/profile isolation, immutable attempt/response preservation, delivery/version/revocation/removal and batch-query parity.
- Frontend unit suite: **46 passed**, zero skipped; includes navigation, lazy details, save/selection independence, filters, unavailable packs and existing canonical delivery tests.
- TypeScript: **passed**.
- Targeted ESLint: **passed** after replacing synchronous loading state with keyed completion state.
- Device existing content suites (`test_profile_library`, `test_question_banks`, `test_content_sync`): **29 passed**.
- Preserved Phase 1 local audit/runner suites: **45 passed, 4 PostgreSQL cases skipped**. These are not new connected Phase 1/Phase 2 verification results.
- Existing backend TestClient Library suite: stalled without test results; stopped its own process. **Not passed.** No skips were introduced to conceal this.
- `npm run build` (Turbopack): did not complete in this environment and was stopped. Webpack diagnostic build: **failed**, EPERM creating `.next/types/app/api`. No production build pass is claimed.
- Edge Playwright launch: **blocked**, Edge closed with Windows `CoCreateInstance ... 80070005`/named-pipe errors. Alternate managed runner unavailable (`CODEX_CLI_PATH`). No responsive/axe/end-to-end rendered pass or new screenshots claimed.
- Read-only snapshot CLI follow-up: **1 passed, 11 unrelated cases deselected**; exercises main() against the local fixture and asserts mode=ro/uri=true. This focused rerun is not a full connected gate.
- Existing optional browser scripts were adapted to new filter/navigation/detail selectors and explicit secondary-control expansion. All changed scripts pass syntax checks; their real browser/API runs remain unverified here.
- Ruff and `git diff --check`: **passed**.
- `library-phase2.browser.mjs`: reproducible local fixture workflow for 1440/1024/390px, filters, pagination, details, save/select, uploads entry, profile switching, loading/error recovery, axe, touch targets, console errors and overflow. It deliberately fails if Edge cannot launch. API interception tests UI behavior, not server authorization. Syntax check passed; rendered run remains blocked.

## 10. Remaining issues and deployment prerequisites

1. Run the new browser workflow on a machine where Edge/Playwright launches. Fix any rendered issues and require desktop/tablet/mobile, axe, no overflow and no unhandled console errors. Until then local UI acceptance is incomplete.
2. Obtain a passing full Next.js production build from a writable build environment.
3. Run full existing HTTP/security, device-contract and Phase 1 PostgreSQL gates against the **Phase 2 tree**, using disposable PostgreSQL 17. Prior Phase 1 CI is not validation of these new changes. Do not waive skipped/missing required cases.
4. Audit a current authorized restored catalog snapshot. Review title-only IAT legacy rows and any noncanonical JEE metadata before promising complete examination categorization. Classification here identifies an exam collection, never proof of an official examination paper.
5. **Catalog-wide topic filtering remains unimplemented.** Topic distributions are available in details. A reviewed additive metadata index/backfill would be needed to filter efficiently without deserializing every immutable pack; this phase does not invent data or silently scan all pack JSON.
6. Facets are bounded and can be expanded with Load more subjects and chapters. Until more facet pages are loaded, dropdown choices reflect loaded groups; search still queries the full authorized catalog. A separate bounded subject/exam-summary optimization may improve very large taxonomies.
7. Existing upload management retains its legacy full owner-list endpoint; normal My Library listing is paginated. Selection/delivery serialization is batched, but the legacy selection array/operation polling protocol remains unchanged. Very large profile/editor lists need a separate compatible pagination rollout.
8. Source attribution remains conservative because the schema does not store verified publisher provenance. Full educational licensing/source review is outside software authorization.
9. Review current Phase 1 production prerequisites, exact reviewed commit, backups/restores, reconciliation and repository required-check enforcement. Production deployment requires separate authorization. No Phase 2 deployment was performed.

Phase 3 extraction and Phase 4 submission features are not included. Pi physical validation is not claimed.

## 11. Verify student workflows locally

Use an isolated backend database/storage and normal development startup; never point fixtures/tests at production. With authorized published content and two owned StudyProfiles:

1. Open `/library/{profile}` → Explore. Choose JEE Main, Physics and a chapter; search; move pages; open details. Confirm original content identity and safe distributions.
2. Save a set → My Library. Switch profiles: it stays saved for the account, but Practice state changes per profile. Unsave: Practice/history remain intact.
3. Add a set to Practice → Open Practice. Start browser practice or expand Raspberry Pi and practice options to send to an exact active link. Installed state must not show Send to Pi. Failures offer Retry.
4. My Library → Create or manage uploads. Use existing JSON validation/manual builder, edit to create a new immutable version, return to My Library, then add to the correct profile's Practice.
5. Remove from Practice; confirm removal progress and historical review. Hide/archive content and confirm no new-start action. Retry failed device delivery/removal using existing workflows.
6. Assignments opens the existing institute work screen for the active profile.

Commands (cloud root unless noted):

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_library_catalog.py -q
.\.venv\Scripts\python.exe -m pytest backend/tests/test_library.py backend/tests/test_practice.py backend/tests/test_device_operations.py -q
.\.venv\Scripts\python.exe -m pytest backend/tests/test_database_stabilization.py backend/tests/test_phase1_verification_runner.py -q
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run build
```

In a separate terminal with the isolated web server running on localhost:3100, from `web`:

```powershell
$env:LIBRARY_TEST_URL='http://localhost:3100'
node tests/library-phase2.browser.mjs
```

The second pytest command requires functioning TestClient and connected verification through the existing guarded CI runner where appropriate. Do not count environment skips as passed tests.

## 12. Rollback

No database downgrade or data cleanup is required. Before accepting later edits, save the Phase 2 diff for review. Revert **only the listed Phase 2 files/hunks** to the baseline in version control (or restore the prior reviewed application build). Do not use a broad working-tree reset, delete student data, downgrade Phase 1, or remove saved/selection/delivery rows. The old app can read the unchanged schema and published bytes. Existing student mutations made through the new UI retain the same save/select/delivery semantics. Keep prior immutable versions for history.

## 13. Modified files

- backend/app/api/routes/library.py
- backend/app/services/library.py
- backend/app/services/library_catalog.py (new)
- backend/tests/test_library_catalog.py (new)
- backend/tools/audit_library_catalog.py (new)
- web/components/student-library.tsx
- web/components/student-shell.module.css
- web/lib/student-api.ts
- web/tests/library.test.mjs
- web/tests/library-phase2.browser.mjs (new)
- web/tests/library-browser-actions.mjs (new)
- web/tests/content-lifecycle.browser.mjs
- web/tests/dashboard.browser.mjs
- web/tests/practice.browser.mjs
- web/tests/student.browser.mjs
- web/tests/verify-production-ux.mjs
- docs/LIBRARY_RESTRUCTURING_REPORT.md (new)
- docs/STUDENT_LIBRARY_CONTRACT.md
- docs/PRODUCT_STATE_CONTRACT.md
- docs/STUDENT_USER_JOURNEYS.md

Device modified files: **none**. Phase 1 migration/audit/workflow modified files: **none**.
