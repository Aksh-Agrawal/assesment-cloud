# Authentication and account recovery repair

22 November 2026. **AUTHENTICATION RECOVERY: PARTIALLY READY.** Local changes only;
production release is NOT READY and has not been approved. No live passwords,
sessions, schemas, grants, RLS policies, deployments or Git branches were changed.

## Verified diagnosis

Read-only aggregate SQL against project `zauazasjyylluogrxkjw` reconfirmed:

| Observation | Result |
| --- | --- |
| Production revision | `20261117_01` |
| Accounts / active accounts | 16 / 16 |
| Password credentials / structurally valid credentials | 16 / 16 |
| StudyProfiles | 30 |
| Noncanonical account emails | 0 |

The structural check was performed inside SQL and returned counts only: PBKDF2
SHA256, 600,000 iterations, 16-byte salt and 32-byte digest. No password, hash,
session token or database credential was retrieved into the report. Structural
validity does not prove that a supplied password matches.

**Confirmed recovery cause:** the inspected custom student auth has registration,
login and logout but no password-reset workflow. Supabase Auth passwords/reset
tokens cannot recover these custom accounts. Recovery now has its own endpoints.

**The production login root cause remains unconfirmed.** No real-account password
was requested or tested. Deployed `/health`, `/ready` and `/openapi.json` could not
be retrieved from this environment (including the independent web fetch). Do not
describe a migration or credential fault as the proven production login cause.

| Suspected cause | Evidence and disposition |
| --- | --- |
| Missing/corrupt credentials or disabled accounts | Aggregate checks rule out missing rows, malformed hashes and disabled accounts for the observed 16 accounts. Password correctness remains unknown. |
| Password verification | Disposable correct-password login passes; incorrect, unknown and disabled identities fail. Existing passwords retain whitespace. No password trimming or credential replacement occurs during login. |
| Database target | Ignored local backend configuration identifies the intended project. Read-only local driver connection failed with `OperationalError`; no raw connection exception was printed. Deployed `DATABASE_URL` is not visible/verified. |
| Frontend proxy | Local web configuration uses a localhost backend and origin, appropriate only when those local services are available. Server `API_URL` takes precedence over `NEXT_PUBLIC_API_URL`. Actual production values need operator verification. |
| Origin/CSRF | Exact configured origin is required for browser mutations. Wrong/missing frontend origin or an origin containing a trailing slash can reject requests; do not disable CSRF to repair configuration. |
| Cookie/session | HttpOnly, SameSite=Lax, production Secure, path `/`; proxy preserves Set-Cookie. Stable production `ADMIN_AUTH_SECRET` is required on every instance/restart. Development without this secret intentionally invalidates sessions between process starts. Production configuration has not been inspected. |
| Schema/readiness | `render.yaml` uses `/ready`. Checked-in HEAD expects `20261120_02`; dirty Phase 6 expects `20261122_03`. Both report outdated against observed `20261117_01`. This is a verified source/schema incompatibility if either source is deployed, not proof of the deployed revision. Login itself does not consult readiness. |

Preserve distinct errors: 401 credentials/session, 403 origin, 429 throttle, 502
unreachable API, 503 configuration/database/readiness. Proxy tests verify that a
database/backend 503 is never converted into an invalid-password 401.

## Account preservation and token storage

No new migration is needed. The existing `student_sessions` table already stores
an owner ID, opaque capability hash and expiration, with an account index. Normal
login hashes remain unchanged: HMAC-SHA256 over `student:` plus the random token.

Recovery reserves non-hex prefix `r` in the same 64-character hash column and uses
the distinct `student-password-reset:` HMAC purpose. The remaining 63 hex digits
provide 252 bits of hash output. Raw tokens have 256 bits of secure randomness.
An ordinary login lookup can never match a recovery row, including after an
application rollback. Recovery tokens cannot be used as login cookies, and login
cookies cannot reset passwords. The session table now stores both explicitly
distinguishable capabilities; operational session counts must distinguish `r%`
from ordinary sessions when they intend to count logged-in sessions only.

Successful reset changes only the existing account's password credential and
deletes that account's session/reset rows. Account IDs, timestamps, StudyProfiles,
attempts, answers, analytics evidence, resources, library selections and linked
devices are not rewritten. Device credentials and account-device links remain
valid; student web sessions must sign in again. No Supabase Auth migration occurs.

Account row locks serialize login credential verification/session creation,
operator replacement and resets. The reset rechecks and atomically deletes its
unexpired capability after obtaining that lock. Sibling/replayed tokens lose
authorization. Both hash namespaces are revoked together after success.

## Backend and frontend implementation

