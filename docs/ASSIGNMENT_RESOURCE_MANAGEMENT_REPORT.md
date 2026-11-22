# Questraa Phase 4 — Assignment and learning-resource management

**PHASE 4 — ASSIGNMENT & RESOURCE MANAGEMENT: PARTIALLY READY**

22 November 2026. Functional local workflows are implemented. Production rollout
is not authorized or accepted. The existing Phase 1–3 verification gaps remain;
this report does not promote earlier results to acceptance of the current tree.
No production database/storage/credentials, Git commit/push, deployment, device
application, display setting or OTA release was changed.

## 1. Reused functionality and audit findings

The working checkout remains `phase1-db-verification` based on `6f68a0f`, with the
pre-existing Phase 2/3 uncommitted changes retained. Read applicable workspace,
repository and web instructions and the database, Library, universal-upload and
institute contracts/reports. Inspected the actual models, routes, services, shared
validator, private storage, upload editor, Library/Practice, institute portal and
relevant tests. The Pi checkout remains unchanged.

Existing sources of truth are retained:

| Existing entity/service | Responsibility retained |
|---|---|
| StudentAccount / StudyProfile | Account ownership and optional learning identities |
| SourceAsset / storage backends | One private file registry, exact bytes and SHA-256 |
| ContentImportJob / document_import | Durable extraction, review and canonical publication |
| LearningResource | Student-facing ungraded resource, separate from its file assets |
| QuestionSet / QuestionPack / ContentVersion | Existing immutable graded assessment artifacts |
| SavedLibraryItem / LibrarySelection | Account saves and profile Practice eligibility |
| Institute / memberships / groups | Existing staff scope, consent and recipient snapshots |
| InstituteAssignment / AssignmentRecipient | Existing institute assignment identity and delivery scope |
| PracticeSession / Attempt / AttemptResponse | Existing draft assessment and scored evidence, unchanged |
| ProfileContentDelivery / institute content routes | Existing exact-version Pi delivery and acknowledgement |

Before Phase 4, resources were snapshots bound to a single import job/profile,
without metadata editing, collections, archive/restore or general file management.
SourceAsset required a student import job, preventing reuse for teacher files.
InstituteAssignment required a QuestionPack. Institute results represented scored
attempts, not file/written submissions. There was no personal-task or submission
revision/review store. Those gaps are addressed by extending the existing models.

## 2. Three distinct content types

`schemas/learning-content.json` defines the shared backend/frontend vocabulary:

| Type | Representation | Grading and Pi behavior |
|---|---|---|
| practice_assessment | Existing versioned question packs | Existing canonical scoring / Web / authorized Pi delivery |
| learning_resource | LearningResource plus references to SourceAsset | Ungraded; never advertised as a Pi assessment |
| assignment | InstituteAssignment with an explicit assignment_type | Online assessments retain existing scoring; file/text/resource tasks use separate submissions and teacher feedback |

Types: `online_assessment`, `file_submission`, `written_response`, `resource_task`.
An online assessment must reference a pack; other assignment types must not.
File/text submission evidence is never inserted into Attempt or auto-scored.
No LLM grading, new authentication, messaging, calendar or notification system was added.

## 3. Student resources and organization

My Library -> My Resources supports direct private file upload or written notes,
view/download, title/description/classification editing, profile organization,
collections, archive and restore. Resource cards have one Open action. Filters and
pagination run server-side: title search, exact subject, resource type, active/archive,
collection, current profile or all owned resources; newest first.

One resource can link to several owned StudyProfiles using ResourceProfile. A
SourceAsset can be referenced by several resources or submitted revisions without
copying its bytes. General resources may have no profile. File IDs never authorize
access by themselves. Source assets and student-facing records remain distinct.

Metadata includes title, description, resource type, exam, subject, chapter, topic,
language and tags (a student-entered string). File identity, original filename,
MIME, byte size and upload time come from SourceAsset; processing/visibility are
reported separately. Metadata edits do not alter published pack metadata.

Formats: existing bounded PDF/DOCX/PNG/JPEG/WEBP/CSV/XLSX/canonical JSON validation,
plus UTF-8 TXT/MD as plain text. Direct resource upload stores the document without
requiring OCR, answer keys or a marking scheme. PDFs must be readable, unlocked
and 1–80 pages. Resource attachments permit 20 references and 20 MB total; a single
upload is at most 20 MB. Teacher assignment/submission attachments permit at most
10 files and 20 MB total. Existing Phase 3 extraction limitations remain documented.

