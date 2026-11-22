# Questraa Phase 3 — Universal question and document uploads

**PHASE 3 — UNIVERSAL QUESTION UPLOAD: PARTIALLY READY**

Updated 22 November 2026. Functional local implementation is present. Production
approval is separate and has not been given. Required rendered Edge acceptance,
real HTTP acceptance and connected PostgreSQL 17 verification remain outstanding.
No production database, storage, credentials, deployment, Git commit/push or OTA
release was changed. The device repository is unchanged.

## Reused implementation and continuation scope

This continues the uncommitted Phase 2/3 tree on `phase1-db-verification`, based
on `6f68a0f`. Existing work was preserved. The main reused pieces are:

- `uploads.save_pack` and the existing published-set editor/version API;
- the canonical shared validator, pack schemas 1/2 and immutable content records;
- the existing PyMuPDF MCQ detector, now accepting extracted page text;
- private LocalStorageBackend/SupabaseStorageBackend object storage;
- account sessions, owned StudyProfiles, MobileUploadSession capability checks;
- SavedLibraryItem, LibrarySelection and authorized profile delivery operations;
- Phase 2 Explore/My Library, canonical Practice/device cards and profile routing.

The former desktop flow offered JSON/manual MCQs. Quick Add had a separate PDF
review interface and temporary session candidates. New desktop and QR screens
use one editor, extraction contract, draft service and publisher. Legacy endpoints
and published-set version management remain compatible. This phase does not add
institute submissions or change the device assessment format.

Continuation fixes include QR-scoped import listing/resume after refresh,
refreshed draft lists, durable device-visible import state, bounded multipart
proxy reads, image attachment limits/failure cleanup, resource loading/recovery,
spreadsheet workbook order/column checks, explicit answer evidence, and schema
readiness alignment. Build outputs can be isolated with QUESTRAA_NEXT_DIST_DIR;
generated `.next-*` directories are excluded from Git and ESLint.

## Architecture and persistence

Private originals are written successfully before a job reports saved. Each source
has a non-guessable flat storage key, actual format/MIME, byte count, SHA-256,
filename, order, role and retention state. No binary file is stored in PostgreSQL.
Source integrity is rechecked on extraction and authorized download.

Additive migration `20261122_01` follows `20261120_02` and creates exactly three
tables: `content_import_jobs`, `source_assets`, `learning_resources`, with queue,
owner/profile and source indexes; owner retry-key uniqueness; profile ownership
FK; publication/resource references; restrictive deletion semantics and state check.
No existing table or immutable content is rewritten. PostgreSQL migration enables
RLS, revokes PUBLIC/browser-role access and grants backend-role CRUD policies
when that existing role is present. Connected tests must verify these grants and
real restricted-role CRUD before rollout. Readiness expects the new revision.

`content_import_jobs.draft` is the editable candidate store, not an early
QuestionSet/ContentVersion. Candidate identity survives edits/reordering; copies
receive new IDs. Metadata includes title, subject, chapter, topic, difficulty,
exam context, language and student-entered source. Explicit subject aliases are
normalized for display; no official-paper provenance or concept graph is invented.
Source evidence and warnings remain available with each candidate.

One separately started worker processes the durable queue. A PostgreSQL advisory
lock (or local file lock) bounds separate workers to one extraction. A revision
CAS and lease prevent duplicate/stale activation. A crashed worker's lease is
reclaimable after 25 minutes. Extraction runs in a child process with a 120-second
timeout per file; POSIX adds CPU, address-space and output-size limits. OCR has a
20-second per-page timeout and a single-thread setting. File/order/count limits
also apply to aggregate multi-file results. Processing does not run on the Pi.

Cancellation invalidates the lease; late results cannot overwrite cancellation.
Failed extraction retains valid partial results for review. Retries are limited to
three and cannot overwrite saved corrections. Students can still correct manually
or save an ungraded source resource. Explicit maintenance deletes retained sources
only for cancelled, unpublished jobs older than seven days. Published resources
and assessments keep their originals. Uncancelled drafts do not auto-expire.
Best-effort object cleanup runs on failed persistence; unresolved private orphans
need an operator inventory/reconciliation procedure, not blind deletion.