| Endpoint | Behavior |
| --- | --- |
| `GET /api/v1/student/auth/recovery` | Reports whether a delivery adapter is configured; never reports an account's existence. |
| `POST .../auth/forgot-password` | Email only; generic 202 for known, unknown, disabled, missing-credential and account-throttled identities. No usable token in the response. |
| `POST .../auth/reset-password` | Token, password and confirmation only; rejects extra account/email fields. Returns 400 for expired/used/unknown capabilities, validates matching 12–256 character passwords, clears caller's login cookie after success. |

Default expiry is 900 seconds, configurable with `PASSWORD_RESET_TTL_SECONDS`
(60–1800). Existing middleware now limits both recovery POST paths to 20 per
minute per peer/path. At most three unexpired recovery capabilities per account
are issued across workers, serialized by the account row lock; throttled account
responses remain generic. Expired recovery rows are pruned on issuance. In-memory
IP limits are per process; deployment edge throttling remains advisable for global
limits. The proxy's shared peer address can share a rate bucket across students;
do not trust arbitrary forwarded IP headers as a workaround.

URLs use configured `PUBLIC_FRONTEND_URL`, never request Host/Origin, with tokens
in a URL fragment. Credentials/query/fragment in the configured base URL are
rejected. The browser removes the fragment immediately, keeps it only in memory,
and POSTs it in JSON. No query-token links, browser persistent storage or third
party recovery scripts are introduced. Refreshing the stripped URL requires
reopening the email link. Responses remain no-store and validation omits inputs.

`/forgot-password` and `/reset-password` are public student routes; login links
to recovery. The UI explains when email delivery is unavailable, validates
confirmation, displays invalid links/errors, and returns to login after success.
It reuses the current auth styling. Rendered Edge/WCAG acceptance remains blocked.
The API proxy now rejects malformed backend origins/embedded credentials/path
prefixes before forwarding passwords, while preserving upstream statuses/cookies.

## Email delivery gate

**No real reset email has been sent or accepted in this task.** Delivery defaults
to disabled. Without a verified adapter, request responses stay generic, no token
is issued, and the UI directs students to operator-assisted recovery.

The optional SMTP adapter requires STARTTLS with certificate verification,
authentication and all of:

```
RECOVERY_SMTP_HOST
RECOVERY_SMTP_PORT=587
RECOVERY_SMTP_USER
RECOVERY_SMTP_PASSWORD
RECOVERY_SMTP_FROM
PUBLIC_FRONTEND_URL
PASSWORD_RESET_TTL_SECONDS=900
RECOVERY_EMAIL_VERIFIED=false
```

An operator must first validate the real provider, sender authorization, TLS,
delivery and trusted frontend URL using a controlled staging mailbox. Only after
that independent provider test may they approve `RECOVERY_EMAIL_VERIFIED=true`.
Do not set it merely to expose the UI. Unit/HTTP adapters are synthetic test
functions and prove no real-provider delivery. SMTP executes after the generic
HTTP response, using its own cleanup session to reduce provider-latency disclosure.
Failed delivery deletes its capability when the database is available; otherwise
it expires shortly. Provider errors/links/credentials are not logged. This is a
small best-effort background task, not a durable mail queue: process loss can
require a new request after expiry.

## Administrator-only operator procedure

Only an authorized administrator on a trusted operator host may use the direct
database command. There is no public recovery-administrator endpoint, and a staff
or teacher cookie does not grant this capability. Restrict database credentials
and host access to authorized operators; existing broad runtime grants remain
separate security debt and were not changed.

1. Verify ownership through an independent established channel. An email string,
   knowledge of an account UUID or possession of a linked device alone is not an
   ownership check. Record the administrator approval separately without secrets.
2. Obtain the original account ID and email through approved read-only inspection.
   Set `DATABASE_URL` using the operator's secret facility. Do not paste it into
   logs, arguments, reports or shell history. The tool has no default database.