Downloads are authenticated, reference-scoped, SHA-256 checked, no-store and
nosniff. Safe preview types load only on demand in a sandboxed frame; Office and
spreadsheet files download rather than executing in the page. Text renders as text.
Rendered preview compatibility has not been accepted because Edge launch is blocked.

Existing extracted resource questions can create a new durable import review draft.
Review flags are cleared, metadata is copied conservatively, and the existing
canonical publisher is reused. The original resource stays available. No automatic
publication or device send occurs. A resource with no extracted candidates directs
the student to Create or Import with the original document. Image-dependent graded
media bundling remains a Phase 3 limitation.

Uploads retry by an owner-scoped stable key; different bytes/name with the same key
conflict. Resource creation can use a stable request_key and deterministic owner-
scoped identity, preventing a lost response from creating a second resource. Resource
and task edits use optimistic revisions. Unsaved edits and failures remain visible.

## 4. Personal study tasks

Institute -> Assignments -> My Tasks is a personal, profile-scoped workspace. Tasks
support title, description, related owned resource or authorized question set,
optional due date, low/normal/high priority, not_started/in_progress/completed/
archived status, revision and authoritative completion time. Completed tasks can
be archived without losing completion time. No teacher, group or recipient record
is created for a personal task. Ordinary teachers cannot list these tasks.

## 5. Institute assignment changes

The existing assignment-creation endpoint now accepts explicit type, optional
teacher-owned file attachments, subject, availability, due date, late-acceptance
policy, optional maximum review score, and immediate publication or a draft.
Teachers can publish a saved draft and reuse their own teaching file assets.
Recipient/group expansion continues to snapshot and deduplicate active consenting
members, with the existing maximum 1000 recipients and institute ownership checks.

The teaching portal uses a paginated assignment manager with recipient submission
counts and a joined review queue. Online quizzes link to the existing Results
workflow. Non-assessment work opens file/text evidence and feedback.

For online assessments, the exact published pack and informational due-date behavior
are preserved. File/text/resource tasks enforce availability and an explicit late
policy at submit time. Closed late submissions return a persistent error; accepted
late work records a server-generated late flag and timestamp. Client clocks do not
determine submission time.

## 6. Submission lifecycle and immutable history

AssignmentSubmission is one durable identity per assignment/profile, owned by the
student account and tied to its recipient membership. An editable draft contains
text and references to owned files/resources. A teacher cannot read an unsubmitted
draft body or its draft-only files through the review API.

| Action | Preconditions | Result |
|---|---|---|
| Save draft | Active recipient, available non-assessment assignment; draft or returned state | Revision-checked private draft |
| Submit first work | Valid latest draft, required text/files, allowed deadline | submitted or late; immutable revision 1 |
| Begin review | Latest submitted revision and current authorized staff scope | under_review feedback entry |
| Mark reviewed | Latest submitted revision; optional score only within configured maximum | reviewed feedback entry |
| Request revision | Latest submitted revision and non-empty instructions | returned; prior revision stays unchanged |
| Save correction | returned and active original enrollment | Updated private draft; prior evidence retained |
| Resubmit | Valid corrected draft, allowed deadline | resubmitted; a new immutable revision and late flag |
| Change feedback | Current latest revision, work not returned to the student | Appended feedback; previous notes preserved |

Submitted revisions retain parent identity, revision number, text, file references,
explicit resource-content snapshots, server timestamp, late indicator, content hash
and request identity, plus their immutable submitted/late/resubmitted creation state.
Student/profile/assignment ownership is retained by the
immutable revision's parent submission and restrictive FKs. File reference rows and
feedback are append-only too. SQLite/PostgreSQL triggers reject UPDATE/DELETE of
submitted revisions, revision-file links and feedback, including no-op updates.
The PostgreSQL runtime role receives only SELECT/INSERT for those evidence tables.
Additional triggers forbid submission-identity and original source-file metadata
reassignment while allowing lifecycle/draft/retention-state updates.