## Formats and exact limitations

| Input | Implemented path | Limitations |
|---|---|---|
| Text PDF | PyMuPDF text pages, numbered questions, four-option MCQs, explicit keys, numeric/descriptive candidates, source pages | Complex columns/layouts, equations and diagrams require original-source review. Detection count is not a completeness claim. |
| Scanned PDF | Sparse pages rendered at 120 dpi and passed to configured Tesseract | Missing OCR reports OCR_UNAVAILABLE; OCR quality is not verified here against a real installed engine. 1–80 unlocked pages. |
| DOCX | Bounded ZIP/XML parsing of explicit text paragraphs and table cells in document order | Automatic list numbering is not reconstructed. Embedded images, equations and complex formatting remain in original DOCX; no claim of faithful conversion. |
| PNG/JPEG/WEBP | Actual still-image validation, ordered multi-image job, OCR adapter | Up to 16 megapixels; no animated images. Missing OCR leaves an actionable failed job with manual/resource fallback. |
| CSV | UTF-8, aliases, editable column mapping, row-specific warnings | At most 128 uniquely headed columns and 500 non-empty question rows. Invalid rows remain candidates rather than being dropped. |
| XLSX | Bounded archive/XML, workbook's first sheet, inline/shared strings, column references | One sheet only; formulas are blank, never evaluated or trusted from caches. External worksheet links rejected. |
| JSON | Canonical validator, stable candidate IDs and source metadata | Import review is bounded to 500 candidates. Media/solution references cannot be bundled by this importer; legacy JSON route remains available. |
| Manual | Durable shared editor, MCQ/numeric/descriptive types, duplicate/delete/reorder, explanation and classification | No timed autosave. Save draft is explicit. Image attachments currently belong to ungraded resources. |

No paid AI service is required or invoked. There is no AI-assisted extraction
adapter in this implementation. No answer is generated from question content.
Separate PDF/DOCX answer keys match explicit question numbers; conflicts,
duplicates and unmatched numbers require manual resolution. Broad legacy 'Key'
heuristics are not trusted as verified answers by the universal extractor.

Configure OCR on the **cloud worker**, using an existing trusted Tesseract binary
and installed English language data, through `QUESTRAA_TESSERACT` (absolute path).
The adapter invokes an argument array with `shell=False`, `-l eng --psm 3` and
timeouts. Non-English OCR, handwriting and faithful equation OCR are unsupported.
The configured adapter boundary and timeout behavior are tested with controlled
responses; that is not proof of real OCR recognition quality.

## Review, publication and Library behavior

Create or Import offers document, photo, spreadsheet, manual and JSON choices.
It shows actual upload progress, durable queued/processing states, candidate count,
warnings, ten-question pages and source downloads/image previews. Students can edit
text/options/keys/explanations/types/classification, add missed questions, duplicate,
delete and reorder. Editing a question clears its review confirmation. Per-question
feedback and the final canonical validator gate graded publication.

Draft saves use revision checks; failed saves preserve client corrections and show
an actionable persistent error. Saved drafts can be resumed through the account,
or through their original QR session while it is valid. Refresh controls recover
draft/resource list failures. Leaving unsaved work triggers a browser warning.

Graded publication requires every candidate's verified answer and explicit review.
It reuses QuestionSet -> QuestionPack -> ContentVersion and canonical SHA-256
storage; numeric questions use schema 2. Set identity is derived from the job so
retries cannot create a second set. Same-mode publication retries return the same
result; changing the saved mode conflicts. Existing pack versions/history remain
unchanged. Later immutable version edits use the existing published-set editor.

An assessment is saved privately in My Library. Adding it to a particular profile's
Practice and sending to a particular authorized Pi are separate actions. Ungraded
notes, descriptive questions, incomplete answer keys and attached images can be
saved as LearningResource snapshots with originals. They never receive a Pi-test
action. Image-dependent graded import/media bundling is not implemented.

