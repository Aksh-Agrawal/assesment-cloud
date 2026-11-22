# Universal content import contract

Local implementation, 22 November 2026. Requires migration `20261122_01`.

The account base is `/api/v1/student/profiles/{profile_id}/imports`.
The QR base is `/api/v1/mobile-upload/{token}/imports`. Browser proxies use
`/api/student/...` and `/api/mobile-upload/...` respectively.

| Method and suffix | Behavior |
|---|---|
| POST base | Multipart `files`, optional `answer_keys`, optional JSON `mapping`; required `Idempotency-Key` header. Empty files create a manual draft. Returns 201 and the durable job. |
| GET base | Paginated summaries, `offset=0`, `limit=20`, maximum 50. QR results contain only the current session's jobs. |
| GET `/{job_id}` | Authorized review draft, revision, processing status, warnings, validation errors and private asset identities. |
| PUT `/{job_id}` | `{revision, draft}`; optimistic concurrency, 409 on stale revision. No publication. |
| POST `/{job_id}/retry` | `{revision, mapping?}`; at most three retries, only before saved corrections. |
| POST `/{job_id}/cancel` | Cancels unpublished work; stale extraction results cannot replace the cancelled state. |
| POST `/{job_id}/publish` | `{revision, mode: "assessment" \| "resource"}`. Repeated publication returns the existing result; a different mode conflicts. |
| GET `/{job_id}/assets/{asset_id}` | Authorized, hash-verified source bytes; no-store, nosniff and sandbox response headers. |
| POST `/{job_id}/questions/{question_id}/image` | Multipart `file`; still image up to 5 MB, max ten per question and twenty assets total, within the 20 MB job limit. Images currently make graded publication unavailable. |

Additional account routes: `GET /api/v1/student/import-template.csv` and
`GET /api/v1/student/profiles/{profile_id}/resources` (same pagination limits).
QR-only POST `/{job_id}/practice` adds a validated result to the session's profile;
POST `/{job_id}/deliver` queues that result for the original live linked Pi.
Neither route accepts arbitrary account, profile, set or device identities.

The normal account Library/Practice endpoints remain the desktop selection and
delivery APIs. Device acknowledgement, not a successful upload, establishes Ready
on Pi. Existing device session polling reports the latest durable QR import state.

## Draft and state rules

A draft contains `metadata`, `questions`, optional `source_text` (100,000 chars)
and spreadsheet `headers`. Metadata includes title, subject, chapter, exam context,
language, source and optional marking. Each candidate has a stable ID, position,
question type (`mcq`, `numeric`, `descriptive`), text, options, proposed answer,
explanation, subject/chapter/topic/difficulty, source evidence, warning list,
review flag and optional resource media IDs.

The backend bounds each draft to 500 candidates and 4 MB of JSON. Every graded
candidate requires text, valid options/verified answer and explicit review.
Canonical pack validation remains the final gate. Missing answers are never filled
with guessed choices. Descriptive material and images can be retained as resources.
Save draft is explicit; there is no timed autosave. The UI warns before leaving
unsaved work and preserves edits following a recoverable save failure.

Job states: queued -> processing -> needs_review, or failed with recoverable
partial candidates. Reviewed work becomes published or resource. Cancellation
invalidates the worker lease. Worker crashes are reclaimable after 25 minutes.
One worker process holds a database advisory lock or local file lock across
extraction. Originals are hash-verified again when processing and downloading.

Duplicate upload keys return the same job only when profile/session, filenames,
file hashes, order, roles and mapping agree; otherwise 409. Keys survive client
retry after an interrupted upload. Publication uses a deterministic import set ID.

## Limits and errors

Up to ten uploaded files, 20 MB combined; at most 80 PDF pages, 500 questions,
16 megapixels per still image, 128 spreadsheet columns. Office archives have
bounded entries, expanded bytes, member sizes and compression ratios. One sheet
is imported in workbook order; formulas are blank, never executed. CSV is UTF-8.

Errors use an HTTP status with `detail`, either a readable string or an object
containing `code`/`message`. Job extraction errors persist as `error_code` and
`error_message`; valid partial candidates remain available. Common codes include
UNSUPPORTED_FORMAT, FILE_TOO_LARGE, CORRUPT_DOCUMENT, CORRUPT_PDF, CORRUPT_IMAGE,
OCR_UNAVAILABLE, OCR_FAILED, QUESTION_LIMIT, COLUMN_LIMIT, DUPLICATE_COLUMNS,
SOURCE_INTEGRITY and PROCESSING_TIMEOUT. Empty extraction is reviewable, with an
explicit zero-candidate warning and manual/resource fallback.

Student-session authorization and active owned profiles are mandatory on account
routes. QR routes additionally revalidate token expiry, cancellation, account,
device and profile links on every request. QR scope never exposes other imports.
Rate limit: twenty new imports per account per hour; processing retries are bounded.
No source storage keys, raw database URLs or server storage credentials are returned.

## Phase 4 resource extension

With schema `20261122_02`, ordinary resources can be created without an import job.
The owner-scoped `/student/resources` API supports files/notes, classification,
collections, multiple owned profile links, archive and restore. The existing
profile-resource listing delegates to that same canonical query. job_id may be null
and never identifies an assessment. Existing import/extraction/review routes remain.
Resource conversion copies suitable candidates into a new unreviewed import draft;
it never edits a published pack or automatically starts Practice/delivery.

SourceAsset also supports teacher-owned files and standalone student files. No
second storage registry is introduced. Reference-aware cancelled-import cleanup
protects resources, assignment attachments and submitted revision files. See
[Phase 4 API](ASSIGNMENT_RESOURCE_API.md) for separate submission authorization.
