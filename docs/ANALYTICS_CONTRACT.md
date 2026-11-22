# Student Analytics and History contract

## Current Phase 5/6 behavior

The Phase 5 implementation extends the legacy topic-only descriptions below with
reviewed canonical concepts, prerequisites and append-only exact-version mapping
decisions. `view=concepts` uses only approved current mappings and owned completed
evidence; unmapped topics remain available. See
[the Phase 5 report](KNOWLEDGE_INTELLIGENCE_PHASE5_REPORT.md) for its API and
conservative comparison/recovery/retention rules. No inferred prerequisite or
fabricated mastery is permitted.

Phase 6 batches one bounded web/device History page's pinned snapshots, profile
names, ownership labels and institute context. UUIDs, ordering, scoring, confidence,
timing, exact versions, detail authorization and the recent Analytics denominator
are unchanged. Single-attempt review remains separately authorized. Batch loading
never assigns unclaimed legacy evidence or loads foreign private version bytes.
Acceptance evidence and unresolved release gates are in
[the integration report](PHASE6_PLATFORM_INTEGRATION_REPORT.md).

## Student-facing Analytics

The student web dashboard calculates its recent performance metrics from the authorized StudyProfile History response. It does not depend on a separate aggregate Analytics API. The dashboard requests `GET /api/v1/student/profiles/{profile_id}/history?limit=20`, then derives the selected recent window (5, 10, or 20 completed attempts) in the web client.

For each window, accuracy is `correct / (correct + wrong)`. Skipped answers are excluded from the denominator. The dashboard also derives correct, wrong and skipped counts, confidence buckets, total practice duration, average response time, chronological recent accuracy, recent attempts and their web/device source attribution from History evidence.

`GET /api/v1/student/profiles/{profile_id}/analytics` is recovery-oriented. It returns eligible recovery concepts and their Pi delivery status; it does not return student aggregate metrics. The institute Analytics endpoint is separate and follows institute staff and assignment authorization.

## Device History contract

A linked device authenticates with its device bearer credential and requests the exact active profile link, local profile ID and StudyProfile. `GET /api/v1/profile-content/{link_id}/history` returns completed summaries. `GET /api/v1/profile-content/{link_id}/history/{attempt_id}` returns permitted review evidence for one completed attempt on that same link. The detail response preserves the attempt UUID and the exact pack set/version identity.

Attempt detail is not available for unfinished browser sessions. Foreign profiles, archived profiles, inactive accounts, revoked links and unrelated devices are rejected. Student-authenticated figure URLs are omitted from the device response; figure transfer requires a separately authorized device contract before it can be added.

The device stores authorized summaries and returned detail evidence in its local SQLite cache. Cached detail must not replace richer local Pi evidence. A missing detail endpoint on an older cloud deployment is compatible with summary-only History; temporary network failures leave the previous cache intact for retry.

## Scope and historical evidence

History belongs to one StudyProfile. Switching profiles must not union another profile's records. The device and web derive metrics from the same History fields and use the same accuracy denominator. Older attempts may not retain question text or figures; clients should report unavailable review content honestly rather than inventing evidence.


## Knowledge intelligence v1

| Route | Behavior |
| --- | --- |
| `GET /api/v1/student/profiles/{profile_id}/analytics/knowledge?window=20&offset=0&limit=12` | Profile-owned question evidence, four-way counts and percentages, recent attempts and a page of topics. Accepted windows are 5, 10 and 20. |
| `GET /api/v1/student/profiles/{profile_id}/analytics` | Extends Verified Recovery with recommendation reasons and lifecycle and adds delayed checks. |
| `POST /api/v1/student/profiles/{profile_id}/analytics/recovery/{topic_id}/dismiss` | Updates the legacy recommendation dismissal flag. Automatic follow-up selection uses completed practice evidence. |
| Existing recovery `/start` and `/send-to-pi` routes | Focused recovery and retention checks require the recommendation’s current `stage` in the start body or the send-to-Pi query. Existing recovery drafts remain resumable. |
| `POST /api/v1/student/profiles/{profile_id}/analytics/exam-strategy` | Uses one completed attempt in the selected window and earlier attempts in that window. Optional base marks, per-type marks, question exceptions and a revisit time budget apply only to this simulation. |
| `GET /api/v1/profile-content/{link_id}/analytics/checks?local_profile_id=...` | Returns a bounded schedule snapshot and delivery references for the exact active device link. Uses the same profile authorization as History. |

The Knowledge Map uses persisted correctness and retains stable attempt UUID, question ID, response ID, source and set version. Rated percentages use graded answers with explicit confidence. Sure is confident. Not sure and Guessing are uncertain and remain separate in the detailed counts. Skips, missing ratings and ungraded observations are reported separately. Pinned content supplies the recorded subject, chapter, topic, difficulty and question type where available. The current pack format has no separate concept or prerequisite graph. Verified Recovery's existing topic key is shared across equivalent subject, chapter and topic labels.

