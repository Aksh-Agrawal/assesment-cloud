> Current product behavior: [Product state and reconciliation contract](PRODUCT_STATE_CONTRACT.md). This phase contract retains legacy protocol details; the current contract supersedes conflicting student workflow, capacity and delivery wording.

# Phase 4 student library and profile-content contract

## Separate responsibilities
Published immutable QuestionPack/ContentVersion records retain the existing pack format.
StudentLibraryPublication is an explicit staff opt-in for discovery of one published version.
Existing packs default to NOT discoverable; no assignment or publication is silently made public.
LibrarySelection expresses an authenticated student's owned study profile choosing a set.
Assignment retains the old staff/device distribution contract and is not a personal selection.
ProfileContentDelivery targets one selection and one active ProfileDeviceLink.
Local question_sets/questions store verified physical content; per-profile eligibility is separate.

## Discovery and versions
Staff use Show/Hide in student library on a published version, or
PUT /api/v1/admin/content/versions/{version_id}/student-library with {enabled: true|false}.
This changes a discovery record, not immutable pack bytes or published metadata.
Only active packs with PUBLISHED ContentVersion and enabled discovery appear.
Drafts, archived/internal packs, storage keys and auth secrets never appear in the student library.

GET /api/v1/student/library accepts optional owned profile_id, subject, chapter, title search,
selected, offset and limit (maximum 100). It returns latest available versions, safe metadata,
selection IDs only for the requested owned profile, and next_offset.
GET /api/v1/student/library/{set_id} returns current safe details;
GET .../{set_id}/versions returns discoverable immutable versions.
Current taxonomy uses actual subject/chapter/set metadata; there is no invented collection,
complete exam taxonomy or exam-engine capability.

Selections use version_policy=latest_available: the latest student-discoverable published
version is eligible. This is visible in the UI. A version must be explicitly exposed before
it becomes an update. Current attempts never change version. Installed older versions of a
still-selected set remain locally available until removal; all physical versions remain for
resume/review. Browser assessment is implemented in Phase 5.

## Personal selection and delivery
GET/POST /api/v1/student/profiles/{profile_id}/library lists/adds selections.
POST accepts only {set_id}; account and profile ownership come from the authenticated actor.
DELETE .../library/{selection_id} marks the selection removed and its deliveries removed.
Re-adding reactivates the selection but does not silently restore old removed deliveries.

POST .../library/{selection_id}/deliveries accepts {link_id}.
The server validates selection owner, owned active profile, same-account/same-profile active
ProfileDeviceLink, and content availability before queuing delivery. It never targets all
devices or all local profiles. Multiple explicit links can each receive a delivery.
Student views show Ready to send, Queued, Downloaded, Failed - retry, Link revoked or Unavailable.
Downloaded is a device-reported acknowledgement for a specific immutable version; it does
not claim realtime online connectivity or prove physical storage beyond that report.
A newly published version returns delivery status to Queued until that version is acknowledged.

## Profile-scoped device contract
Old /api/v1/content/catalog and /packs/{set_id}/{version} retain assignment-only semantics.
New clients use:
- GET /api/v1/profile-content/{link_id}/catalog?local_profile_id=...&offset=...&limit=...
- GET /api/v1/profile-content/{link_id}/packs/{set_id}/{version}?local_profile_id=...
- POST /api/v1/profile-content/{link_id}/status
  {local_profile_id, set_id, version, status: downloaded|failed}

All requests authenticate the technical device credential AND validate the exact active link,
local profile ID, study profile and owner. An unlinked/unrelated device cannot obtain these bytes.
A profile catalogue includes only active selections explicitly delivered to that link, with
enabled/published versions. Download and acknowledgement revalidate eligibility. Revoked links,
removed selections and hidden/archive-only content fail closed. Catalogue pagination is bounded
at 100 records per page; the Pi fetches at most 1000 records and preserves its old complete cache
if the response is incomplete/too large. No partial refresh removes grants.
Pack metadata uses the established schema_version=1 exact-byte fields plus catalogue next_offset;
the legacy catalogue is not changed. Content storage remains private and serves through FastAPI.

## Device storage and visibility
SQLite 0005 adds private_pack_versions and profile_library; full question metadata/bytes remain
deduplicated in the existing immutable tables. New profile-scoped imports mark the exact physical
version private in the SAME transaction as question/pack insertion. A second authorized local
profile reuses verified bytes without copying them. Its eligibility is still separately required.
The existing importer, size/hash/schema validator, downloader and atomic transaction are reused.

