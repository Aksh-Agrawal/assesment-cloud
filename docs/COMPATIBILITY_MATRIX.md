# Phase 8 compatibility matrix

| Client / server | Supported behavior | Evidence |
|---|---|---|
| Legacy v1 payload / new cloud | Supported: omit ownership/assignment; keep legacy_unclaimed | Existing upload/idempotency/migration tests and full suite |
| Legacy device routes / new cloud | Pairing, catalogue, exact pack download, heartbeat and UUID upload retained | Device API tests and cross-repository HTTP integration |
| Current Pi / current cloud | Explicit link, profile delivery, offline assessment/resume, assignment context, idempotent sync | Real device Python clients against disposable local HTTP server |
| Current browser / current cloud | Student identity/library/practice/history/institute/analytics; staff boundaries | Three local production-build browser acceptance scripts |
| Current Pi / pre-redesign cloud | Degraded safe for unchanged legacy personal payloads only; new optional fields/routes unsupported | Old-wire payload compatibility tests; no claim of a full old-cloud runtime test |
| New browser / old cloud | Unsupported: upgrade cloud/schema first | Hosted DB is still pre-redesign; no deployment performed |
| Current Pi / actual hosted app | NOT TESTED | Hosted origins supplied; deployed backend lacks student/institute routes; Pi address unresolved |

"Legacy client" evidence is the original wire contract and regression client, not a
separately installed historical binary. New clients must not send ownership/assignment
extensions to an older cloud; responses must fail safely while data remains local.
Do not silently strip assignment or ownership extensions on retry. All accepted uploads
retain immutable UUID/content version and fingerprint semantics.

The hosted Supabase schema is 3244d8fd3de0; this repository expects 20261029_03. No Phase
7/8 schema change. The device expects SQLite 6; upgrades from 2/3/4/5/6 preserve data and
repeat safely. No supported destructive downgrade. Existing upgradeable legacy profiles
remain unclaimed until explicit selected-profile linking. Historical attempts remain
unclaimed permanently unless a later approved audited migration policy is introduced.

Pi supports profile-specific cloud mappings, but unrelated multi-account shared-device
access control/offline authentication policy is not approved. Do not present profile
selection as an OS-level security boundary. Restrict pilot to the approved single-account
or supervised setting until that policy is resolved. Account transfer is unsupported.

Cloud and device repositories remain independent; integration tests load the device
checkout only in test harnesses. Runtime never imports the sibling repository.