Retrying submit/review with its stable request key returns the existing result;
key/content conflicts fail, and no second revision is created. Revisions are
paginated, default ten and maximum fifty, with Load older submissions. Draft
changes require saving explicitly; there is no claim of timed autosave or local
browser persistence after closing an unsaved page.

## 7. Teacher feedback and privacy

Reviewers see the assignment, student display/profile name, status, authoritative
submission timestamp, late indicator, submitted files, text, shared resource
snapshots and historical feedback. A score is optional and unavailable unless the
assignment has a configured positive maximum. This is a simple maximum-score
configuration, not a criterion-based rubric editor. The assessment scoring engine
does not consume teacher scores or comments.

Choosing an existing private resource explicitly snapshots only that resource's
content and files into the submitted revision. Teachers cannot follow its identity
into the student's Library or browse unrelated assets. Download authorization
joins the exact submission's revision-file references. Referenced originals remain
retained even if the resource is later renamed/archived.

Every teacher read/write/download rechecks active staff and institute scope and
the assignment's current consenting recipient enrollment. Withdrawal/revocation
stops new student actions and teacher access. Re-enrollment does not reactivate old
recipient snapshots (created_at must follow the new joined_at). Student-owned
historical submission reads/downloads remain available, including after withdrawal.
No historical evidence is deleted or relabeled as personal practice.

## 8. Database migration

The actual starting Alembic head was `20261122_01`; the derived next revision is
`20261122_02_assignment_resources.py`, with down_revision `20261122_01`. There is
one migration head. Pending Phase 1 and Phase 3 migration files were preserved.

Extended tables:

- InstituteAssignment: nullable pack_id constrained by explicit assignment_type,
  accept_late, optional max_score and subject. Existing rows default to online
  assessment with their original pack, dates and data retained.
- LearningResource: nullable import/profile association, editable metadata, type,
  archival status, revision and update time. Existing imported resource data remains.
- SourceAsset: optional import job and exactly one student/staff owner, stable upload
  retry identity and owner-scoped uniqueness. No second object registry is created.

Ten new relationship/workflow tables are justified by distinct retained semantics:
resource_assets, resource_profiles, resource_collections, resource_collection_items,
personal_study_tasks, assignment_attachments, assignment_submissions,
assignment_submission_revisions, assignment_submission_assets, assignment_feedback.
They include UUID/composite primary keys, restrictive FKs, ownership/recipient
constraints, uniqueness, status checks and listing/reference indexes.

New PostgreSQL tables enable RLS and revoke PUBLIC/anon/authenticated access.
Backend policies are installed when the existing runtime role is present; immutable
tables are read/append only. Existing table grants/policies/triggers are preserved.
Readiness requires `20261122_02`; Phase 1 readiness tests retain the earlier revision
transitions and now require the latest schema. Security snapshot tests explicitly
separate additive columns/tables from unchanged old authorizations, then assert
the new grants and policies. Existing evidence assertions were not waived.

SQLite migration verification rehearses upgrade, Alembic drift checks, empty-schema
downgrade, repeat upgrade, 21-table preservation and immutable submitted evidence.
Connected PostgreSQL equivalents remain required. Schema rollback refuses retained
Phase 4 records/files/settings before dropping anything.

## 9. Storage safeguards and performance

Reuses private storage, safe filename/signature checks, archive bounds and
non-guessable keys. Uploads stream in bounded chunks. Both browser proxies preserve
retry identities and private download headers. A new-file limit of 100 files per
owner/hour applies; reuse/retries do not consume new file records. Import limits
remain independent. No binary source files are stored in relational rows.

Cancelled import cleanup now checks resource, assignment attachment and submitted
revision references before deleting a source. Archive/uncollect/remove-reference
actions do not delete shared file bytes. Standalone failed/unreferenced uploads
remain private and may require operator inventory; this phase does not add an
automatic orphan sweeper that could delete submitted work.

**Malware scanning is not implemented.** Signature/archive checks and sandboxed
previews are not virus scanning. Existing OCR/parser worker restrictions still
apply; direct resources do not invoke OCR or execute documents.

Listings and review queues are server-paginated. Resource cards select metadata
and candidate counts, not file bytes or full note/question drafts. Teacher queues
join recipient/status/latest timestamp/student name and defer private draft JSON;
counts are grouped in SQL for the current assignment page. Student overview counts
are SQL aggregates, not fabricated frontend totals. Revision file/feedback queries
are batched for the loaded revision page. No new infrastructure was introduced.