QR authorization rechecks token expiry, cancellation and live account/device/profile
links on every request. Its import list exposes only jobs of that session, not the
account's other drafts. Device polling projects processing/review/failure states
from durable jobs. QR delivery uses existing exact-version/profile operations;
Ready on Pi still requires installed acknowledgement. Backend route-level tests
exercise Web start, exact downloaded hash, retry deduplication and acknowledgement.
Physical Raspberry Pi verification is not claimed.

## API, security and performance

See [full import API contract](UNIVERSAL_IMPORT_API.md). New routes cover create,
list/read, revision save, retry/cancel, publication, authorized asset downloads,
resource listing, image attachment, template download, QR Practice/delivery.
Both same-origin proxies preserve retry keys and download/security headers.
Mobile multipart forwarding now enforces its byte bound incrementally.

Safeguards include actual format/signature validation; no remote fetching; safe
filenames and storage keys; 20 MB combined upload limits; Office ZIP entry,
expansion/ratio/member bounds; traversal/symlink/macro-binary rejection; XML
DTD/entity rejection; bounded pages/pixels/candidates; owner/profile/session scope;
private response headers; bounded retry/new-import rate and worker concurrency.
Original files are not exposed by public storage URLs. Job views do not return
storage keys or service credentials. Parser exceptions yield safe student messages.

**Malware scanning is not implemented.** Archive/signature checks and parser
subprocesses are not a complete hostile-document sandbox. Deploy the worker with
OS/container resource limits and restricted network/filesystem privileges. Windows
has timeout/file limits but not the POSIX memory/CPU enforcement. A real external
OCR engine was not available for recognition-quality testing. Original-file and
private-orphan retention needs operational capacity planning.

The worker records duration_ms, candidate count, retry count, warnings/error code,
correction_count and final status. Aggregate success rates are derivable; no new
analytics dashboard or load-test claims are made. Processing is bounded, not a
guaranteed latency SLA. Listing is paginated and editor rendering uses ten questions
per page; draft JSON itself is fetched as one bounded payload. Representative small
fixtures exercise the child extraction path; production-size throughput is unmeasured.

## Verification evidence

Results below distinguish passing code checks from environment blockers. No skipped
or blocked test is counted as passed. Frontend fixture interception is UI acceptance,
not proof of server authorization or an end-to-end deployed system.

| Check | Actual result |
|---|---|
| Final selected backend parser/import/catalog/Phase 1 regressions and revision graph | **100 passed, 1 failed, 4 skipped**, 142.89 seconds. The failure is the HTTP prerequisite below; the skips require disposable PostgreSQL. |
| Additional readiness/domain/permissions check | **3 passed, 3 skipped**. Passes cover readiness logic with a controlled PostgreSQL connection and SQLite readiness/domain preservation; connected PG readiness/domain/runtime-role tests skipped without a disposable server. |
| Frontend unit/regression/proxy tests | **57 passed**, zero failed/skipped. Includes interrupted retry-key reuse, draft failure preservation, explicit review, duplicates/reorder, ungraded resources, QR resume scope and streaming multipart byte limit. |
| TypeScript | `npm run typecheck` passed. |
| ESLint | `npm run lint` passed, no warnings after excluding generated isolated build output. |
| Ruff | `python -m ruff check backend shared schemas tests` passed. |
| Full production build | **Passed** with Webpack, a new isolated output directory and one build worker. Compile, TypeScript, static generation and build traces all completed. Earlier parallel builds intermittently failed with Windows mkdir EPERM, including in a fresh directory. Default Turbopack build is not claimed. |
| Edge browser workflow | **Blocked at launch**, `CoCreateInstance ... 80070005` and named-pipe closure. No rendered responsive/axe/touch/overflow/interaction pass is claimed. |
| Real HTTP import/review/publication | **Failed prerequisite**: a five-second child-process probe of Python `asyncio.run(asyncio.sleep(0))` timed out before application HTTP assertions. This remains a failed required test, not a waived pass. |
| PostgreSQL 17 / restricted-runtime RLS | Not executed here. Neither Docker nor PostgreSQL command-line tools were available on PATH; no production fallback was used. |
| Physical Pi / real OCR | Not executed. Route-level Pi pack/hash/acknowledgement tests passed in disposable SQLite fixtures; OCR adapters were controlled in tests. |