Legacy/current local imports and assignment downloads remain shared compatibility content.
Pre-Phase-4 installed packs remain shared rather than disappearing after migration. Private
student-delivered versions are excluded from unrelated legacy and linked profiles, including when
they are physically present. Linking an existing profile does not silently change the historical
shared-content policy. A local operator importing packs through the old explicit CLI remains a
shared-content workflow; it is not a profile-scoped authorization channel.

The UI derives subjects, chapters, downloaded packs and available downloads from the selected
local profile. It reads only that profile's durable eligibility and cached safe catalogue.
Switching profiles refreshes the library and download context. AssessmentApplication checks
eligibility before starting a NEW private-pack attempt; resume and historical review use their
existing pinned references even after removal. Low-level repository storage remains a trusted
local persistence layer, not a substitute for cloud authentication or OS access control.

## Offline, refresh, removal and updates
Successful complete profile catalogue refresh updates local eligibility. Removed sets lose
future visibility for that profile; their physical versions, active attempts and results stay.
A network/timeout/server failure leaves the last complete authorized cache intact, allowing
downloaded content offline. An explicit authorization rejection clears that profile's cached
eligibility. Unlink also disables access through the existing link-state check.

The device cannot learn about a remote removal while offline. Revocation/removal applies
locally on the next successful refresh (or an authorization rejection); immediate offline
revocation is not claimed. Background network jobs never gate GUI startup or local practice.
The sync service refresh cycle performs bounded selected-profile deliveries; GUI Content Updates
offers explicit refresh/download. CLI: tools.sync_content --profile LOCAL_PROFILE_ID. Plain
sync_content retains legacy assignment semantics. Deploy updated cloud before newer clients.

After importing a newer version, the UI offers it separately. No active attempt question order,
answers/confidence, score or set_version is updated. Removal performs no byte deletion. Cached
bytes retained for other profiles and historical review are never exposed as a grant by themselves.
Physical cleanup/garbage collection is deferred.

## Schema/ownership and rollback
Cloud migration 20261029_01 follows 20261028_02 and adds only discovery, selection and delivery
tables. Composite study-profile/account FK and unique profile/set and selection/link constraints
protect identity and deduplication. RLS and revoked anon/authenticated grants keep new tables
private to backend authorization. No Supabase keys are sent to clients.
Roll back code retaining additive schema when library data exists; downgrade refuses to remove
populated library tables. Empty-schema rollback is tested only on disposable databases.
SQLite uses the existing forward-only transactional migration runner. No deployed DB is reset.

## Deferred
Collections/licensing taxonomy, institute recipient
redesign, metrics/recommendations, physical byte cleanup, deployed physical Pi acceptance.
Analytics remains the existing neutral placeholder. Student discovery does not imply content
licensing or production educational approval; the shipped sample remains a development fixture.


## Phase 5 - browser practice and unified history

Browser practice now starts from an owned profile's selected library, persists a stable UUID,
pins content/order, saves progress with revision checks and resumes after refresh/re-login.
The server scores web submissions and inserts completed results into the common Attempt domain.
Personal StudyProfile History includes both web and correctly linked Pi attempts, with source
labels and account-scoped results/review. No legacy work is claimed, and removing content or
unlinking a device does not erase history. Analytics remains a placeholder.

See [practice/history contract](STUDENT_PRACTICE_HISTORY_CONTRACT.md) for exact lifecycle,
routes, server/device scoring trust, retry/concurrency semantics, migration 20261029_02 and
retention behavior. Browser practice requires a connection; no offline browser support is
claimed. The Pi's existing upload/schema/UI remain unchanged in Phase 5. Physical Pi acceptance
is pending.


## Phase 6 institute work
Optional consent-based profile membership, scoped teaching, group assignments, web/Pi delivery
and assignment-only result access are now implemented. Personal ownership remains unchanged.
See [institute assignment contract](INSTITUTE_ASSIGNMENT_CONTRACT.md) for current behavior,
removal/retention rules, compatibility and deferred policies.

## Phase 2 Library organization (22 November 2026)