3. Inspect exactly that account first, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m backend.tools.recover_student_account --account-id <original-account-uuid> --email <verified-email> --dry-run
```

4. Review the identified active account, credential presence, profile and
   capability counts. If identity does not match, stop. Dry-run rolls back and
   changes no records.
5. **Only with explicit approval for that account/password change**, run:

```powershell
.\.venv\Scripts\python.exe -m backend.tools.recover_student_account --account-id <original-account-uuid> --email <verified-email> --apply --ownership-verified
```

6. Use an interactive terminal; confirm the exact account ID and enter the new
   password twice at hidden prompts. No password argument/environment input is
   supported. Insecure terminal echo fallback is refused. All sessions and reset
   tokens for the intended account are revoked in the same transaction.
7. Have the owner sign in securely, inspect their existing profiles/history, and
   record the outcome without password/token values. No production apply command
   was run during this repair.

## Verification and evidence

Counts below refer to separate executions, not an aggregate Phase 1–6 total.

| Gate | State | Evidence |
| --- | --- | --- |
| Focused recovery/schema/CI-guard regressions | PASSED locally / PostgreSQL BLOCKED | Final combined invocation: 52 passed, 1 PostgreSQL skip; `artifacts/auth-repair/regression.xml`. Includes concurrency, synthetic SMTP TLS enforcement and populated-record preservation on SQLite. |
| Complete frontend unit suite | PASSED locally | 79 passed, 0 skipped; `artifacts/auth-repair/frontend.log`. Includes actual recovery-component handlers, Strict Mode token retention and non-JSON infrastructure error handling. |
| TypeScript / lint | PASSED locally | Final affected-source command exited 0; logs: `artifacts/auth-repair/typecheck.log` and `lint.log`. |
| Ruff | PASSED locally | Final check of backend application, operator command and new recovery tests exited 0. |
| Mandatory real HTTP | BLOCKED | `test_password_recovery_http.py` did not complete its TestClient run within 45 seconds; `artifacts/auth-repair/http.log`. Zero HTTP cases accepted. |
| Connected PostgreSQL 17 and runtime-role | BLOCKED | No disposable local administrator URL / reachable PostgreSQL; production was never used for destructive fixtures. |
| Rendered Edge desktop/tablet/mobile | BLOCKED | Launch failed before any page observation: Edge `80070005` and named-pipe errors. No rendered screenshots or traces claimed. |
| Full production build | BLOCKED | Default Turbopack attempt exceeded 60 seconds. A final webpack build compiled and typechecked successfully, then exited 1 on Windows `EPERM` creating `/quick-add` prerender output. `artifacts/auth-repair/build-final.log`, `build-result.json`. This is not a passed build. |
| Hosted Actions / real provider / staging | NOT RUN | Publishing approval still absent. No actual run URL exists. |

`test_password_recovery_schema.py` migrates a disposable database to the actual
deployed revision, seeds 21 domain tables, and checks every existing non-auth row
after reset, including archived-profile attempts, unclaimed legacy evidence,
saved/selected content and device links. Its connected PostgreSQL variant is
mandatory in the guarded CI runner. It also races sibling tokens on independent
connections. In-memory/direct tests are not a replacement for connected gates.
The new HTTP suite exercises real CSRF/rate limits, reset/replay, cookie revocation,
validation redaction and subsequent login. `platform.browser.mjs` now requires the
new recovery rendered suite, which captures screenshots/traces/errors and checks
1440/1024/390px, keyboard return navigation and axe. Those browser API fixtures are
explicitly separate from real HTTP acceptance. Backend tests are auto-discovered
as mandatory by the existing skip/deselection-rejecting CI runner.

The skipped node is
`backend/tests/test_password_recovery_schema.py::test_recovery_at_deployed_revision_preserves_populated_domain[postgres]`;
reason: `Disposable local WORKFLOW_TEST_ADMIN_URL required`. No test in the
focused invocation was intentionally deselected. The four new real-HTTP cases
were attempted separately under a 45-second subprocess bound and accepted zero
cases. HTTP source exists for CI; its existence is not evidence of passing CSRF
or rate-limit behavior in this environment. No real-provider delivery was tested.

Source review covered the 20 files below. No production credential patterns,
private keys, binary payloads or unexpectedly large new files were found. Test
passwords, tokens and sender identities are explicitly synthetic; ignored local
environment files were neither modified nor staged. This scoped check does not
replace a refreshed full Phase 6 publication review. Generated authentication
build type paths were removed from project configuration after the build attempts.

| Area | Changed files (relative to repository root) |
| --- | --- |
| Backend configuration/routing | `backend/app/config.py`, auth additions only in already-dirty `backend/app/main.py`, `backend/app/api/routes/student.py` |
| Backend services | `backend/app/services/student_auth.py`, new `backend/app/services/password_recovery.py` |
| Operator command | New `backend/tools/recover_student_account.py` |
| Backend regressions | New `backend/tests/test_password_recovery.py`, `test_password_recovery_schema.py`, `test_password_recovery_http.py` |
| Frontend routes/forms | `web/app/[[...route]]/page.tsx`, `web/components/student-portal.tsx`, new `web/components/student-password-recovery.tsx` |
| Proxy/error handling | Auth validation additions only in already-dirty `web/app/api/student/[...path]/route.ts`; response handling only in already-dirty `web/lib/student-api.ts` |
| Frontend regressions | New `web/tests/password-recovery.test.mjs`, `password-recovery.browser.mjs`; `web/tests/student.test.mjs`, `web/tests/platform.browser.mjs` |
| Documentation | This report; stale-manifest notice in `docs/PHASE6_HOSTED_VERIFICATION_REPORT.md` |

Run locally in the repository root (Node commands run from `web`):

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini heads
.\.venv\Scripts\python.exe -m pytest backend/tests/test_password_recovery.py backend/tests/test_password_recovery_schema.py -q -rs
.\.venv\Scripts\python.exe -m pytest backend/tests/test_password_recovery_http.py -q
cd web
npm test
npm run typecheck
npm run lint
npm run build
npx playwright install msedge
# Start the isolated browser server as specified in .github/workflows/ci.yml.
node tests/password-recovery.browser.mjs
```