Limitations: legacy institute membership/group/content and legacy assessment-results
endpoints retain their existing list behavior; this phase's new work/resource/
submission lists are bounded. Extremely long feedback journals may need separate
feedback pagination beyond the paginated submission revisions. Production-scale
throughput, latency and actual browser preview behavior are not claimed.
Assignments are configured at creation; saved drafts can be published, but editing
issued instructions/recipient snapshots is not introduced in this phase. Use a new
assignment for changed requirements. Tags are simple text, not a separate taxonomy.

## 10. Frontend and API changes

Student Institute retains consent/membership controls and embeds one assignment
workspace: Institute Assignments, My Tasks, Submissions & Feedback. Cards show type,
scope, subject, deadline and state. Details provide instructions/materials and only
type-appropriate actions. Submitted evidence remains visible through history.
File drop/select, progress, explicit draft save, retry, review-before-submit and
persistent feedback are wired to real APIs. The teaching portal retains assessment
Results/Analytics and adds typed assignment management/review. Assessment analytics
exclude file tasks from automatic-scoring metrics.

Shared styles use calm cards, responsive grids, 48px controls, focus indicators,
labelled native inputs, loading/error/empty states and explicit private-file links.
No new primary navigation competing with Library/Practice was added. Edge/axe
rendered acceptance is required and has not passed in this environment.

See [current API contract](ASSIGNMENT_RESOURCE_API.md) for exact routes and bodies.
Existing Phase 3 profile-resource listing delegates to the canonical resource query.
Existing upload/Practice/Pi and MCQ assignment routes keep their responsibilities.

## 11. Raspberry Pi compatibility

No device files changed. Institute content/recipient queries explicitly include only
online_assessment assignments with exact pinned packs. PDFs, notes, written work
and file submissions cannot appear as device assessments. Tests compare exact Pi
download bytes/hash and start the existing assignment-aware Web runner. Physical
Pi, hosted synchronization and new offline file-submission support are not claimed.

## 12. Verification evidence

| Check | Actual result |
|---|---|
| Broad targeted backend regressions | **122 passed, 2 failed, 8 skipped**, 246.72 seconds. Failures are the two HTTP initialization prerequisites below; skips are connected PostgreSQL cases without a usable test connection. |
| Final migration/evidence guard checks | **3 passed, 1 PostgreSQL case skipped**, 12.07 seconds. Covers final immutable identity/file guards, revision state, draft -> submit -> return -> resubmit, Alembic drift and Phase 3 additive migration compatibility. A separate explicit file-owner guard check also passed. These are focused reruns, not additional disjoint full-suite totals. |
| Frontend unit/regressions | **66 passed**, no failed/skipped tests; resource organization, retries, private draft preservation, assessment runner routing, teacher feedback, tasks, on-demand submitted previews and existing Phase 2/3 flows. |
| TypeScript / ESLint / Ruff | Passed. Python compilation and git diff --check also passed. |
| Production frontend build | **Failed/blocked** by Windows EPERM mkdir under fresh isolated build outputs, including types/app/api/admin and types/app/quick-add. Two Webpack attempts with one build worker were made. No Phase 4 build pass is claimed. |
| Rendered Edge / axe / responsive acceptance | **Blocked at launch**: CoCreateInstance of Elevator failed, hr=80070005, then named-pipe closure. No rendered layout, touch, keyboard, overflow or axe pass is claimed. The executable fixture workflow has a passing syntax check only. |
| HTTP tests | `test_real_http_resource_and_submission_boundary` and inherited `test_http_upload_review_publish_and_cross_account` fail before application assertions: a five-second child probe of asyncio.run(asyncio.sleep(0)) times out. They remain failed required cases. |
| Disposable PostgreSQL 17 | Found installed PostgreSQL 17.11 outside PATH. A new random data directory initialized and pg_ctl reported ready on 127.0.0.1:55484. Both psql and SQLAlchemy/psycopg connections failed with Permission denied **10013**. A final pg_ctl status reports no server running. Existing databases/data directories were not touched. No connected test was promoted to passed. |
| Pi compatibility | Route/service fixture tests passed for exact pinned Web start and Pi catalog/download bytes. No device application or physical Pi change/test was performed. |