The parser fixtures cover text/scanned/corrupt PDFs, DOCX text, PNG/JPEG/WEBP,
CSV aliases and invalid rows, XLSX inline text/workbook order/external-sheet denial,
JSON compatibility, missing/conflicting/duplicate/unmatched keys, numeric/descriptive
questions, unsafe names and archives. Lifecycle tests cover saved source integrity,
restarted/expired workers, cancellation winning over stale results, source failure,
cross-account/profile isolation, revision conflicts, partial extraction, immutable
publication and cleanup exclusions. The additive SQLite migration test upgrades
through Phase 1, retains prior attempt/response evidence, runs Alembic metadata
drift checks and verifies the disposable downgrade. Broader Phase 1 domain tests
preserve the 21-table snapshot on SQLite; connected equivalents remain mandatory.

Commands actually run (cloud root unless noted):

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_universal_imports.py backend/tests/test_library_catalog.py backend/tests/test_pdf_parser.py backend/tests/test_database_stabilization.py backend/tests/test_phase1_verification_runner.py backend/tests/test_migration_repair.py::test_revision_graph_and_readiness_agree -q
.\.venv\Scripts\python.exe -m pytest backend/tests/test_universal_imports.py::test_postgres_readiness_requires_import_schema backend/tests/test_phase1_verification.py::test_phase1_readiness_database_transition backend/tests/test_phase1_verification.py::test_phase1_complete_domain_preservation backend/tests/test_workflow_permissions.py -q
.\.venv\Scripts\python.exe -m ruff check backend shared schemas tests
git diff --check
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run lint
```

Successful build, from `web` (use a new output directory per independent check):

```powershell
$env:QUESTRAA_NEXT_DIST_DIR = '.next-phase3-serial-75560209'
$env:CIRCLE_NODE_TOTAL = '2' # Installed Next.js uses one build worker for this value.
npm run build -- --webpack
Remove-Item Env:QUESTRAA_NEXT_DIST_DIR
Remove-Item Env:CIRCLE_NODE_TOTAL
```

The verification wrapper restored generated TypeScript configuration/declarations
after that isolated build. These environment variables did not change production.

Browser command attempted from `web`: `node tests/universal-import.browser.mjs`.
For rerun with a functioning local server, set
`IMPORT_TEST_URL=http://127.0.0.1:3103`. The script uses msedge and local fixture
API interception at 1440/1024/390px. Run `library-phase2.browser.mjs` separately for
the inherited Library UI. A passing script is required; syntax alone is insufficient.

## Safe verification and rollout sequence

All work in this session was local. Before a production decision:

1. Review the full Phase 2/3 diff and Phase 1 rollout requirements. Run the existing
   guarded PostgreSQL 17 workflow against this exact tree. It must run the new tests
   as mandatory, plus restricted-runtime CRUD/RLS, migrations, history preservation
   and HTTP/security suites. Its discovery already includes new test files.
2. Run Edge acceptance at 1440/1024/390px, including axe, keyboard/touch, no overflow,
   no unhandled errors and desktop/QR draft/resource/publication/Practice workflows.
   Existing Phase 2 browser acceptance remains required too.
3. Rehearse migration `20261120_02` -> `20261122_01` on an authorized disposable
   PostgreSQL 17 copy. Confirm preserved existing rows, schema drift checks, backend
   role policies and browser-role denial. Retain backups and a restore rehearsal.
4. Verify the private storage bucket and worker service configuration, without
   exposing storage credentials. Test a real configured OCR binary on known scans;
   otherwise explicitly leave scans/photos unsupported with the documented fallback.
5. Obtain separate deployment/production migration authorization. Apply the reviewed
   additive migration before starting new application/worker processes. Check /health
   and /ready, then run one private test import and verify its exact Practice/Pi hash.
   Do not send every import to every device.

For local manual workflow only, start from the cloud repository in a fresh shell:

