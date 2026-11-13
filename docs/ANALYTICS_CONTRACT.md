# Student Analytics and History contract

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