Use the guarded `backend.tools.verify_database_phase1` workflow for connected
PostgreSQL acceptance; never put the production URL into test variables. Do not
relax the skip requirement to accept an unexecuted PostgreSQL or HTTP case.

## Source and production compatibility

Cloud HEAD is `6f68a0fba78cd43b1cf544b3762ae6f3995ce4d0`, branch
`phase1-db-verification`, plus substantial intentional uncommitted Phase 2–6.1
work and this repair. Alembic has one head `20261122_03`; its parent chain through
`20261122_02`, `20261122_01`, `20261120_02`, `20261120_01`, `20261117_01` is intact.
This repair adds no migration and does not change `/ready` policy. No Git staging,
commit, push, master modification or device-repository change occurred.

Recovery services and operator command use only identity columns available at
`20261117_01`. A narrow backport is possible without deploying the entire new
migration chain, **provided its base is the actual verified deployed source with
a readiness policy compatible with that schema**. The exact deployed SHA and
configuration remain required evidence. Do not deploy the complete dirty tree as
an emergency hotfix, and do not weaken full Phase 6 readiness to pretend schema
compatibility. If Phase 1 readiness was already deployed, assess that separately;
it is not authorization to run any production migration.

Narrow changes to review on an isolated approved hotfix checkout:

- New recovery service, operator tool and recovery tests.
- `config.py` recovery settings, `student_auth.py` account locking, `student.py`
  recovery models/endpoints; only recovery initialization and rate-limit additions
  from `main.py` (that file contains unrelated intentional Phase 6 work).
- New frontend recovery component, catch-all public routes and login link; only
  the auth-origin validation hunk from the already-dirty student proxy and
  non-JSON response handling hunk from the already-dirty student API helper.
- Recovery frontend tests/browser wiring and this report. Preserve existing
  verification work; never stage the entire dirty tree for a narrow hotfix.

## Safe rollout and rollback

1. Obtain actual deployed backend/frontend source SHAs and sanitized configuration
   identities from the operator: database project, HTTPS web origin, backend API
   origin, readiness expectation, stable shared auth-secret presence (not value).
2. Reproduce the actual failing login in staging with a disposable known account.
   Observe HTTP status, Set-Cookie and subsequent `/me`, with password/token/body
   redaction. Establish the production login cause before claiming it repaired.
3. Prepare an isolated hotfix from that verified compatible base. Backport only
   the reviewed narrow changes above. Re-run schema-baseline, PostgreSQL 17,
   runtime-role, full HTTP, frontend/build and rendered browser gates there.
4. Review backups/restoration and the diff. No schema migration is necessary for
   recovery. Keep email disabled until a real provider test is independently
   approved. Obtain explicit commit/push and deployment approval separately.
5. After approved deployment, check `/health`, `/ready`, recovery availability,
   disposable sign-in/reset/replay and unchanged profile/history access. Monitor
   401/403/429/502/503 separately without credentials or reset links in telemetry.
6. Roll back application/frontend to the verified compatible base if error rates,
   cookie/Origin failures, identity mismatches or readiness regressions appear.
   Do not reset or downgrade production, restore stale password hashes, recreate
   accounts, resurrect revoked sessions or touch assessment evidence. Existing
   password format stays compatible; legitimately reset passwords remain valid.
   Old application code cannot authenticate `r` recovery rows, which expire.

Remaining blockers: exact production login cause and deployed SHA/configuration;
PostgreSQL 17/runtime-role/concurrency evidence; mandatory HTTP completion; Edge
screenshots/traces and accessibility acceptance; complete build/hosted CI; real
email-provider test; staging acceptance; operator deployment approval. The prior
hosted publication manifest predates this repair and must be refreshed/reviewed
before any authorized publication. No release readiness is claimed.
