# Assessment Cloud handoff for Aksh

**Snapshot:** 11 November 2026, IST. **Repo:** `Aksh-Agrawal/startup-cloud`. **Default branch:** `master`. **Handoff commit:** `b74ebce8979a6af879599b7d38e271bbe14cc587`. GitHub advertised that commit as both `HEAD` and `refs/heads/master` during this handoff. [Repository](https://github.com/Aksh-Agrawal/startup-cloud) · [Handoff commit](https://github.com/Aksh-Agrawal/startup-cloud/commit/b74ebce8979a6af879599b7d38e271bbe14cc587)

The product priority is **memory-based questions and offline Raspberry Pi practice**. Aksh can defer numerical-question work. Numerical support is already in the branch and its database migration is current. The first acceptance test should cover a memory-based pack from web setup through offline Pi practice, then verify that the completed attempt appears in the right student's History and Analytics after reconnecting.

## Where things stand

| Area | Handoff status |
| --- | --- |
| Render API | `/health` and `/ready` both returned HTTP 200. `/ready` reported `status=ready`, `database=ok`, `version=0.1.0`, `migration=current`. [Liveness](https://startup-cloud.onrender.com/health) · [Readiness](https://startup-cloud.onrender.com/ready) |
| Render web | `/login` returned HTTP 200 and served HTML on retry after an initial request timed out. Earlier deployment checks also found the updated practice return label in the served site. An authenticated production flow was not exercised during this handoff. [Render login](https://startup-cloud-1.onrender.com/login) |
| Vercel | A deployment was previously reported as blocked. The precise reason, current dashboard status, and a working deployment URL remain unverified. Aksh should use the Vercel project’s deployment details to identify the current blocker. [Vercel setup](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/VERCEL_DEPLOYMENT.md) |
| GitHub Actions | The backend workflow changes are on `master`. The available GitHub API access did not return the latest hosted result, so the current green/red status is unverified. [Actions](https://github.com/Aksh-Agrawal/startup-cloud/actions) |
| Physical Pi | The delivery contract and server paths are in the repo. The installed device version, its production configuration, and a physical online → offline → online test still need confirmation. |
| Production question banks | Code supports content-backed stream availability. The exact chapter packs and figures currently published in production were not inventoried in this handoff. NEET has a preview UI. |

## Major structural shifts since the project started

The earliest commit in this cloud checkout already contains the migrated backend. The architecture notes describe what preceded it. The timeline below includes that earlier work and the changes that turned the device and cloud into one student workflow. [Architecture and migration provenance](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/ARCHITECTURE.md)

| Shift | What changed and why it matters |
| --- | --- |
| **Device project → separate cloud and device repos** | FastAPI, the Next.js portal, PostgreSQL/Alembic and private object storage live in `startup-cloud`. The independent Pi checkout owns the device runtime, local SQLite, offline practice and sync. The browser uses same-origin Next.js proxies, and the Pi calls the device API with its own credential. Both go through FastAPI for access checks. The API and device share versioned wire contracts, with local copies of the schemas and validators. This lets each side deploy independently while preserving pairing, pack delivery, and attempt upload compatibility. [Architecture](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/ARCHITECTURE.md) · [Device API contract](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/DEVICE_CLOUD_CONTRACT.md) |
| **Device and staff workflows → student accounts and study profiles** | The cloud became the authority for `StudentAccount`, `StudyProfile`, and account ownership of a Pi. `DeviceCredential` authenticates the installation. `AccountDeviceLink` records its account owner, and `ProfileDeviceLink` scopes content and attempt routing to the right study profile. Students connect the Pi to the account once, then sync its active profiles. The Pi keeps a local copy for offline use. Older unclaimed records retain their legacy ownership. Staff and institute roles remain separate from the student's personal history. [Student workflow consolidation](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/STUDENT_WORKFLOW_CONSOLIDATION_REPORT.md) · [Current identity and state rules](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/PRODUCT_STATE_CONTRACT.md) |
| **Content discovery → separate saving, practice selection, and device delivery** | The catalogue exposes published packs and eligible private uploads. `SavedLibraryItem` is an account-level bookmark in My Library. `LibrarySelection` is a profile's Practice choice. `ProfileContentDelivery` records a particular Pi link's requested operation and confirmed progress. That separation lets a student unsave a pack without changing Practice and remove a pack from Practice while the Pi is offline. Re-adding a removed pack advances the existing operation revision for previous recipients so an old acknowledgement cannot overwrite the new choice. First-time delivery still starts with Send to Pi. [Collection and re-add behavior](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/CONTENT_COLLECTION_READD_REPORT.md) · [Device operation lifecycle](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/DEVICE_OPERATION_LIFECYCLE.md) |
| **Device practice → web and Pi practice with shared History** | The browser gained its own draft, resume and server-scored submission flow. A draft pins the pack version and question order. The Pi keeps its own offline attempt record until the cloud accepts it. Both completed sources feed the selected profile's History, preserving source, ownership, set version and results. Institute assignments reuse the practice flow with an exact assigned pack version, explicit profile membership and assignment-scoped staff access. [Practice and History contract](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/STUDENT_PRACTICE_HISTORY_CONTRACT.md) · [Institute assignments](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/INSTITUTE_ASSIGNMENT_CONTRACT.md) |
| **Web uploads → phone Quick Add and a Qt surface in the cloud repo** | The repo added a PySide6/Qt Quick UI under `ui_qt/`. Quick Add lets a Pi start a temporary QR or short-code session and a phone submit JSON, extract candidates from a PDF, or enter MCQs manually. The student reviews the questions before the backend publishes a private question pack. That pack uses the existing Practice selection and Pi delivery pipeline. The installed Pi build and the cloud checkout remain separate release surfaces. [Qt commit](https://github.com/Aksh-Agrawal/startup-cloud/commit/16dacd8) · [Quick Add architecture](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/QR_MOBILE_UPLOAD_ARCHITECTURE.md) |
| **Whole-pack browser practice and placeholder analytics → configurable sessions and performance feedback** | Practice Setup uses published pack metadata to offer count, difficulty, topic, format and order. It records the chosen subset so resume stays consistent. Analytics reads completed attempt evidence for the selected profile and uses it for charts and eligible recovery checks. The new web shell brings these into the regular student navigation. Numerical packs and attempts have a versioned device contract, while memory-based MCQs remain the first rollout priority. [Practice and content change](https://github.com/Aksh-Agrawal/startup-cloud/commit/88bf239) · [Analytics and recovery change](https://github.com/Aksh-Agrawal/startup-cloud/commit/30d2af7) · [Portal redesign](https://github.com/Aksh-Agrawal/startup-cloud/commit/757d959) |
| **Local development → separately deployed web, API, and managed data** | Render serves the API and a reachable web frontend. Supabase hosts PostgreSQL and private pack storage. Alembic owns the schema, and `/ready` checks the revision expected by the API. GitHub Actions tests the backend and web independently. A push, a database migration, and a deployment can each succeed or fail on their own. The Vercel status and the installed Pi build are still open checks. [Render setup](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/RENDER_DEPLOYMENT.md) · [CI workflow](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/.github/workflows/ci.yml) |

The key ownership rule for future changes is that the cloud decides which profile may access a pack, while the Pi reports what it has actually installed. The Pi can complete work offline from its local copy. Once the cloud accepts an attempt, that retained evidence feeds History and Analytics for the same profile. Keep these boundaries when changing delivery status, pack versions, or the way charts count attempts. [Ownership and storage authority](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/PRODUCT_STATE_CONTRACT.md#ownership-and-storage-authority)

## Changes shipped during this round

The six commits below follow the pre-handoff baseline `932ff5a` and changed 73 files in total. The full repo history is at the end. [Six-commit comparison](https://github.com/Aksh-Agrawal/startup-cloud/compare/932ff5a...b74ebce)

| Date | Commit | What changed |
| --- | --- | --- |
| 10 Nov | [`30d2af7`](https://github.com/Aksh-Agrawal/startup-cloud/commit/30d2af7) | Added the student Analytics dashboard, performance and recovery views, attempt review links, and backend recovery logic for eligible web and synced Pi attempts. Added a web recovery action and Pi delivery for eligible checks. |
| 10 Nov | [`88bf239`](https://github.com/Aksh-Agrawal/startup-cloud/commit/88bf239) | Added Practice Setup with question count and difficulty first, topic and question-type filters, shuffle, and availability checks. Added published-content-backed study streams, a JEE Main browser bank, a NEET preview, figure handling, and tooling to prepare JEE Main packs for Pi. Added optional numerical-answer support across pack validation, scoring, history, and versioned device ingest, plus the database migration. |
| 10 Nov | [`fdb533b`](https://github.com/Aksh-Agrawal/startup-cloud/commit/fdb533b) | Cleaned up Ruff failures around mobile uploads and tests. Made CI install PostgreSQL 17 client tools and pass `PG_BIN` so database utilities match the PostgreSQL 17 test service. |
| 10 Nov | [`b5aa031`](https://github.com/Aksh-Agrawal/startup-cloud/commit/b5aa031) | Added PySide6 and Linux Qt runtime libraries to the backend CI runner for Qt-related test imports and execution. |
| 11 Nov | [`757d959`](https://github.com/Aksh-Agrawal/startup-cloud/commit/757d959) | Applied the dashboard reference across the student web portal. Added a desktop sidebar, compact mobile navigation, light cards, denser charts and recent attempts. Updated Home, auth, Library, Practice, History, Institute, and JEE Main surfaces. Kept Previous, Next, and review controls together, with icon treatments and accessible labels at small widths. Updated browser and unit coverage. |
| 11 Nov | [`b74ebce`](https://github.com/Aksh-Agrawal/startup-cloud/commit/b74ebce) | Renamed the practice exit action to **Save and return to Practice** to make the effect explicit. |

### Practice and content

- Personal web practice starts with **Number of questions**, then **Difficulty**. The form shows available presets, All, and Custom. Difficulty is Any, Foundation, Standard, or Challenge. More options contains topic, question type when applicable, and original order or shuffle. The backend validates availability, pins the pack version and selected questions, and supports retrying the same start request safely. Institute assignments keep the full assigned set in its assigned order.
- A practice attempt is saved as a draft before completion. Save and return takes the student back to Practice. Completed attempts appear in History with their retained result and set version. Numerical support is a separate product decision from the memory-based MCQ flow. Existing MCQ packs continue to use `A`–`D`.
- IAT and JEE Main study streams depend on published content. JEE Main browser practice has chapter and year navigation, server-side answer checking, math rendering, and figure support. The separate JEE Pi preparation and local publication tools are `backend/tools/prepare_jee_pi.py` and `backend/tools/publish_jee_pi.py`. Their presence is evidence of tooling. Production publication and installed Pi compatibility still need to be checked.
- Start in `web/components/practice-setup.tsx`, `web/components/browser-practice.tsx`, `backend/app/api/routes/practice.py`, `backend/app/services/library.py`, and `backend/app/api/routes/jee_main.py`. [Practice setup](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/web/components/practice-setup.tsx) · [Practice API](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/backend/app/api/routes/practice.py)

### Student Analytics and recovery

- Analytics is scoped to the selected `StudyProfile`. The portal fetches that profile’s recent history and recovery data in parallel. It shows completed attempts split by Web and Pi, overall accuracy, practice time, confidence versus results bars, an accuracy trend, and recent attempts with detail links. Students can switch among the last 5, 10, or 20 completed attempts. The overall accuracy card uses correct answers divided by correct plus incorrect answers. Skipped answers have their own count.
- Recovery is derived from retained evidence. An eligible mistake can lead to a fresh question after the seven-day retest delay when a candidate is available. The student can start it on the web or queue it for an eligible linked Pi. A synced Pi result can contribute to recovery when the backend can match its versioned evidence. Old attempts with incomplete evidence can yield fewer insights.
- Student Analytics is implemented. `docs/ANALYTICS_CONTRACT.md` describes an older placeholder phase and should be read as historical for the student page. Institute analytics remains separate. Keep student profile ownership and institute assignment boundaries when touching these routes.
- Start in `web/components/student-performance.tsx`, `student-analytics.module.css`, `student-recovery.tsx`, `student-portal.tsx`, and `backend/app/services/recovery.py`. [Dashboard](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/web/components/student-performance.tsx) · [Recovery engine](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/backend/app/services/recovery.py)

### Raspberry Pi delivery and results

1. **Add to Practice** selects a pack for a study profile. **Send to Pi** queues a versioned delivery for the selected profile/device link. An offline Pi picks up the request on its next sync.
2. The Pi authenticates with its device credential and fetches its profile’s operations and catalogue. The metadata includes the version, expected size, and SHA‑256. The backend returns the JSON file in one authenticated HTTPS response. The network handles packets. The endpoint does not implement byte-range resume. Referenced question and solution figures have separate authenticated PNG endpoints.
3. The Pi downloads to temporary storage, verifies size/hash and the pack format, and imports into local SQLite. **Ready on Pi** follows the device’s installed acknowledgement. **Downloading** and **Installing** are lifecycle steps. A failed or partial download never counts as installed.
4. A completed offline attempt is saved on the Pi. On reconnect, the device sends the attempt with its stable UUID. The server deduplicates retries and acknowledges durable acceptance. History and Analytics can include the result after sync and correct profile linkage.

Keep the cloud and device repos separate. `ui_qt/` is present in the cloud repo, but changes in `startup-cloud` do not establish what is installed on a physical Pi. Existing compatible devices use v1. Decimal support requires a compatible build requesting `pack_schema=2` and using numerical attempt payload v2. Ask Aksh for the device checkout or installed build when changing the wire format. [Device contract](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/DEVICE_CLOUD_CONTRACT.md) · [Delivery lifecycle](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/DEVICE_OPERATION_LIFECYCLE.md)

## Production incident and deployment notes

The API code expected Alembic revision `20261110_01` while production Supabase was at `20261103_01`. The API could connect to Postgres and `/health` returned 200. `/ready` returned 503 with `migration=outdated`. The Render Blueprint points its health check at `/ready`, so a mismatch can block a rollout or affect traffic to a running service if that check is active.

Pratyush handled the production migration through Supabase SQL Editor. The migration widens `public.attempt_responses.selected_key` from `VARCHAR(1)` to `VARCHAR(64)` and advances Alembic from `20261103_01` to `20261110_01`. The resulting readiness response was confirmed in the chat and independently rechecked during this handoff. The migration is complete for this deploy. The database step and the Vercel deployment are separate.

- For a future migration, confirm the target production project and deployed revision, then run `python -m alembic -c backend/alembic.ini upgrade <target_revision>` from the matching checkout with the authorized migration connection. The Render runtime DB role is documented as having application access with no schema DDL privileges. Backend startup does not run migrations. Check `/ready` after rollout.
- Render API uses the root `Dockerfile` and `render.yaml`. On the web host, the Next.js project root is `web/`. `NEXT_PUBLIC_API_URL` points to the HTTPS backend and `WEB_ORIGIN` matches the web origin. Confirm the backend’s `PUBLIC_FRONTEND_URL` for QR upload and its `CORS_ALLOWED_ORIGINS` for approved origins. Keep production `DATABASE_URL`, Supabase server credentials, and auth secrets in backend or operator secret storage.
- Treat some repo docs as phase snapshots. `README.md` says remote deployment was not performed, `backend/README.md` lists an earlier migration head, and the analytics contract describes a reservation phase. The workflow consolidation report also has an earlier rule for archived profile capacity. Use the current product state contract and code for profile limits, the collection and re-add report for operation revisions, and the live endpoints and Alembic files for deployment checks.

[Render config](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/render.yaml) · [Render runbook](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/RENDER_DEPLOYMENT.md) · [Readiness code](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/backend/app/api/routes/health.py) · [Migration](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/backend/alembic/versions/20261110_01_numeric_answers.py)

## Code map

| Area | Where to start |
| --- | --- |
| Student routes, navigation, and styles | `web/app/[[...route]]/`, `web/components/student-portal.tsx`, `student-shell.module.css`, `web/app/globals.css` |
| Browser to API | Next.js same-origin proxies in `web/app/api/student/`, `web/app/api/admin/`, and `web/app/api/mobile-upload/`. FastAPI owns authentication, profile and device access checks, and persistence. |
| Account, profiles, device links | `backend/app/api/routes/student.py`, `account_devices.py`, `profile_links.py`. Web sessions and Pi bearer credentials have separate roles. |
| Content, delivery, and attempt uploads | `backend/app/api/routes/library.py`, `content.py`, `attempts.py`, `backend/app/services/device_operations.py`, and `backend/app/services/attempts.py` |
| QR Quick Add and institute assignments | `backend/app/api/routes/mobile_upload.py`, `institutes.py`, `web/app/quick-add/`, and `docs/QR_MOBILE_UPLOAD_ARCHITECTURE.md` |
| Database, pack format, and scoring | `backend/app/db/models.py`, `backend/alembic/versions/`, `schemas/pack.schema.json`, `shared/models.py`, and `shared/scoring.py` |

## Get running locally

1. Clone `Aksh-Agrawal/startup-cloud` and check out `master`. If reproducing this handoff exactly, use `b74ebce`. Run `git status` and `git log -6 --oneline` before making changes. Read `AGENTS.md` and `web/AGENTS.md` for student UI work. The latter points to local Next.js docs. The UI guidelines call for Edge/Playwright verification and responsive checks at 1440, 1024, and 390 px.
2. Use Python 3.14 to match CI, Node 22 to match CI, and local PostgreSQL 17 for database checks. From the repo root, install `backend/requirements.lock` and `pip install -e . --no-deps` inside a virtual environment. Start Postgres with `docker compose up -d postgres`, set a **local** `DATABASE_URL` and `ADMIN_AUTH_SECRET`, then run `python -m alembic -c backend/alembic.ini upgrade head`. Start the API with `python -m uvicorn backend.app.main:app --reload --port 8000`. For admin smoke work, `python -m backend.tools.create_admin admin@example.com` prompts for a local password.
3. In `web/`, set `NEXT_PUBLIC_API_URL=http://localhost:8000` and `WEB_ORIGIN=http://localhost:3000` in local env configuration. Run `npm ci` then `npm run dev`. The web login is `/login`; FastAPI’s local docs are `/docs` on port 8000.
4. Run backend `ruff check backend shared schemas tests` and `pytest -q` from the root. For PostgreSQL tests use a **disposable** `TEST_DATABASE_URL`; migration tests may rebuild that schema. Set `PG_BIN` to the PostgreSQL 17 tools and `DEVICE_REPO_PATH` for integration tests that need the separate checkout. CI installs `PySide6==6.12.0` and Linux Qt runtime libraries.
5. In `web/`, run `npm test`, `npm run lint`, `npm run typecheck`, and `npm run build`. The dedicated Playwright fixtures are `tests/dashboard.browser.mjs`, `tests/practice.browser.mjs`, `tests/student.browser.mjs`, and `tests/content-lifecycle.browser.mjs`. Run them from `web/` after the build with Edge available. They launch local fixture services and temporary databases.

[Repo setup](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/README.md) · [CI workflow](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/.github/workflows/ci.yml) · [Local development](https://github.com/Aksh-Agrawal/startup-cloud/blob/b74ebce/docs/LOCAL_DEVELOPMENT.md)

## Verification at handoff

- **Backend:** Ruff passed. Local `pytest -q` finished with **163 passed, 81 skipped**, and six dependency warnings. Production database settings and the device checkout were excluded from this run. The skips are outside the passing total.
- **Web:** **44 unit tests passed**. ESLint, TypeScript checking, and the Next.js production build also passed. The Edge/Playwright fixtures were not run during this handoff because Edge was unavailable in this environment.
- **Hosted:** Render web login served HTML and the API passed liveness and readiness. Authenticated production flows, physical Pi installation and sync, Vercel deployment status, and the current hosted Actions result remain open checks.

## First checks for Aksh or the next agent

1. **Check GitHub Actions on `master`.** Open the most recent `Verify cloud` run. If red, identify the exact job, step and commit. The two CI fixes are already pushed. A local test result cannot confirm the hosted PostgreSQL and Qt job.
2. **Run one production memory-based flow.** With a test student and approved pack, choose count and difficulty, start practice, answer, use Save and return, resume, submit, then verify the exact profile’s History and Analytics. Check Previous, Next and review controls on desktop and at phone width.
3. **Run the same acceptance check on a physical Pi.** Pair or use an existing test link, send the pack, confirm **Ready on Pi**, disconnect the network, complete the attempt, reconnect, and verify one cloud result for the correct profile. Record the device build and pack version. This is the outstanding check for the core offline workflow.
4. **Resolve Vercel when Aksh picks it up.** Get the deployment URL, commit, and exact error from the Vercel dashboard. Confirm the `web` root and production env values, then smoke-test sign-in and practice on that deployment. Keep the Render API `/ready` check independent of the web deployment check.

## Full repository changelog

All 27 commits reachable from the handoff SHA, in Git ancestry order. Dates are the author dates recorded in Git. The first 21 commits are inherited project history. The six detailed above are this round’s change set.

| Date | Commit | Git subject |
| --- | --- | --- |
| 2026-10-28 | [`0792e2d`](https://github.com/Aksh-Agrawal/startup-cloud/commit/0792e2d) | final |
| 2026-10-29 | [`4185dea`](https://github.com/Aksh-Agrawal/startup-cloud/commit/4185dea) | Add comprehensive tests for student functionality and browser interactions |
| 2026-10-29 | [`3fee516`](https://github.com/Aksh-Agrawal/startup-cloud/commit/3fee516) | sql edit |
| 2026-10-29 | [`7bdcfba`](https://github.com/Aksh-Agrawal/startup-cloud/commit/7bdcfba) | Implement student-first assessment platform workflow |
| 2026-10-30 | [`7e2c786`](https://github.com/Aksh-Agrawal/startup-cloud/commit/7e2c786) | Implement comprehensive migration repair tests and enhance product reconciliation workflows |
| 2026-10-30 | [`911e313`](https://github.com/Aksh-Agrawal/startup-cloud/commit/911e313) | feat: Implement student profiles management component with CRUD operations |
| 2026-10-30 | [`2dc612f`](https://github.com/Aksh-Agrawal/startup-cloud/commit/2dc612f) | feat: Implement durable removal operations and enhance device operation lifecycle |
| 2026-10-31 | [`1182e67`](https://github.com/Aksh-Agrawal/startup-cloud/commit/1182e67) | feat: add AssessmentDeviceStatus component for managing device delivery states |
| 2026-10-30 | [`21b7894`](https://github.com/Aksh-Agrawal/startup-cloud/commit/21b7894) | feat: enhance account devices and student home components with logout functionality and improved status displays |
| 2026-10-31 | [`31e6aab`](https://github.com/Aksh-Agrawal/startup-cloud/commit/31e6aab) | feat: add device history endpoint and improve error handling for profile content authorization |
| 2026-10-31 | [`f3014d1`](https://github.com/Aksh-Agrawal/startup-cloud/commit/f3014d1) | Add content lifecycle verification tests with Playwright and Axe |
| 2026-11-03 | [`e1dd696`](https://github.com/Aksh-Agrawal/startup-cloud/commit/e1dd696) | fix: update import paths in next-env.d.ts to use dev types |
| 2026-11-03 | [`0fcc906`](https://github.com/Aksh-Agrawal/startup-cloud/commit/0fcc906) | chore: remove unwanted temporary pdf test artifacts and ignore tmp directory |
| 2026-11-03 | [`16dacd8`](https://github.com/Aksh-Agrawal/startup-cloud/commit/16dacd8) | feat(ui): implement identical PySide6 / Qt Quick frontend inside startup-cloud/ui_qt |
| 2026-11-03 | [`28f3f2e`](https://github.com/Aksh-Agrawal/startup-cloud/commit/28f3f2e) | feat: Implement mobile upload API and Quick Add feature |
| 2026-11-03 | [`c4e8957`](https://github.com/Aksh-Agrawal/startup-cloud/commit/c4e8957) | fix: update Dockerfile to include requirements.txt and install additional dependencies |
| 2026-11-03 | [`663fef6`](https://github.com/Aksh-Agrawal/startup-cloud/commit/663fef6) | feat: add requestPairingCode method to SettingsController and update pairing code prompt in AccountDevices component |
| 2026-11-03 | [`06887a3`](https://github.com/Aksh-Agrawal/startup-cloud/commit/06887a3) | feat: enhance create_session to fallback to primary active profile link if local_profile_id is not provided |
| 2026-11-03 | [`eb0d8e8`](https://github.com/Aksh-Agrawal/startup-cloud/commit/eb0d8e8) | feat: enhance mobile upload session handling with improved error logging and profile validation |
| 2026-11-03 | [`46077f1`](https://github.com/Aksh-Agrawal/startup-cloud/commit/46077f1) | feat: add PUBLIC_FRONTEND_URL configuration for mobile QR upload and enhance validation in production |
| 2026-11-03 | [`932ff5a`](https://github.com/Aksh-Agrawal/startup-cloud/commit/932ff5a) | feat: add endpoint to download sample JSON question pack and enhance upload handling with improved validation and error reporting |
| 2026-11-10 | [`30d2af7`](https://github.com/Aksh-Agrawal/startup-cloud/commit/30d2af7) | Add student analytics dashboard and recovery views |
| 2026-11-10 | [`88bf239`](https://github.com/Aksh-Agrawal/startup-cloud/commit/88bf239) | Ship practice setup, study streams, and numerical answers |
| 2026-11-10 | [`fdb533b`](https://github.com/Aksh-Agrawal/startup-cloud/commit/fdb533b) | Fix backend CI lint and PostgreSQL client setup |
| 2026-11-10 | [`b5aa031`](https://github.com/Aksh-Agrawal/startup-cloud/commit/b5aa031) | Install Qt test dependencies in cloud CI |
| 2026-11-11 | [`757d959`](https://github.com/Aksh-Agrawal/startup-cloud/commit/757d959) | Redesign student portal and compact mobile navigation |
| 2026-11-11 | [`b74ebce`](https://github.com/Aksh-Agrawal/startup-cloud/commit/b74ebce) | Clarify the practice return button label |
