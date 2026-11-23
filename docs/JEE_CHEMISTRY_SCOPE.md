# Chemistry release scope and question annotations

The user subsequently requested removal of all 989 unresolved questions. They
are now excluded by stable ID in `schemas/jee-excluded-questions.json`, from
browser questions, answer checks, counts, future annotation runs and newly
prepared packs. The active local export is `tmp/jee-chemistry-active-v2`: 2,736
questions, including 2,248 from 2018 onward, with zero mixed-concept fallbacks.
The original archive and first export remain intact as backups. Existing cloud
releases and downloaded device copies have not been changed.

The current discovery UI enables JEE Main organic and inorganic chemistry only.
Other subjects, physical chemistry, IAT, NEET and sample banks stay visible but disabled.
The shared chapter allowlist is `schemas/jee-release-scope.json`. Chemical bonding
and periodicity belong to the inorganic release. Mixed Practical Chemistry and
Environmental Chemistry chapters are withheld until their individual questions
are classified. Historical attempts and source archives are retained.

The JEE browser API enforces chapter scope, including direct question and answer
requests. Existing 2018+ eligibility remains in effect. Catalogs retain archive
counts and add separate available counts for accurate student-facing totals.
This is a discovery and JEE-browser restriction; previously acquired packs and
existing device copies have not been revoked or deleted.

## Private generated data

Run from the repository root:

```sh
.venv/bin/python -m backend.tools.annotate_jee_chemistry \
  tmp/jee-marks/catalog.json tmp/jee-marks/chapters \
  backend/runtime/content tmp/jee-chemistry-active-v2
```

Use a fresh destination for subsequent runs. The destination contains a scoped
normalized bank plus `jee-main-annotations.json`, keyed by stable question IDs.
The raw source files are preserved. Private question data stays outside Git.
The generation pass annotates all years; the application still serves 2018+ only.

Before the removal, the initial pass contained 3,725 questions in 19 chapters, with 3,000 eligible
2018+ questions. Source difficulty levels 1/2/3 map to pack difficulty 1/3/5
(easy/standard/hard): 1,324 easy, 1,822 standard, 579 hard. These are imported
source ratings, not difficulty calibrated against student performance.

Subtopics use an explicit chapter-specific vocabulary matched against question
text first, then solution text. Every label is provisional and needs review.
989 questions have a chapter-specific mixed-concepts fallback, including many
image-dependent questions. Multiple matches retain related subtopics; the first
matching rule selects the primary label. This is a draft classification pass,
not a claim of semantic or teacher validation.

Annotations retain branch, chapter, primary and related subtopics, source level,
difficulty origin, review state, rule version, and the source file SHA-256.
For future adaptive learning, review the provisional labels and calibrate
difficulty using observed attempts before treating these as training ground truth.

## Consumption and release

JEE answer checking now requires `profile_id`, a client-generated `attempt_id`,
`confidence` (`sure`, `not_sure`, or `guessing`), and optionally
`response_time_ms`, alongside the question ID and answer. The browser selects an
active profile and asks for confidence before checking. It retains the same
submission body across a connection retry. Replays return the original result;
a conflicting payload is rejected. Missing profile/confidence is rejected rather
than silently producing untracked practice.

Each accepted answer completes a normal PracticeSession/Attempt/AttemptResponse
with a pinned question, topic, difficulty, annotation status, confidence, elapsed
time and answer. History and knowledge analytics consume those same records.
Source markup and figures use the existing sanitized JEE renderer in the bank,
recovery runner and History. Private immutable QuestionPack pins satisfy the
existing practice FK; they have no Library publication and no learner data in
shared storage. No new database schema is required.

Recovery can choose unseen questions from both published packs and the active
JEE archive, matching the same subtopic and nearest difficulty. Stable JEE IDs
prevent the same question from being counted as fresh across both sources.
Fresh direct archive answers can complete eligible recovery and delayed
retention checks, while repeats cannot. Archive-only checks run in the browser;
Pi delivery continues to require a prepared pack with device-compatible figures.

Existing published packs receive annotation labels only in newly created web
practice snapshots, after verifying the original pack hash. Completed history
is not relabeled. Recovery candidates and selected-topic facets use the same
annotation mapping. Prepared Pi recovery packs also retain the mapped labels.