Reliability, calibration and History select the same completion window with a UUID tie-break. Recovery and retention schedules replay the full profile history so a window change cannot remove a due check or alter its identity. The selected window filters their evidence timelines and completed retention metrics. A repeated confident mistake requires multiple attempts and distinct questions. Legacy device attempts can have unreported questions. They contribute to existing summary metrics when available, with question-level analytics limited to actual response evidence.

An incorrect graded answer queues its topic for automatic follow-up. In personal web practice, the server replays the profile's evidence and selects unseen questions from the chosen pack that fit the practice filters. It chooses one question per eligible topic, prioritizes topics that have waited longest, and reserves up to one slot per five questions, rounded up. The question choice and position are randomized and saved with the draft. Home also offers a focused check with one unseen published question, available on the web or through Pi delivery when the profile is linked. Home gives due retention checks precedence. A successful web follow-up appears in history under `result.verified_recovery`. Ordinary synced device practice retains the established seven-day eligibility rule.

A successful Verified Recovery check anchors Day 3, 7 and 21 retrieval. A pass requires a fresh correct answer marked Sure or Not sure. Later stages have at least one day of separation if reviews run late. A failed delayed check returns the topic to automatic follow-up and keeps prior completed reviews. Stage keys use the original verification UUID and day. No additional schedule or completion table is needed. Retention uses UTC timestamps internally and renders dates in the learner's local timezone.

The strategy simulator excludes the target attempt from personal calibration. It prefers confidence with matching topic and difficulty, then topic, subject and confidence alone, with a minimum of six earlier graded observations and a Beta(1,1) prior. The scope of expected marks is the calibrated subset of historically graded questions. Unanswered questions have no inferred outcome. Timing requires a recorded duration, and budgeted revisit excludes questions without usable timing.

History summaries include the recorded marking scheme and `evidence_version: 1`. Detailed reviews add `response_id`, `topic`, `difficulty` and `question_type`. A null response ID identifies a review question without a stored response. No extra upload is required. The Pi combines local attempts and authorized cached History by UUID, preferring its native copy for that attempt. The Pi can complete a delivered check without a connection. The same attempt retry queue submits it, and the cloud then recalculates the schedule. If an updated cloud is unavailable, the Pi remains usable with cached or local evidence. New check packs must be downloaded before they can be opened offline.

## Knowledge visualizations

| Request under `/api/v1/student/profiles/{profile_id}/analytics` | Response |
| --- | --- |
| `GET /knowledge?view=map&window=20` | Overall reliability, the existing evidence threshold, subject and chapter facets, and a page of topic aggregates. `subject` and `chapter` accept facet keys. `quadrant` filters topics by at least one matching answer. `sort` accepts `weakest`, `misconceptions`, or `recent`. Pagination uses `offset`, `limit` and `next_offset`. Overall counts still describe the entire selected attempt range. |
| `GET /knowledge?view=map&topic_id=…&window=20` | Up to eight recorded answer references and the matching count. Optional `quadrant` limits the answer evidence. References open the existing authorized question review. The legacy summary remains the default view. |
| `GET /knowledge/trend?period=7` | UTC daily buckets for `7` or `30`, including the current UTC day. `all` uses calendar months and coarsens exceptionally long histories into years or groups of years. Optional `subject`, `chapter`, and `topic_id` scope the evidence. Only observed graded buckets are returned. |

The four squares use graded answers rated Sure, Not sure or Guessing as their common denominator. Correctness comes from stored scoring. Zero matching answers yield 0% when the denominator is positive and an unavailable percentage otherwise. The visualization labels samples below three as limited. The existing repeated-mistake rule requires at least three graded answers, with confident mistakes on at least two distinct questions across at least two attempts. The recovery recommendation service uses its own established observation rules and priority order.

Heatmap accuracy is correct divided by graded answers. `attempt_count` counts distinct completed attempts with a recorded response in that topic. `last_practiced_at` reflects the latest of those attempts in the selected window. The hierarchy combines pinned attempt evidence with topics from active library selections in their latest available published versions. Unassessed means no recorded topic response in the selected window. Skipped-only topics show no graded answers. Missing subject, chapter or topic labels use unclassified groups. No mastery score or prerequisite relationship is inferred.

The trend exposes `graded` and `sure` denominators. Accuracy uses all graded answers. Confident-mistake rate is incorrect graded Sure answers divided by all graded Sure answers. A bucket without Sure answers has no confident-mistake value. Pre-existing History without response detail cannot contribute to these charts. Completed attempt UUIDs and unique question responses prevent sync retries from increasing sample sizes.

The revision panel follows the existing Recovery order and links to prior-attempt review or a due retention check. This visualization adds no database migration. The concept relationship map is deferred until stored topic relationships exist.