The broad suite includes owner/profile/resource isolation, collections/archive,
explicit sharing snapshots, required text/files, rubric-free score denial, late
policy, idempotency, return/resubmit preservation, withdrawal/re-enrollment scope,
storage integrity, reference-safe cleanup, query-count bounds and Phase 1–3
regressions. The migration fixture also verifies a preserved 21-table snapshot,
empty-schema rollback, repeat upgrade, canonical drift checks and database-enforced
immutability. Connected permission/HTTP tests and rendered UI remain acceptance
requirements, not optional successes.

Commands executed from the cloud root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_assignment_resources.py backend/tests/test_assignment_resource_migration.py backend/tests/test_universal_imports.py backend/tests/test_library_catalog.py backend/tests/test_pdf_parser.py backend/tests/test_database_stabilization.py backend/tests/test_phase1_verification_runner.py backend/tests/test_phase1_verification.py::test_phase1_complete_domain_preservation backend/tests/test_phase1_verification.py::test_phase1_readiness_database_transition backend/tests/test_workflow_permissions.py backend/tests/test_migration_repair.py::test_revision_graph_and_readiness_agree -q
.\.venv\Scripts\python.exe -m pytest backend/tests/test_assignment_resources.py::test_file_submission_revision_feedback_and_resubmission backend/tests/test_assignment_resource_migration.py backend/tests/test_universal_imports.py::test_additive_migration_retains_prior_rows -q
.\.venv\Scripts\python.exe -m ruff check backend shared schemas tests
.\.venv\Scripts\python.exe -m py_compile backend/app/api/routes/learning.py backend/app/services/assignment_work.py backend/app/services/learning_resources.py
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini heads
git diff --check
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run lint
```

Build attempts used fresh directories and restored generated TypeScript files:

```powershell
Set-Location web
$env:QUESTRAA_NEXT_DIST_DIR = '.next-phase4-final-76899bbb'
$env:CIRCLE_NODE_TOTAL = '2'
npm run build -- --webpack
Remove-Item Env:QUESTRAA_NEXT_DIST_DIR
Remove-Item Env:CIRCLE_NODE_TOTAL
```

The installed Next.js maps CIRCLE_NODE_TOTAL=2 to one build worker. The default
configuration and production environment were not changed. Use another fresh
dedicated output directory for an independent rerun.

Browser command attempted from web, with a local server started successfully at
127.0.0.1:3104 and stopped after the failed browser launch:

```powershell
$env:LEARNING_TEST_URL = 'http://127.0.0.1:3104'
node --check tests/assignment-resources.browser.mjs
node tests/assignment-resources.browser.mjs
```

That script covers 1440/1024/390px resource creation/archive, draft save/resume,
lost-submit-response retry identity, teacher return, student feedback/resubmission,
retained earlier revisions, axe, touch targets, errors and overflow. Fixture API
interception tests UI behavior; it does not replace backend authorization tests.

PostgreSQL client failure was reproduced using installed native clients and an
explicit loopback-only disposable connection, never production settings:

```powershell
& 'C:\Program Files\PostgreSQL\17\bin\pg_isready.exe' -h 127.0.0.1 -p 55484 -U phase4_ci -d postgres -t 3
& 'C:\Program Files\PostgreSQL\17\bin\psql.exe' 'postgresql://phase4_ci@127.0.0.1:55484/postgres?connect_timeout=3' -X -v ON_ERROR_STOP=1 -c 'SELECT current_database(), current_user, version();'
```

The isolated cluster was under output/phase4-pg-9c40fc80; no existing pgdata was
reused or reset. A successful startup log is not a connected test pass. A permitted
Linux/CI or unrestricted local test environment is still required for the guarded
PostgreSQL/HTTP verification. No commit/push was made to trigger remote checks.

## 13. Files changed in Phase 4

```text
backend/alembic/versions/20261122_02_assignment_resources.py
backend/app/api/routes/health.py
backend/app/api/routes/imports.py
backend/app/api/routes/institutes.py
backend/app/api/routes/learning.py
backend/app/db/models.py
backend/app/main.py
backend/app/services/assignment_work.py
backend/app/services/import_jobs.py
backend/app/services/institute_analytics.py
backend/app/services/institutes.py
backend/app/services/learning_resources.py
backend/tests/test_assignment_resource_migration.py
backend/tests/test_assignment_resources.py
backend/tests/test_phase1_verification.py
backend/tests/test_universal_imports.py
backend/tests/test_workflow_permissions.py
schemas/learning-content.json
web/app/api/admin/[...path]/route.ts
web/components/institute-portal.tsx
web/components/learning-workspace.module.css
web/components/library-resources.tsx
web/components/personal-study-tasks.tsx
web/components/student-assignments.tsx
web/components/student-institutes.tsx
web/components/submission-evidence.tsx
web/components/teacher-assignment-manager.tsx
web/lib/learning.ts
web/tests/assignment-resources.browser.mjs
web/tests/assignment-resources.test.mjs
web/tests/institutes.test.mjs
web/tests/proxy.test.mjs
docs/ASSIGNMENT_RESOURCE_API.md
docs/ASSIGNMENT_RESOURCE_MANAGEMENT_REPORT.md
docs/INSTITUTE_ASSIGNMENT_CONTRACT.md
docs/PRODUCT_STATE_CONTRACT.md
docs/STUDENT_LIBRARY_CONTRACT.md
docs/UNIVERSAL_IMPORT_API.md
```

Other dirty/untracked files belong to the preserved Phase 2/3 working tree. Generated
Next.js TypeScript declarations/configuration are restored; build caches are ignored.
No GitHub workflow was changed. Its existing mandatory-file discovery includes the
new backend tests and must not silently skip them during connected verification.

## 14. Production prerequisites and safe local walkthrough

1. Review the combined Phase 1–4 diff and existing rollout requirements. Require
   the exact-tree guarded PostgreSQL 17/HTTP/security gate, restricted-runtime
   permissions, historical evidence and schema-drift checks with no required skips.
2. Obtain a full current production build and rendered Edge acceptance at
   1440/1024/390px, including axe, keyboard/touch, errors and viewport overflow.
3. Rehearse `20261122_01` -> `20261122_02` on an authorized disposable PostgreSQL
   copy, with backups/restore and current source-reference inventory. Verify new
   role grants and immutable evidence triggers. Never point destructive fixtures
   at Supabase or the production DATABASE_URL.
4. Review private storage retention/capacity and supported preview behavior.
   Run the resource -> draft -> submit -> review -> return -> resubmit path using
   separate real student/teacher sessions and another unrelated account/institute.
5. Obtain separate authorization before production migration/deployment. Migrate
   before new application processes; check /health and /ready. Keep the Pi application
   unchanged. No production migration command was run as part of this task.

Local walkthrough using a fresh disposable database/storage and the usual local
backend/web startup:

- My Library -> My Resources: upload a PDF/TXT, add notes, rename/classify, organize
  under two owned profiles, add/remove a collection, archive/restore, preview/download.
- For a Phase 3 resource with extracted questions: Review questions for Practice,
  correct keys and explicitly verify candidates; publish through the existing importer.
- Teaching -> Assignments: create File Submission with consenting students/a group,
  attach own materials, availability/deadline/late policy and optional max score;
  save a draft and publish it.
- Student Institute -> Assignments: open work, upload completed files/write response,
  explicitly save, reload/resume and submit. Retry with the same key after a lost
  response; verify one submitted revision.
- Teacher: open recipient queue, read only submitted work, request a revision;
  student reads feedback, corrects and resubmits. Both revisions and feedback remain.
- Student My Tasks: create, update, complete and archive a personal task. Confirm
  another account/profile cannot mutate it and teachers cannot list it.
- Withdraw/revoke membership: new work and staff reads stop; student history remains.
  Confirm existing MCQ Web/Pi assignments, Practice/history and document imports still work.

## 15. Rollback

Disable new work and stop the worker before any rollback decision. Retain new
tables, original files, submitted revisions, feedback and published packs. A reviewed
compatibility application can hide the new UI while keeping schema/readiness support.
Restoring the old hard-coded readiness revision against the new database would
incorrectly fail /ready.

The migration permits an empty Phase 4 downgrade only; it refuses retained Phase 4
rows, standalone file/resource records or assignment settings before destructive
DDL. Do not force it past the guard or delete evidence to make downgrade succeed.
Production rollback after student use should retain additive schema and files,
not remove submissions, rewrite attempt scores or purge shared sources. Restore
database and private storage together only through an approved recovery procedure.
