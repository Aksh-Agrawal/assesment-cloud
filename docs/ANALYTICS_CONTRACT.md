# Analytics reservation — Phase 7

Analytics is unavailable. Student and institute surfaces deliberately return no metrics,
charts, recommendations or calculated interpretations. No engine, analytics persistence,
configuration, migration or additional telemetry is introduced.

## Current HTTP contract

GET /api/v1/student/profiles/{profile_id}/analytics requires a current StudentAccount
session and the existing owned-profile check. Foreign/missing profiles return 404;
missing student authentication returns 401. Response: status=not_available,
study_profile_id (the authorized UUID), metrics=[], message. /analytics/{profile_id}
selects this exact profile; /analytics asks the student to select a profile. Switching
profiles updates the route and validates authorization again. View History targets only
that profile. No account-wide union, other-account profiles or legacy unclaimed work.

GET /api/v1/admin/institutes/{institute_id}/analytics requires an authenticated active
staff user plus require_staff for that active institute and active staff membership.
Teacher role alone grants nothing. Foreign/inactive institutes return 404. Response:
status=not_available, institute_id (authorized UUID), metrics=[], message. The teaching
Analytics tab validates the selected institute before displaying its context. There is
no teacher student/profile analytics endpoint, nor any personal-history endpoint for
teachers. Existing assignment Results remain the operational source.

## Future evidence and ownership

StudentAccount -> StudyProfile -> owned attempts/history -> future engine -> student view.
Institute -> active staff membership + authorized profile membership + approved assignment
visibility -> future engine -> teacher view. Every future query must retain all these
constraints. Profile-bound membership never grants access to sibling profiles, private
library practice, pre-membership activity or an entire account. Reuse existing recipient
and membership lifecycle checks; removal stops teacher access. Broader visibility requires
an explicitly approved policy. Never infer ownership from legacy server_user_id.

Reviewed current storage: Attempt retains UUID, StudyProfile ownership (whose account FK
identifies StudentAccount), ownership state, web/device source, set ID/version, timestamps,
responses with correctness/confidence, historical score/result snapshot where supported,
and nullable institute assignment UUID. PracticeSession retains pinned content/order and
web completion evidence. Device attempt_ownership and attempt_institute_context capture
immutable start-time scope. Older evidence may lack maximum-score snapshots or retained
question text; preserve honest unavailable values rather than inventing/backfilling them.
Existing history/result fields (score, maximum score, accuracy, duration, counts, confidence,
date, version, source and assignment) describe individual attempts, not cross-attempt analytics.

Future calculations must read historical evidence without overwriting scores, responses,
confidence, content/version references, source, attempt identity or assignment context.
Never merge separate attempts. Derived outputs should carry metric name, metric version,
calculation version, generated_at, input range and StudyProfile ID; institute outputs also
need explicit authorized institute/assignment scope. Version recalculations separately.
No calculation or versioned output is implemented now.

## Deferred product decisions

All metrics/calculations remain unapproved: predictions, ranks, percentiles, comparisons,
leaderboards, weak/strong topics, trends, forecasts, adaptive metrics, AI insights,
recommendations and study plans. No fake chart values. No mouse, screen, attention,
keystroke or behavioral surveillance. Analytics availability must never gate assessment,
resume, library, profile selection, institute work, offline operation or sync. No Pi
changes or heavy analytics workload are required.
