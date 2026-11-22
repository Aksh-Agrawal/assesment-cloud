# Resource and assignment API contract

Requires additive schema `20261122_02`. Existing student/staff session and origin
checks are reused. `schemas/learning-content.json` is the shared type/state vocabulary.
All UUIDs below identify records; none is an access credential.

## Private resources

Account base: `/api/v1/student` (same-origin proxy `/api/student`).

| Route | Contract |
|---|---|
| GET `/learning-contract` | Shared type labels and state vocabulary |
| POST `/resource-files` | Multipart `file`, required Idempotency-Key; retained private SourceAsset metadata |
| GET `/resources` | `profile_id?`, `search`, `subject`, `resource_type`, `status=active|archived`, `collection_id?`, `offset`, `limit<=50`; items/next_offset |
| POST `/resources` | title, description, notes, resource_type, metadata, profile_ids, asset_ids, optional request_key; private resource |
| GET `/resources/{id}` | Owned resource details, files, organization, revision and private status |
| PUT `/resources/{id}` | Full editable metadata/organization/asset IDs, status and matching revision; stale writes return 409 |
| GET `/resources/{id}/files/{asset_id}` | Exact owned-resource reference, hash-verified bytes; optional `preview=true` for approved types |
| POST `/resources/{id}/convert` | Required Idempotency-Key; owned active resource with extracted questions -> new/resumable import review; no auto-publication |
| GET/POST `/resource-collections` | Paginated owned collections / `{name}` creation |
| PUT/DELETE `/resource-collections/{id}/items/{resource_id}` | Explicit owned collection membership; no file deletion |

Resource metadata permits exam/subject/chapter/topic/language/tags string fields,
up to 255 characters each. Title max 200, description 4000, notes 100000. A resource
can reference 20 owned retained files, 20 MB total, and 20 owned active profiles.
An empty profile list means general account organization. Existing imported sources
remain retained even if explicit attachment organization changes. Status archival
does not physically delete sources. Create request_key is bounded to 100 characters
and provides owner-scoped lost-response idempotency; reuse with different content
conflicts. Upload retry keys are independently owner-scoped.

`GET /profiles/{profile_id}/resources` remains a compatibility alias to the same
canonical resource query, rather than a second store. job_id may now be null for
ordinary resources; it is not a question-pack identity. Resource files do not become
Practice content until the existing import review/publisher validates a new pack.

## Personal tasks

GET `/study-tasks?profile_id=...&status=...&offset=0&limit=20`,
POST `/study-tasks`, PUT `/study-tasks/{task_id}`.

Body: title, description, study_profile_id?, resource_id?, set_id?, due_at?,
priority low|normal|high, status not_started|in_progress|completed|archived,
and revision for updates. Related resources/sets and profiles are authorized by
the server. Dates require timezones; completion time is server-assigned. Teachers
have no personal-task listing route. Pages return items/next_offset, max 50.

## Institute assignments and teaching files

Staff base: `/api/v1/admin/institutes/{institute_id}` (proxy `/api/admin/...`).

Existing POST `/assignments` now accepts:

```json
{
  "title": "Motion worksheet",
  "instructions": "Show each step",
  "assignment_type": "file_submission",
  "pack_id": null,
  "asset_ids": [],
  "subject": "Physics",
  "available_from": null,
  "due_at": null,
  "accept_late": true,
  "max_score": null,
  "membership_ids": [],
  "group_ids": [],
  "publish": true
}
```

Select at least one active recipient/group. `online_assessment` is the default for
legacy callers and requires pack_id. Other types require null pack_id. Online
assessment marking/due-date behavior remains in the existing runner. max_score is
only for explicitly configured teacher review and must be positive and finite.
Teacher-owned attachments only; no student private resource discovery is granted.

| Staff route | Behavior |
|---|---|
| GET/POST `/assignment-files` | Paginated own teaching assets / bounded multipart upload with Idempotency-Key |
| GET `/work` | Paginated assignment cards and grouped current-recipient submission counts |
| GET `/assignments/{id}/work` | Scoped instructions/settings/materials |
| POST `/assignments/{id}/publish` | Draft -> active; recipients retain their creation snapshot |
| GET `/assignments/{id}/files/{asset_id}` | Authorized assignment attachment only |
| GET `/assignments/{id}/submissions` | Joined paginated recipient/status/latest timestamp queue; optional status filter, no draft text |
| GET `/assignments/{id}/submissions/{submission_id}` | Submitted revisions/feedback only; revision_offset/revision_limit<=50 |
| GET `/assignments/{id}/submissions/{submission_id}/files/{asset_id}` | Only files actually referenced by a submitted revision |
| POST `/assignments/{id}/submissions/{submission_id}/feedback` | Append review for latest revision with stable request_key |

Feedback body: revision_id, request_key, action under_review|reviewed|returned,
notes (max 10000), optional finite score. Returned work requires notes. Scores
require a configured assignment max_score and must lie within 0..max_score.
Different content under a used review key returns 409. Reviewers cannot mutate
original submitted files/text or read unrelated private resources/draft attachments.

## Student assigned work and submissions

| Student route | Behavior |
|---|---|
| GET `/profiles/{profile_id}/work` | Paginated assigned work, available/overdue flags and aggregate overview; optional status filter |
| GET `/profiles/{profile_id}/work/{assignment_id}` | Instructions/materials, availability and own draft/submission state |
| GET `/profiles/{profile_id}/work/{assignment_id}/files/{asset_id}` | Live available recipient grant and exact assignment attachment |
| PUT `/profiles/{profile_id}/work/{assignment_id}/submission` | `{revision, draft:{text, asset_ids, resource_ids}}`; owner checked, explicit resource sharing, revision conflict protection |
| POST `/profiles/{profile_id}/work/{assignment_id}/submission/submit` | `{revision, request_key}`; authoritative time, late policy and immutable revision creation |
| GET `/profiles/{profile_id}/submissions` | Paginated owned submitted history, retained after withdrawal |
| GET `/submissions/{submission_id}` | Owned revision/feedback history, with revision_offset and revision_limit<=50 |
| GET `/submissions/{submission_id}/files/{asset_id}` | Own submitted file reference, including historical access |

Draft text max 50000; at most ten explicit resources and ten final files, 20 MB
combined. Shared resource text/question snapshots are bounded to 4 MB. References
are validated when saving and again at submit. File assignments require a file;
written assignments require text; resource tasks require text, files or a shared
resource. Only draft/returned work can be saved/submitted. Resubmission creates a
new revision after returned work. Duplicate keys cannot create duplicate revisions.
New submission/action access requires the original active consent/recipient snapshot.

Dates use server timestamps with UTC offsets. Submitted revision lists default to
ten with next_revision_offset. All list endpoints are bounded; legacy MCQ results
remain separate. File download/preview responses use no-store, nosniff and sandbox
policy headers. Formats/signatures/archives and request bytes are checked; there
is no malware-scanning claim or public object URL. Sources are not deleted when
collection/resource references are removed.