This section supersedes earlier discovery/navigation wording, including title-derived
Official/Sample labels. The stable pack, ownership, selection and Pi protocols above
are retained. See [implementation and verification report](LIBRARY_RESTRUCTURING_REPORT.md).

Explore and My Library share the existing paginated library endpoint. My Library
is the deduplicated union of an account's saved sets and its private active uploads;
it is not the profile's practice list. Practice stays at `/practice/{profile}` and
Assignments opens `/institutes/{profile}`. Existing JSON/manual creation and immutable
editing are reached through My Library → Create or manage uploads.

Discovery adds `exam=JEE Main|IAT|Other`,
`source=Published question bank|Sample|My upload`, `collection=true`, and
`sort=grouped|alphabetical|recent|questions`. `saved`, `selected`, owned `profile_id`,
original subject/chapter, `category=general|iat`, offset, max limit 100 and next_offset
remain supported. Search covers title, original subject and chapter. In collection
mode recent means saved timestamp or own publication timestamp. New display fields
are exam, display_subject and source; original subject/identity/hash remain intact.
The legacy origin field remains compatible and does not certify official provenance.

`GET /api/v1/student/library/facets` returns authorized latest exam/subject/chapter/source
aggregates with sets/questions and next_offset (max 100 groups). Optional exam,
subject and collection scopes are supported. Counts sum packs and may include overlap.

The display taxonomy is explicit: importer subject labels `JEE Main Physics`,
`JEE Main Chemistry`, `JEE Main Mathematics`; exact IAT subject labels; and the
existing public `iat-` publisher namespace with recognized subject metadata.
Private authors' exam-like labels do not become verified public categories. Math/Maths
normalize to Mathematics. Unverified title-only exams remain Other. Exact checked-in
sample identities are allowlisted; no title keyword produces an Official/Sample label.
Stored subject fields and published pack bytes are never rewritten.

Details optionally accept owned profile_id and add account saved state, profile
selection state, topic/difficulty distributions, marking and compatibility. Only one
current authorized ContentVersion is decoded. No discovery answer key/questions,
explanations or private storage paths are returned. Version history is requested
only when expanded. Topics are currently detail aggregates; catalog-wide topic
filtering requires a reviewed metadata index and remains outstanding.

Practice metadata reads are batched. Fallback metadata for hidden/archived selections
now explicitly says unavailable; it preserves removal/history context and cannot
start new web practice. Device operation identity/acknowledgement/removal semantics
are unchanged. No schema migration or production deployment is part of Phase 2.
Rendered browser and full HTTP/PostgreSQL validation of Phase 2 remain required;
consult the report for actual executed results and blockers.

## Phase 3 Create or Import

My Library now opens **Create or Import**. Desktop and QR Quick Add use the same
durable import/review/publication services. Existing published-set management,
immutable version editing and the JSON compatibility builder remain available.

Imports and resources are scoped to the owning account and active StudyProfile.
QR access is further scoped to the original live device/profile/session grant.
Students explicitly save incomplete drafts, verify extracted answers, then publish
a private graded set or save an ungraded resource. Sources are not public links.
Published assessments appear once in My Library; Add to Practice and sending to
an authorized Pi remain explicit subsequent actions. Resources have no Pi test action.

The additive `20261122_01` migration is required before running the new application.
See [API contract](UNIVERSAL_IMPORT_API.md) and
[implementation report](UNIVERSAL_UPLOAD_IMPLEMENTATION_REPORT.md) for exact
format limitations, verification evidence and rollout prerequisites. No production
migration or deployment is implied by these local changes.

## Phase 4 resource management

The current combined application requires migration `20261122_02`. My Resources
extends the same LearningResource/SourceAsset records with direct documents/notes,
editable metadata, multiple owned profile links, collections and archive/restore.
Sources remain private and reference-protected. Resource cards never imply automatic
grading or Pi compatibility. Existing extracted questions can open a separate
review draft; the existing canonical publisher and explicit Practice selection remain.

Student Institute embeds one Assignments workspace for institute work, personal
study tasks, submission history and feedback. File/written submissions are separate
from scored attempts. See [resource/assignment API](ASSIGNMENT_RESOURCE_API.md) and
[Phase 4 implementation report](ASSIGNMENT_RESOURCE_MANAGEMENT_REPORT.md) for actual
limits, local verification and production prerequisites. Earlier phase reports are
historical evidence, not acceptance of the combined tree.