```powershell
$env:DATABASE_URL = 'sqlite:///C:/folder/mainfolder/startup-cloud/tmp/import-acceptance.db'
$env:CONTENT_STORAGE_PATH = 'C:/folder/mainfolder/startup-cloud/tmp/import-acceptance-content'
$env:STORAGE_BACKEND = 'local'
$env:ENVIRONMENT = 'development'
$env:PUBLIC_FRONTEND_URL = 'http://localhost:3103'
$env:WEB_ORIGIN = 'http://localhost:3103'
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8103
```

Create the local `tmp` directory before the migration if it does not exist. Set the same DATABASE_URL/storage variables in a second terminal, then run
`.\.venv\Scripts\python.exe -m backend.tools.import_worker`.
In `web`, set `API_URL=http://127.0.0.1:8103` and matching WEB_ORIGIN, then run
`npm run dev -- --port 3103`. Use fresh local accounts/profiles and linked-device
fixtures; do not reuse production credentials. Local SQLite is not PG readiness proof.

Student walkthrough:

1. Sign in, select a profile, open My Library -> Create or Import.
2. Import the sample CSV or a text PDF/DOCX with numbered MCQs. Wait for review.
3. Correct a missing answer/explanation, duplicate/reorder/delete a question,
   confirm review, save draft, reload and resume it.
4. Publish a private question set; confirm one My Library entry. Add to Practice,
   start browser practice, submit and inspect history without changing old results.
5. Explicitly send the compatible pack to one active linked Pi; inspect queued
   through acknowledged installed states and compare version/hash.
6. Import descriptive notes or an OCR-unavailable image. Confirm the message,
   manually correct or save as resource; open it from Learning resources and
   confirm there is no graded Pi action.
7. Refresh a valid Quick Add link, resume only its own imports, then verify expiry,
   revoked links, retries, cancellation and no duplicate publication/delivery.

## Rollback

Stop new imports and drain/stop the worker before application rollback. Keep all
three additive tables, private source objects and published packs while reviewing
the failure. An older application can ignore the new tables but its /ready revision
check must remain compatible with the retained schema; blindly restoring the old
hard-coded Phase 1 check causes readiness failure. Use a reviewed compatibility
build that disables the importer while retaining schema readiness support.

Do not downgrade production tables after students have created imports/resources;
the migration's downgrade drops those tables and is only exercised on disposable
fixtures. Do not remove published versions, attempt/history rows, selections or
pending delivery operations. Restore storage/database together only through an
approved recovery procedure; source cleanup must exclude referenced originals.

## Modified files

Phase 3 files (new and modified, including continued existing Phase 3 edits):

```text
.gitignore
backend/alembic/versions/20261122_01_universal_imports.py
backend/app/api/routes/health.py
backend/app/api/routes/imports.py
backend/app/api/routes/mobile_upload.py
backend/app/db/models.py
backend/app/main.py
backend/app/services/document_import.py
backend/app/services/import_jobs.py
backend/app/services/pdf_parser.py
backend/requirements.lock
backend/requirements.txt
backend/tests/test_phase1_verification.py
backend/tests/test_universal_imports.py
backend/tests/test_workflow_permissions.py
backend/tools/import_extract.py
backend/tools/import_worker.py
docs/PACK_FORMAT.md
docs/QR_MOBILE_UPLOAD_ARCHITECTURE.md
docs/STUDENT_LIBRARY_CONTRACT.md
docs/UNIVERSAL_IMPORT_API.md
docs/UNIVERSAL_UPLOAD_IMPLEMENTATION_REPORT.md
web/app/api/mobile-upload/[...path]/route.ts
web/app/api/student/[...path]/route.ts
web/app/quick-add/[token]/page.tsx
web/components/content-importer.module.css
web/components/content-importer.tsx
web/components/library-resources.tsx
web/components/student-library.tsx
web/components/student-uploads.tsx
web/eslint.config.mjs
web/next.config.ts
web/tests/import-proxy.test.mjs
web/tests/universal-import.browser.mjs
web/tests/universal-import.test.mjs
```

Other inherited Phase 2 edits remain in the working tree and are listed in
LIBRARY_RESTRUCTURING_REPORT.md. Device files and GitHub workflows were not changed.
Phase 1 test updates retain preservation/security requirements, account for the new
schema revision and separately assert the new tables' RLS/CRUD behavior.