The offline builder reads source subtopics or a colocated annotation sidecar and
preserves difficulty; an explicit reviewed topic map overrides source labels.
The local rebuilt release is `tmp/jee-chemistry-learning-packs-v2`: 101 validated
version-2 packs, 2,248 questions, zero removed IDs and zero missing figures.
Every exported topic/difficulty was checked against the active annotations.
Labels remain provisional source annotations, not teacher validation or empirical
difficulty calibration.

The matching annotations were uploaded and exact-byte verified in private production storage on 2026-11-22. Existing device copies have not been modified. Deploy
backend and frontend together because the answer-check contract now requires
learning context; place the matching annotation sidecar in the configured private
storage. Publishing the rebuilt offline release is a separate existing workflow.

## Verification

`backend/tests/test_jee_chemistry_scope.py` covers the shared scope, source
preservation, provisional metadata, difficulty propagation and direct API gating.
The JEE learning, preparation, API, Practice, recovery, knowledge, device-sync
and Library suites passed: 60 tests, 23 environment-gated PostgreSQL skips.
All 54 frontend tests, web lint, TypeScript and the production build passed.
The three original chemistry integration probes now pass.

With the private local bank populated, run from `web`:

```sh
BROWSER_EXECUTABLE=/path/to/msedge node tests/verify-chemistry-release.mjs
```

The isolated Edge check passed at widths 1440, 1024 and 390: scoped defaults,
disabled subjects/chapters and the Library entry point, metadata display, correct-answer
submission, question navigation, zero horizontal overflow, no console errors,
and no automated WCAG violations on the question screen or recovery History
review. The browser also completed a confident wrong JEE answer, a fresh correct
answer, verified recovery and day-3 retention scheduling under separate profiles. Desktop and mobile
screenshots were visually inspected. This does not validate teacher accuracy of
the draft subtopic labels or production/device synchronization.


## Integrated release verification (2026-11-22)

The release integrates into master b3b213e, preserving the folder Library and
account-owned recovery authorization. Synthetic recovery candidates must be
selected before they can be used. Library owner metadata remains batched.
Frontend: 81 unit tests, lint, production build, and Edge learning/recovery
flows at 1440/1024/390 passed. PostgreSQL Library/institute/learning checks:
50 passed. The annotation sidecar was uploaded and exact-byte verified (2,736
questions). Offline packs are prepared locally; their publication is separate.
SQLite downgrade guard fixtures now stamp the revision whose guard is under
test, and the readiness migration fixture prevents development create_all from
creating tables ahead of Alembic. On macOS the unrelated isolated-import worker
fails because RLIMIT_AS is unsupported; Linux CI validates that worker.


## Deployment attempt status

Production database migrated to `20261122_03`; live API `/ready` returned HTTP
200 with `migration=current`, and the Render frontend login returned HTTP 200.
The application source release remains in PR #4. Vercel rejected its deployment
because the commit author lacks hosting-team access; Render dashboard access is
unavailable. No new app deployment has been verified.

Hosted backend verification executed 499 cases with no skips: 494 passed and
five failed in existing assignment/concept migration assertions, institute/device
validation, exact device replay and restricted runtime concept permissions.
These failures were corrected before another hosted run: migration assertions
match immutable-trigger database errors, the restricted-role fixture reproduces
existing catalog read grants, exact replay accepts both documented durable 2xx
acknowledgements while verifying one stored result, and the institute device
catalog carries the immutable pack title separately from the assignment title. Local chemistry and
Library/Practice regression selection: 45 passed, 11 environment-gated skips;
PostgreSQL Library/institute/learning selection: 50 passed. Frontend unit tests:
81 passed. The broader local run passed 369 tests, skipped 91 environment-gated
cases, and failed the macOS-only RLIMIT_AS setup in the isolated import worker.

Release preparation also repairs accessible names for import, resource,
assignment and analytics controls and the prior-mistake link's touch target.
The independent device runner explicitly loads the cloud evidence plugin before
pytest processes the device checkout, preventing a package-name collision.

All five rendered frontend acceptance areas passed locally: chemistry learning,
folder Library, imports, assignments/resources, and Knowledge Map. Frontend
unit tests remain 81/81 passing. The three migration/permission regression suites
passed five cases on SQLite/PostgreSQL. The device runner's package-collision
fix passed a real child-process smoke test with a shadowing backend package.

The independent device gate now tests a disposable archive of the pinned source
with clean default configuration. All 433 device software tests passed with no
skips; no physical hardware was exercised.
