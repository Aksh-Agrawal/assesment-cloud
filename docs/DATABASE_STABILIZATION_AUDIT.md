# Questraa — Phase 1 database stabilization

Audit date: 20 November 2026. Project: `assessment-cloud` / `zauazasjyylluogrxkjw`.

**PHASE 1 - DATABASE STABILIZATION: READY (software verification; production rollout not applied)**

Latest publication and actual GitHub Actions results are in section 15. Section 14 is the historical preparation snapshot.

Repository improvements and executable regression coverage were published with the user's explicit authorization on branch `phase1-db-verification`, in [PR #2](https://github.com/Aksh-Agrawal/startup-cloud/pull/2). Production was inspected read-only during the original audit. No production migration, credential change, deployment, record reassignment, score correction or deletion was performed. No merge or Pi change was performed. Production rollout still requires separate approval.

## 1. Evidence and scope

- Cloud checkout: `C:\folder\mainfolder\startup-cloud`, branch `master`, initially clean at `508f68894250fdc8ac74df9cbdfa2bdc5f0fe6ed`. GitHub's `master` endpoint returned the same commit. Therefore the starting migration files are the files in that GitHub revision.
- Device checkout: `C:\folder\mainfolder\startup`, clean at `f3459e75a7d55d4ab6b0f8016b119add44660de3`; inspected read-only. No device configuration or application files were changed.
- Read workspace/repository `AGENTS.md`; the frontend-specific instructions do not require a browser audit for this backend-only change. No frontend files changed.
- Inspected models, session construction, Alembic environment/revisions, attempt upload, browser practice/history, profile links, library/delivery, private uploads, mobile capabilities, institute services, storage, shared scoring/reliability, and existing tests/contracts/runbooks.
- Supabase catalog inspection: PostgreSQL **17.11**, **37 public tables**, including Alembic's bookkeeping table; **36 ORM tables**, **277 public columns**. A comparison of compiled model column types/nullability against the live catalog found **zero column differences**. Constraints, indexes, immutable triggers, RLS and grants were inspected separately. This is not a claim that Alembic's autogenerator compares every policy or trigger.
- Performance advisor: **19 unindexed-FK notices**, **7 unused-index notices**. Security advisor: **zero notices**. Independent checks are below.

Exact read-only counts, rather than estimated `n_live_tup` values:

| Entity | Count |
|---|---:|
| Question sets / packs / content versions | 721 / 721 / 721 |
| Student-library publication rows | 711 |
| Attempts / responses | 83 / 1,145 |
| Browser practice sessions | 74 |
| Study profiles | 30 |
| Library selections / saved items | 26 / 7 |
| Mobile upload sessions | 10 |

Ownership remains 68 owned web attempts, 7 owned device attempts, and 8 explicitly unclaimed legacy device attempts. Of the responses, 987 have answers, verdicts and confidence; **158 are valid skips with null answer, confidence and verdict**. Eight of the answered observations explicitly use `unrated`. Neither skips nor explicit `unrated` should be described as lost confidence.

## 2. Existing architecture and authoritative responsibilities

| Domain | Entities and responsibility |
|---|---|
| Student identity | `StudentAccount` is the product account, not a Supabase Auth user. Password credentials are separate; hashed student sessions identify the account. `StudyProfile.account_id` owns a learning identity. Composite profile/account FKs prevent mixing owners. Archival retains history. |
| Devices and pairing | `Device`, pairing sessions and device credentials establish transport trust. `AccountDeviceLink` records current product ownership and retained revocation history. `ProfileDeviceLink` binds one local profile to a StudyProfile. `ProfileLinkSession` is a one-use, expiring pairing capability. Transport authentication alone does not grant profile-content access. |
| Educational content | `QuestionSet` is logical content identity, account ownership and archival. `ContentVersion` holds versioned source bytes and editorial state. `QuestionPack` is immutable published artifact metadata, hash, size and storage key. The unique set/version key resolves an exact published version. |
| Library and delivery | `StudentLibraryPublication` controls public discovery per pack. `SavedLibraryItem` is account-level collection membership. `LibrarySelection` grants a profile practice eligibility for a logical set, using `latest_available`. `ProfileContentDelivery` is a revision-bound install/remove operation for a selection and profile link. |
| Assessment | `PracticeSession` is a durable browser draft with pinned content snapshot, progress and revision. `Attempt` is the common completed evidence identity; `device_attempt_id` is its globally unique external UUID for both web and Pi. `AttemptResponse` is unique per attempt/question. Legacy local `profile_id` is not account ownership. |
| Knowledge and recovery | Knowledge/recovery/retention/exam-strategy services derive projections from owned attempts and pinned evidence. They are not separate completed-attempt stores. Browser recovery metadata lives in the practice snapshot; `RecoveryDismissal` stores profile preferences. Topic taxonomy is currently embedded in pack JSON. |
| Institutes | Institutes, staff memberships, student memberships/invitations, groups, assignments and recipients scope optional institutional work. `InstituteAssignment.pack_id` pins the assigned version. The older `Assignment` is a device-content distribution grant, with a distinct purpose. |
| Mobile import/storage | `MobileUploadSession` binds hashed QR capabilities to account/profile/device/link, processing state, candidates and source object metadata. Objects live in private `assessment-packs`; published content uses hash-addressed keys. `SoftwareRelease` describes device release artifacts, independently of question publication. |

### Library source-of-truth mapping

| Concept | Source of truth and interpretation |
|---|---|
| Ownership | `QuestionSet.owner_account_id`; null means staff/publicly managed, not automatically discoverable. |
| Published version | `ContentVersion.pack_id` links its immutable bytes to `QuestionPack`; set/version must agree. Unique pack set/version and unique content-version pack references prevent duplicate identities. |
| Discoverability | Active pack + unarchived QuestionSet + published ContentVersion + enabled publication for public content; private content is available only to its owner. `discoverable`/`latest_packs` implement this. |
| Saved status | `(account_id, set_id)` in `SavedLibraryItem`, independent of practice selection. |
| Profile practice | One `LibrarySelection` per `(study_profile_id, set_id)`, active and owned by the account. |
| Pi delivery | One delivery per `(selection_id, link_id)`, with operation, revision and acknowledged exact pack ID. A receipt is not an installation. |
| Removal/archival | Selection removal requests delivery removal; it does not delete attempts or bytes. Revoked links retain historical rows. Archived content disappears from discovery; pinned practice/history evidence remains. Publication rows may legitimately remain for archived versions. |

These responsibilities are complementary. No entities were merged. Pack IDs and hashes were not rewritten. No FK from historical attempts to current catalog rows was added: a legacy offline attempt may legitimately refer to content absent from the cloud catalog.

## 3. Verified problems, severity and fixes

| Severity | Finding | Resolution |
|---|---|---|
| High, data availability under failure | `publish_pack_bytes` unlinked the canonical destination after any database failure. A losing concurrent publisher could delete bytes already referenced by another committed publisher. | Retain hash-addressed canonical files on failure; roll back DB and clean only the temporary file. Regression simulates a competing publisher's canonical file and failed commit. Unreferenced objects require reference-aware reconciliation later. The Supabase/admin publication path already uses the safer retain-on-failure approach. |
| Medium, integrity parity | ORM-created SQLite schemas omitted `ck_attempt_source` and `ck_attempt_ownership`, although Alembic/PostgreSQL already had them. | Added both to model metadata; the new SQLite migration installs the guards too. No ownership inference or backfill. |
| Medium, database guard gaps | APIs validate timing/confidence/skip state, but direct DB writes could store negative timings, invalid confidence or a skip with grading evidence. | Added five named checks, preserving nullable answered legacy observations. Existing live data passed these predicates before implementation. |
| Medium, SQLite migration reliability | SQLite reflection missed names and `ON DELETE RESTRICT` on some older inline FKs. Rebuilding attempts would otherwise weaken FK definitions and break older downgrade paths. | New migration explicitly preserves those attempt FKs and repairs the inline institute FK on practice sessions. No applied migration files were rewritten. Upgrade/model comparison and older migration regression tests exercise this. |
| Medium, growth/performance | Selected ownership and reverse-reference lookups lacked usable leading indexes; ordered profile history required a separate sort. | Added 12 targeted FK indexes plus one ordered-history index. No index removed. |
| Low, operational visibility | No single aggregate preflight checked current ORM structure, expected revision and key cross-entity invariants without printing student evidence. | Added `python -m backend.tools.database_audit`, requiring an explicit `DATABASE_AUDIT_URL`, using a PostgreSQL repeatable-read/read-only transaction and statement timeout. |

No actual duplicate results, broken live ownership, invalid skip rows, bad timing, mismatched version links or cross-profile deliveries were found. These changes prevent failures and improve readiness; they are not a data-repair job.

## 4. Migration compatibility

| Layer | Observed starting state | Interpretation |
|---|---|---|
| Local and GitHub source | Same commit; one Alembic head, `20261117_01` | No branch divergence at the audit start. |
| Live `alembic_version` | `20261117_01` | Matches the starting source head. |
| Supabase migration history | 15 timestamped entries, from bootstrap/private-access hardening through recovery dismissals | A separate management-plane ledger, not Alembic's revision graph. Some Alembic-era changes lack individual entries here. |
| Actual live schema | Mobile uploads, 64-character answers, unlink fields and recovery dismissals present; inspected constraints/indexes match their intended starting definitions | Do not replay old DDL or reset/stamp the database just to make ledger counts agree. |
| New repository head | `20261120_02`, after `20261120_01` | Pending locally; production remains `20261117_01`. `/ready` expects the new head after code deployment. |

New revisions:

1. `20261120_01_database_indexes.py`: additive indexes, definition checks for prebuilt indexes during online upgrades, repeat-safe creation, reversible drops.
2. `20261120_02_assessment_guards.py`: duration >= 0, completion >= start, response time >= 0, confidence in the existing vocabulary or null, and no confidence/verdict on skipped responses. PostgreSQL installs `NOT VALID` checks then validates them in the migration transaction. Invalid history causes failure and rollback, never automatic correction. SQLite uses tested table-copy migrations preserving rows and inline FKs.

Re-running `alembic upgrade head` is supported. Arbitrarily running the constraint DDL twice outside Alembic is not supported or required. Keep Alembic as the migration owner. Do not apply these revisions through both Alembic and Supabase migration tools independently.

## 5. All 19 FK advisor findings

All added indexes are ordinary, nonunique B-trees. Their exact names and column order are listed in the migration's `INDEXES` tuple and mirrored in the models.

| Advisor table / FK columns | Decision and query justification |
|---|---|
| `institute_assignment_recipients.membership_id` | Add reverse membership index; recipient membership joins/consent-scoped evidence and parent FK checks are not covered by the assignment-leading PK. |
| `institute_assignments.created_by_staff_id` | Defer: one assignment; queries are institute-scoped, existing institute index applies. Staff deletion is not routine. Revisit with real growth. |
| `institute_assignments.pack_id` | Defer: one assignment and immutable referenced packs; no measured reverse-pack workload. |
| `institute_group_members.membership_id` | Add reverse membership index; membership/group lookups cannot efficiently use the group-leading PK alone. |
| `institute_invitations.created_by_staff_id` | Defer: one invitation; capability lookup uses unique code hash, not staff ID. |
| `institute_memberships.(study_profile_id, student_account_id)` | Retain existing profile and account indexes. Profile ID is globally unique in the parent; the profile-leading child index already narrows the FK check. No redundant composite added solely to satisfy the advisor. |
| `library_selections.set_id` | Add; content archival and upload/selection lookup filter by set. Existing profile/set uniqueness does not lead with set. |
| `library_selections.(study_profile_id, student_account_id)` | Retain `(student_account_id, study_profile_id)`; both equality predicates are supported despite reversed advisor ordering. Profile-leading unique selection index also exists. |
| `mobile_upload_sessions.link_id` | Add; lookup/revocation authorization and parent-link reference checks. |
| `mobile_upload_sessions.student_account_id` | Add; account-scoped session access and FK checks lacked an account-leading index. |
| `mobile_upload_sessions.(study_profile_id, student_account_id)` | Retain existing profile index; globally unique profile identity already narrows the check. Avoid another overlapping composite. |
| `practice_sessions.pack_id` | Add; exact-pack draft references and FK checks grow with durable practice history. |
| `practice_sessions.(study_profile_id, student_account_id)` | Retain `(student_account_id, study_profile_id, status)`. Measured live EXPLAIN uses it for the two ownership predicates. |
| `profile_content_deliveries.acknowledged_pack_id` | Add; reverse installed-pack references and FK checks. Keep existing link index and selection/link uniqueness. |
| `profile_device_links.(study_profile_id, student_account_id)` | Add owner index; profile/account list/reconciliation and FK validation lacked a full owner-leading path. |
| `profile_link_sessions.device_id` | Add; device linkage/revocation lookup and FK checks. Code-hash uniqueness serves another access pattern. |
| `profile_link_sessions.(study_profile_id, student_account_id)` | Add; account/profile linking sessions and FK checks. |
| `question_sets.owner_account_id` | Add; private upload listing/ownership filtering and account FK checks over 721 logical sets. |
| `saved_library_items.set_id` | Add; reverse set references/archival. Its PK begins with account, not set. |

Additional index: `attempts(study_profile_id, completed_at, device_attempt_id)` supports bounded recent-history and knowledge-evidence reads with deterministic descending timestamp/UUID ordering. Existing attempt UUID uniqueness, attempt/question uniqueness, content set/version uniqueness and catalog indexes already cover their primary query patterns. No redundant response-attempt index was added: `(attempt_id, question_id)` already leads with `attempt_id`.

Every new index consumes storage/WAL and adds insert/update maintenance. Mobile/link/institute tables are currently small, so these additions primarily support growing authorization and reference paths rather than measured immediate latency gains. The response table gets no new index. No blanket JSON GIN index was added because current services retrieve pinned documents and process them in Python rather than query arbitrary JSON paths.

### Unused indexes retained

The advisor named `ix_institute_staff_memberships_institute_id`, `ix_attempts_profile_id`, `ix_institute_assignment_recipients_study_profile_id`, `ix_attempts_institute_assignment_id`, `ix_practice_sessions_institute_assignment_id`, `ix_mobile_upload_profile`, and `ix_student_sessions_account_id`.

All seven remain. Statistics are workload/reset-window dependent; FK checks, rarely exercised institute workflows, local-profile compatibility and session cleanup still matter. The staff institute-only index may overlap its institute/staff unique index, but removal should follow a representative measurement window. Raw `pg_stat_user_indexes` also showed unused constraint-backed indexes; these must not be dropped on scan counts alone.

## 6. Query performance observations

- Live profile-history EXPLAIN: existing `ix_attempts_study_profile_id` followed by a small quicksort; two returned rows, 2.169 ms execution in this diagnostic sample. This is not a production latency SLO or benchmark.
- Live practice-owner EXPLAIN: `ix_practice_owner_status` handles both account and profile equality; 63 returned rows, 6.293 ms in this sample. This supports deferring the reversed ownership composite.
- Disposable PostgreSQL 17.11, 30,000 synthetic attempts for one profile: without the new ordered-history index, sequential scan + top-N sort, 20.362 ms, 968 shared buffer hits/reads. With the index, backward index scan reads 20 rows without a sort, 0.056 ms, 4 shared buffer hits/reads. Cache/build effects and synthetic distribution mean the time ratio is **not** a production speedup claim; the useful result is the plan shape and bounded reads.
- Production public relations total approximately 10 MB. Current table sizes do not justify a complex mandatory concurrent-index rollout, but growth or continuous write requirements may justify prebuilding concurrently.
- Remaining query debt: `history_view` loads pinned content/profile/set data per attempt; library/selection/upload listing contains per-selection/per-delivery lookups. Knowledge evidence already batches practice/version snapshots, avoiding repeated decoding of the same version in that projection. No broad rewrite was undertaken without query tracing and representative history volume. Pagination, JSON snapshot retention costs and optional normalized concept indexing belong in subsequent measured work.

## 7. Assessment and library integrity

Read-only live checks returned zero for duplicate external attempt UUIDs, duplicate attempt/question responses, invalid ownership states, negative durations/timing, unsupported confidence, mismatched ContentVersion/pack set/version, published versions without packs, publications without published versions, cross-profile/account deliveries, wrong-set acknowledgements and completed practice sessions pointing to the wrong attempt UUID/profile/source. Private content had zero enabled public publications and zero legacy broad device assignments.

| Invariant | Implementation / verification |
|---|---|
| Pi replay | Global external UUID unique constraint; same authenticated device and canonical payload hash acknowledge a retry. Conflicting payload/device is rejected; unique-race loser rechecks the winner. New service regression preserves exact stored rows across replay/conflict. |
| Browser retry | Practice UUID reserves the identity; submission locks/CAS the revision and records a unique completed attempt. Same completed submitted revision returns stored history; a different revision conflicts. New direct-route regression executes actual submission/retry without a network client. |
| Pi/web reconciliation | Browser completion uses its practice UUID as the common external attempt UUID. Device upload rejects an existing browser draft UUID. Pi cache reconciliation uses stable UUIDs and validates the StudyProfile; it does not allocate new cloud IDs. No device code changed. |
| Historical scoring | Browser content snapshot and result snapshot remain pinned. Exact published versions/pack metadata have PostgreSQL immutable-update triggers. Device history uses persisted verdict/score evidence; v1 uploads retain their existing device-trust model. Regression publishes a later changed answer key and verifies old score/review are identical. |
| Archival | History queries allow an owned archived profile; new device-link actions require active profiles. New regression preserves history after archival and denies new device downloads. |
| Unclaimed data | Null StudyProfile with `legacy_unclaimed` is retained; no inference from local profile/server-user strings. Tests cover nullable legacy observations during upgrade and replay. |
| Confidence | Skips are separate from graded and ungraded observations. Missing answered confidence remains nullable, not fabricated. Shared reliability keeps unrated graded evidence separate from skipped/ungraded outcomes. The audit reports explicit observation categories. |
| Publication uniqueness | PK publication-per-pack, unique pack set/version, unique ContentVersion set/version and pack reference already exist. No evidence justified another uniqueness constraint or deduplication pass. |
| Delivery state | Unique selection/link row; operation/revision guards and matching account/profile eligibility; stale acknowledgements are handled in existing lifecycle code. New service regression denies wrong profile, wrong device, revoked link and archived profile. |

Not strengthened retroactively: v1 device correctness is not regraded; not all historical offline question IDs can be foreign-keyed to current cloud content. Numerical v2 uploads validate against the exact delivered version and marking. Clock skew/response timestamps beyond the existing accepted contract were not retroactively constrained.

## 8. Authorization and Supabase security

| Boundary | Observed implementation and result |
|---|---|
| RLS / Data API | All 37 public tables have RLS enabled. No public-table grants to `PUBLIC`, `anon` or `authenticated` were returned. No broadly executable public SECURITY DEFINER functions were found. No invalid public indexes or unvalidated constraints were found. This backend uses application sessions, so adding `auth.uid()` policies would be an incompatible redesign. |
| Runtime role | `assessment_backend` exists, with no superuser, BYPASSRLS, CREATEROLE or CREATEDB. Five live client connections used that role during inspection. This supports actual usage but does not prove every deployed worker/configuration uses it. |
| Backend policy scope | Server policies deliberately admit the backend role across product accounts; tenant isolation is enforced by FastAPI queries. RLS here protects the Data API boundary, not a separate tenant context inside each pooled backend session. |
| Private uploads | Upload read/edit paths select `QuestionSet.owner_account_id == account.id`; new IDs/storage keys are generated server-side. Public discovery excludes another owner's content; direct regression checks isolation. |
| Devices | Active device authentication plus matching local profile, StudyProfile, account and active link are required for profile delivery/history. Legacy assignment download excludes privately owned sets. Revoked links cannot obtain new content through the normal profile endpoint. |
| Institutes | Staff role/institute membership gates access. Aggregate evidence is limited to the institute's active assignments, active consenting members/recipients and pinned assigned versions, with personal practice excluded. Existing service tests check unrelated personal work is excluded. |
| Mobile capability | Hashed high-entropy token; per-use revalidation of account, profile, device, account ownership and profile link. Revocation cancels capability use. Filename is metadata; source storage key is server-generated, never a client path. |
| Storage | One bucket, `assessment-packs`, is private. No storage policies were returned. Backend storage credentials remain server-side; `safe_key` and local resolved-parent checks reject traversal. Source upload object persistence failure is currently tolerated by mobile processing; document durability debt below. |
| Frontend secrets | Tracked web-source search found no Supabase service-role/secret usage. This is not a secret scan of deployed bundles, provider configuration or untracked environment files. No secrets were read out or modified. |

Least-privilege debt: the runtime has broad legacy table-level UPDATE/DELETE grants on attempts/responses/content and broad privileges on `alembic_version`. Immutable triggers pin content identity but do not make all historical answer/score fields append-only. Tenant authorization currently depends on application code as designed. Narrowing these grants needs a separate operator/runtime-role rehearsal, including recovery result-snapshot updates and maintenance tools; no unverified privilege revocation was included in this phase.

## 9. Tests executed and limitations

The final command/result is recorded below. Tests require no live student accounts or production test data.

- SQLite fresh upgrades, upgrades from older revisions, upgrades from deployed `20261117_01`, repeated head upgrades, metadata comparison, index adoption/collision, rollback/re-upgrade, exact legacy evidence retention, constraint/FK checks, direct browser submit retry, version-pinned review, private isolation, archival, device replay and delivery authorization.
- Existing knowledge/recovery/retention/calibration and institute-analytics service tests, storage retry tests, production configuration validation, and read-only Pi/cloud schema parity.
- PostgreSQL 17.11 single-user SQL rehearsal: reconstructed the actual live public column/default/constraint/index/immutable-trigger catalog in an isolated cluster, seeded synthetic unclaimed answers including skipped/nullable legacy rows, applied the new Alembic-generated upgrade SQL, checked evidence equality and seven rejection guards, downgraded to `20261117_01`, and re-upgraded/rechecked. **Passed.** No production rows were copied. Roles/RLS/Storage API and connected application behavior were not simulated by this single-user test.
- PostgreSQL synthetic ordered-history EXPLAIN experiment described above executed successfully in that isolated cluster.
- Ruff on all changed Python files and `git diff --check` are required final checks.

Infrastructure blockers observed, not passed tests:

1. Connected local PostgreSQL clients fail with Windows `10013 / WSAEACCES (Permission denied)` even though PostgreSQL binaries initialize/start. The attempted connected run returned three setup errors before any PostgreSQL test could execute. Full fresh PostgreSQL Alembic-chain and runtime-role tests remain unverified here.
2. FastAPI `TestClient` waits indefinitely in Python 3.14's fallback socket pair/asyncio loop creation; a faulthandler trace confirmed it. The full backend suite was started and stopped at that environmental blocker. Two production-config HTTP tests were excluded from the successful focused run, and the broader HTTP suites remain pending. Direct service/route tests are useful coverage but do not replace middleware/cookie/HTTP authorization verification.
3. WSL reported `Wsl/E_ACCESSDENIED`. No Linux infrastructure was installed and no production/staging database was created to bypass the restriction.

## 10. Production migration and rollback procedure

**Not executed. Obtain explicit approval before touching production.** Use a migration/operator role, a direct or session-pooled TLS connection, and the already provisioned secret environment. Do not run test fixtures against Supabase; some older tests deliberately reset a database and only check that its name contains `test`.

### Local/staging verification commands

Run from the cloud repository in an ordinary terminal with permitted loopback access and a **disposable local** PostgreSQL database named `questraa_phase1_test`:

```powershell
cd C:\folder\mainfolder\startup-cloud
$env:WORKFLOW_TEST_ADMIN_URL = 'postgresql+psycopg://TEST_USER:TEST_PASSWORD@127.0.0.1:5432/questraa_phase1_test'
$env:TEST_DATABASE_URL = $env:WORKFLOW_TEST_ADMIN_URL
$env:DEVICE_REPO_PATH = 'C:\folder\mainfolder\startup'
.\.venv\Scripts\python.exe -m pytest backend/tests tests -q
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini heads
```

`WORKFLOW_TEST_ADMIN_URL` must be local and have CREATEDB for fresh disposable migration fixtures; the restricted-role test additionally needs CREATEROLE. Never supply a production URL. Device integration tests read code from the device checkout and use their own temporary test state; they do not connect to the physical Pi.

The no-network subset is:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest backend/tests/test_database_stabilization.py backend/tests/test_migrations.py backend/tests/test_migration_repair.py backend/tests/test_knowledge_intelligence.py backend/tests/test_institute_analytics_service.py backend/tests/test_production_config.py backend/tests/test_storage_upload_retries.py tests/test_contract_files.py -k 'not multiple_environment and not unexpected_failure' -q
```

If PostgreSQL URLs are unset, PostgreSQL-specific parameter cases skip. Set `DEVICE_REPO_PATH` as above for schema parity. Disabling third-party pytest plugin auto-loading does not bypass the socket restrictions.

### Approved rollout

1. Take a verified database backup and preserve private object storage. Record current revision, table counts, role/RLS state and audit predicates. Rehearse restore on an isolated system; backup presence alone is not restore verification.
2. Populate `DATABASE_AUDIT_URL` securely with the read-only/operator inspection connection and run the command below. Before migration it should report the old revision, pending indexes/checks and zero invalid data. Review any other drift rather than stamping around it. The command compares tables/columns/types/nullability, FK shapes, unique column sets, named checks and expected index names; it is not a complete policy/trigger/default equivalence checker.

   ```powershell
   .\.venv\Scripts\python.exe -m backend.tools.database_audit
   ```

3. For the current small relations, schedule a short write maintenance window. Use a migration URL in `DATABASE_URL`; set bounded lock/statement timeouts for this operator process. The index migration is transactional; regular index builds block writes to each affected table. Check validation also scans tables and ALTER TABLE locks are retained until commit, so the `NOT VALID`/validation split within this one transaction is **not** a zero-downtime promise.

   ```powershell
   $env:PGOPTIONS = '-c lock_timeout=5s -c statement_timeout=120s'
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
   .\.venv\Scripts\python.exe -m backend.tools.database_audit
   ```

4. Verify head `20261120_02`, all five checks validated, every new index valid with the intended ordered columns, retained row counts/invariants and unchanged RLS/grants/storage privacy. `alembic check` alone does not validate policies/triggers or check-expression equivalence. Run isolated-account HTTP/browser retry/device-revocation tests on staging first, then read-only production health/audit checks.
5. Deploy compatible application code only after schema approval/verification. The new `/ready` expectation intentionally rejects the older revision. Record the rollout; do not create fictitious historical Supabase ledger entries.

### Larger tables / concurrent indexes

If table sizes or uptime requirements have grown, prebuild the **13 exact indexes in revision 20261120_01**, one table at a time, using `CREATE INDEX CONCURRENTLY`, outside a transaction, with a migration role. For example:

```sql
CREATE INDEX CONCURRENTLY ix_attempts_profile_completed
ON public.attempts (study_profile_id, completed_at, device_attempt_id);
```

Do not put `CONCURRENTLY` inside Alembic's ordinary transaction. Check `pg_index.indisvalid`/`indisready` and `pg_get_indexdef` for every prebuilt index. If a concurrent build failed, investigate and remove only its confirmed invalid index with `DROP INDEX CONCURRENTLY`, then retry. Never trust `IF NOT EXISTS` as proof of index equivalence. The online migration checks existing column order/uniqueness/predicate but operator review must also check validity, method and sort/operator-class details. After verified prebuilding, run normal Alembic to adopt the indexes and install the checks. For very large assessment tables, split constraint installation/validation into separately reviewed transactions instead of claiming this small-table migration is zero-downtime.

### Failure and rollback

- On a lock timeout or failed CHECK validation, PostgreSQL rolls back the migration transaction. Inspect the actual revision/index state, resolve contention or investigate invalid rows read-only, and retry. Do not delete or coerce historical evidence to force a migration through.
- These additive indexes/checks do not change existing accepted rows or response formats. However, the previous application expects exactly `20261117_01` and its `/ready` rejects the new head. A code-only rollback with the new schema must not be treated as a healthy rollback: retain maintenance mode until a compatible application is deployed or the separately approved schema rollback to `20261117_01` completes.
- If schema rollback is necessary and separately approved, during a write window run `python -m alembic -c backend/alembic.ini downgrade 20261117_01`. Only these two new revisions are removed; data columns/tables/answers remain. Check counts/evidence and application readiness afterward. Do not downgrade past that revision: older revisions have data-preservation guards and different contracts.
- For large indexes, normal Alembic rollback is not concurrent. Review an out-of-transaction `DROP INDEX CONCURRENTLY` plan before marking the index revision downgraded; do not combine ad-hoc drops and stamping without reconciling state.
- Local publication rollback now intentionally retains possible orphan hash files. Garbage collection must check all ContentVersion/QuestionPack/software-release references before removing an object. No cleanup job ran here.

## 11. Remaining technical debt

- Complete connected PostgreSQL, restricted-runtime-role and HTTP authorization/middleware verification outside this restricted environment; then perform the separately approved production rollout.
- Narrow legacy server grants and remove migration-table privileges from the runtime after testing maintenance/recovery needs; keep a separate migration role. No public policies should be added.
- Cross-table semantic relationships (ContentVersion set/version versus pack, selection/link account-profile agreement, acknowledged pack's set, mobile session/link ownership) have ordinary FKs plus application guards/audit predicates, not all composite database constraints. Live data was consistent. Future composite guards require proof against real import/admin workflows and careful reference indexes; avoid adding redundant unique keys just for aesthetics.
- Profile deletion of an otherwise unused profile can encounter dependent delivery/mobile/institute rows. Current history deletion guard is useful, but a complete transactional deletion-versus-archive policy needs explicit product retention decisions. Archival is the safe evidence-retaining path. No profile deletion occurred.
- Mobile source-object storage failures can be tolerated while processing continues in memory. Source retention, retry-safe durable import jobs, retention limits and reference-aware orphan cleanup are needed before treating imports as a durable document pipeline.
- Shared subject/chapter creation can race on unique taxonomy rows; errors currently rely on transaction rollback. Consider conflict-aware insertion when concurrent imports become common.
- SQLite application smoke mode does not globally enable FK enforcement. New FK tests explicitly enable it, and PostgreSQL remains production's authority. Globally enabling it needs fixture/cleanup-path changes across the broader suite; it was not silently switched on here.
- Add request/query-count tracing before batching history/listing lookups; monitor storage, JSON snapshot growth, pool usage and connection limits. Current engine has pre-ping, connect timeout, bounded pool/overflow, pool timeout and recycling; no production pool/TLS configuration was changed. Use documented direct/session pooling; transaction-pool prepared-statement behavior requires separate validation.

## 12. Minimum future schema (recommendations only)

No speculative feature tables were created. Every new content entity must retain account ownership and optional profile/institute scope explicitly; never infer tenant identity from filenames, local profile strings or Supabase anonymous JWTs.

| Future capability | Reuse / minimum extension | Ownership, keys, indexes and storage | Historical / Pi compatibility |
|---|---|---|---|
| Multi-format inputs | Reuse current upload publication path for validated final packs. Add `source_assets` for durable original files; `MobileUploadSession` remains a capability/session, not the asset registry. | UUID PK, account FK, optional profile + composite owner FK, MIME, size, SHA-256, private bucket/key, retention state/time; account/created index and optional owner/hash dedup. Files remain outside PostgreSQL. | Existing packs remain immutable. Pi receives validated versioned packs, never arbitrary document paths. |
| Extraction jobs | New `content_import_jobs` referencing source asset, optional initiating mobile session and worker version. | Account ownership through asset; job status, lease/attempt count, error code, timestamps, idempotency key; unique owner/idempotency, status/next-run and source FK indexes. Large raw extraction output belongs in private objects. | Retry/reprocess creates reviewed outputs; it must not overwrite already published content. Extraction runs in cloud, not on Pi Zero. |
| Question draft review | Existing `ContentVersion` can continue holding whole-pack drafts. Add per-question drafts/review events only for item-level editing/provenance requirements. | Asset/job and optional target set FKs, owner/institute scope, source locations, structured candidate JSON, reviewer, revision/decision timestamps; job/status and set/version indexes. Review history append-only. | Publish a new standard pack version; no retroactive edits to attempt evidence. Stable question identity must be designed before cross-version matching. |
| Learning resources | New `learning_resources` reusing source assets, with optional versioned resource records. | Owner, visibility/institute, asset or verified URL, kind/language, licensing, status; owner/status and institute indexes; large media in private objects. | Offline availability is explicit, size-limited and separately manifested. Do not assume a URL is available offline. |
| Concept taxonomy / prerequisites | Reuse embedded topic labels during transition. New versioned `concepts` plus `concept_prerequisites` only when stable semantic IDs are required. | Curated/global or tenant-owned namespace, unique namespace/slug, lifecycle/version; edge PK `(concept_id, prerequisite_id)`, reverse prerequisite index, self-edge check and application cycle detection. | Preserve old labels as historical snapshots; send a versioned optional concept mapping compatible with old packs. |
| Question-to-concept mapping | Add `question_concept_links` after defining versioned question identity. Current questions are JSON entries, not relational rows. | Reference immutable ContentVersion + question ID, concept FK, mapping provenance/version; unique version/question/concept and reverse concept index. Validate question ID membership in the pinned JSON. | No FK to a mutable latest question bank; preserve historical mapping version and permit Pi to ignore optional metadata. |
| Assignment files | Reuse institutes/assignments/recipients and source assets; new `assignment_submissions` and optional file-link rows. | Membership/recipient/profile ownership, assignment FK, immutable submission revision, server submission time, asset FK; unique assignment/recipient/revision, assignment/status and asset indexes. No access to unrelated personal assets. | Separate artifact workflow from Attempt scoring; file availability on Pi is explicit. Existing assignments/attempts remain unchanged. |
| Historical analytics | Reuse Attempt/AttemptResponse, immutable ContentVersion and browser result snapshots. Add versioned projection/checkpoint tables only after measured need. | Key by stable external attempt UUID + projection version; explicit nullable/ungraded/skipped categories, computed timestamp/watermark, profile/time index, idempotent rebuild and lineage to source evidence. | Projections are replaceable; source evidence and scores remain authoritative. Offline aggregation uses the same evidence/denominator contract. |

## References checked

- [PostgreSQL 17 multicolumn indexes](https://www.postgresql.org/docs/17/indexes-multicolumn.html)
- [PostgreSQL 17 CREATE INDEX and concurrent builds](https://www.postgresql.org/docs/17/sql-createindex.html)
- [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security)
- [Supabase FK advisor](https://supabase.com/docs/guides/database/database-linter?lint=0001_unindexed_foreign_keys)
- [Supabase unused-index advisor](https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index)

### Final verification record

The no-network subset command above, with `DEVICE_REPO_PATH` set and PostgreSQL URLs unset, completed with **34 passed, 11 skipped, 2 deselected, 6 warnings in 43.15 seconds**. The skipped cases require connected PostgreSQL; the two deselected cases require the blocked HTTP test-client loop. Warnings include the installed TestClient dependency deprecation, SQLite reflection notices and a device marker under the backend pytest configuration; no warning was counted as a passed test.

Ruff on all seven changed/new Python files: **All checks passed**. `git diff --check`: **passed**. The earlier focused run before the last regression additions passed 32 cases; the final count above supersedes it. An earlier test failure exposed the SQLite inline-FK reflection problem and was fixed and rerun successfully.

The audit CLI was also executed successfully against a freshly migrated disposable SQLite database: expected/current revision `20261120_02`, no missing tables/columns/indexes/named checks/unique constraints/FKs, and zero invariant violations. A final read-only production check still returned revision `20261117_01`, 83 attempts, 1,145 responses and 158 valid skips. The device checkout remained clean.

Final repository file scope:

- `backend/app/db/models.py`
- `backend/app/api/routes/health.py`
- `backend/app/services/content.py`
- `backend/alembic/versions/20261120_01_database_indexes.py`
- `backend/alembic/versions/20261120_02_assessment_guards.py`
- `backend/tools/database_audit.py`
- `backend/tests/test_database_stabilization.py`
- `docs/DATABASE_STABILIZATION_AUDIT.md`

Before Phase 2 acceptance: run the complete connected PostgreSQL and backend HTTP suite on a permitted disposable environment, review the additive migration and remaining role-grant debt, approve/rehearse rollout, then verify production revision/readiness and aggregate invariants. Phase 2 implementation can be designed from the responsibility/schema map, but production readiness must not be inferred from the skipped tests.

## 13. Verification-blocker follow-up — 20 November 2026

**Current status: PHASE 1 — DATABASE STABILIZATION: PARTIALLY READY.**

This follow-up inspected all existing uncommitted Phase 1 implementation and the report above. It did not repeat the Supabase audit or connect to production. Previous production observations in this document remain dated observations, not a fresh production test. Neither migration was applied live; no deployment, push, credential modification or physical-device operation occurred.

### Reconfirmed environment limits

- Python 3.14.5: a server socket could bind/listen on loopback, but connecting to that listener failed with `PermissionError`, errno 13 / Windows `10013` (access forbidden).
- An independent minimal FastAPI application, using the installed `TestClient` with no Questraa routes, timed out after **15 seconds** during client entry. This isolates the failure from Questraa's request handlers and database migrations. Changing application authorization or monkey-patching socket/asyncio internals would not constitute valid HTTP verification.
- The new guarded verification runner was executed with `--preflight-only` and a dedicated local PostgreSQL test URL on port 55449. It returned **BLOCKED / OperationalError** before any test process or marker-table mutation began. No connected PostgreSQL test was counted as passed.
- Docker/Podman executables were unavailable. The earlier WSL access denial remains a known blocker; this follow-up did not install virtualization infrastructure or request a paid/cloud test environment.

### Verification changes prepared

| File | Purpose |
|---|---|
| `backend/tests/test_phase1_verification.py` | Seed **21 populated tables** at deployed revision `20261117_01`, compare every selected row exactly after `20261120_01`, `20261120_02`, repeated head upgrade, downgrade and re-upgrade. Includes account/password/session rows, active and archived profiles, devices/credentials/links, taxonomy, sets/packs/version bytes/hash, publication/saved/selection/delivery, browser draft, mobile session, owned and unclaimed attempts and skipped/nullable responses. Tests real HTTP liveness/readiness at old/intermediate/new/rolled-back revisions, plus direct route logic and safe unavailable-database responses. |
| `backend/tests/test_workflow_permissions.py` | Existing connected restricted-role test now starts at `20261117_01`, compares table/column ACLs and RLS policies across both new revisions, checks all public tables against anonymous SELECT, then performs its actual restricted-role delivery lifecycle. Requires loopback, rather than accepting a remote server merely because its DB name contains `test`. |
| `backend/tools/verify_database_phase1.py` | Executable fail-closed test runner. Accepts only explicit loopback `questraa_phase1_test` URLs with a port, no URL/libpq routing overrides, and an explicit disposable-server assertion. Rejects Supabase clusters, missing operator privileges and unmarked nonempty databases before DDL. An empty disposable database receives a private verification marker. Production application/Supabase settings are excluded from child tests. Bounded PostgreSQL/TestClient preflight prevents another indefinite hang. |
| `backend/tests/test_phase1_verification_runner.py` | No-network regressions reject remote/production-like targets, ambiguous URLs, libpq routing overrides, Supabase servers, nonempty unmarked databases and incorrect markers; verify no DDL precedes these rejections. Required tests that skip or do not appear can never produce a passing verification summary. |
| `.github/workflows/database-phase1.yml` | Linux PostgreSQL 17 service with Python **3.13 and 3.14**, existing backend lockfile, matching PostgreSQL 17 backup clients, test-only credentials, read-only repository permissions and no production secrets. Runs the guarded full backend suite and uploads log/JUnit/JSON artifacts even on failure. Prepared locally; **not submitted or executed on GitHub**. |

The workflow uses the default asyncio TestClient on Linux; it does not weaken or replace the HTTP tests with direct handler calls. Optional device-checkout integrations skip unless a separate device checkout is supplied. Core PostgreSQL migrations, restricted-role checks, HTTP readiness, idempotency, browser retry and the two previously excluded production-config HTTP regressions are required passing cases in the runner. A zero pytest exit code with any required case missing/skipped still fails the gate.

### Follow-up results

The follow-up local verification completed with **52 passed, 13 skipped, 4 deselected, 6 warnings in 106.07 seconds**. The 13 skipped cases require PostgreSQL; the 4 deselected cases are the two new HTTP readiness parameter cases plus the two previously blocked production-config HTTP cases. This is a focused local run, not a passing full connected backend suite. PostgreSQL and HTTP results remain pending independently of the local result.

Exact command, from the cloud repository with PostgreSQL URLs unset and `DEVICE_REPO_PATH=C:\folder\mainfolder\startup`:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml backend/tests/test_phase1_verification.py backend/tests/test_phase1_verification_runner.py backend/tests/test_database_stabilization.py backend/tests/test_migrations.py backend/tests/test_migration_repair.py backend/tests/test_knowledge_intelligence.py backend/tests/test_institute_analytics_service.py backend/tests/test_production_config.py backend/tests/test_storage_upload_retries.py tests/test_contract_files.py -k 'not http_transition and not multiple_environment and not unexpected_failure' -q --disable-warnings --junitxml=artifacts/phase1-local-tests.xml
```

Ruff on all 11 changed/new Python files: **passed**. Workflow YAML parsing plus disposable service and Python matrix assertions: **passed**, without running GitHub Actions. `git diff --check`: **passed**. An initial seed-helper argument collision in the newly added retention test was corrected, then the final command above passed; it was a test implementation error, not observed data loss.

| Verification | Actual result / limit |
|---|---|
| New 21-table retention matrix, SQLite | Passed exact row comparisons through both revisions, rollback and re-upgrade. This includes unchanged published source bytes/hash and explicitly unclaimed legacy attempts. |
| Direct `/health` and `/ready` logic | Passed with the real SQLite fixture engine and a simulated connection failure. SQLite correctly reports `not_managed`; these results do not establish the connected PostgreSQL revision branch or HTTP transport behavior. |
| Connected PostgreSQL retention, fresh migration chain and restricted-role test | **BLOCKED** by local socket access; executable tests prepared for Linux CI. |
| HTTP TestClient readiness and API/security suites | **BLOCKED** at minimal TestClient entry; not passed or silently excluded from the CI gate. |
| Linux CI job | **NOT RUN**. YAML parsing/static service/matrix checks are not execution results. The job cannot test this uncommitted code without making it available in an approved checkout/PR. |

### Executable disposable verification procedure

Preferred: after the changes have been reviewed and made available in an approved PR, the **Phase 1 database verification** workflow runs on that PR. Once the workflow is available on the default branch, it can also be manually dispatched for an approved ref. No workflow was dispatched here and nothing was committed/pushed to enable one.

Alternatively, in a regular terminal on a machine with Docker and permitted loopback access, create a new container with **no host data volume**. These are test-only credentials, not production credentials:

```powershell
docker run --detach --rm --name questraa-phase1-verify --publish 127.0.0.1:55449:5432 --env POSTGRES_USER=phase1_ci --env POSTGRES_PASSWORD=phase1_ci --env POSTGRES_DB=questraa_phase1_test postgres:17
docker exec questraa-phase1-verify pg_isready -U phase1_ci -d questraa_phase1_test
```

Wait until `pg_isready` reports accepting connections. In a clean terminal with no inherited libpq `PGHOST`, `PGHOSTADDR`, `PGSERVICE`, `PGOPTIONS`, `PGPASSWORD` or related overrides:

```powershell
cd C:\folder\mainfolder\startup-cloud
$env:PHASE1_DISPOSABLE_SERVER = 'questraa-phase1-disposable-v1'
$env:WORKFLOW_TEST_ADMIN_URL = 'postgresql+psycopg://phase1_ci:phase1_ci@127.0.0.1:55449/questraa_phase1_test'
$env:TEST_DATABASE_URL = $env:WORKFLOW_TEST_ADMIN_URL
$env:PG_BIN = 'C:\Program Files\PostgreSQL\17\bin'
.\.venv\Scripts\python.exe -m backend.tools.verify_database_phase1 --output artifacts/phase1
```

On Linux use `python` and set `PG_BIN=/usr/lib/postgresql/17/bin` after installing the dependencies/clients in the workflow. The container stays available for diagnosis; stop **only this disposable container** after reviewing the result:

```powershell
docker stop questraa-phase1-verify
```

Review `artifacts/phase1/summary.json`, `pytest.xml` and `pytest.log`. Exit 0 with `status=PASSED` means the suite and all required cases actually passed. `PREFLIGHT_PASSED` is not suite success. Exit 2 / `BLOCKED` means infrastructure or safety preflight prevented verification; exit 1 / `FAILED` means tests/gates failed. The runner is not a deployment tool and will never accept the Supabase production project as its target.

### Remaining security/runtime-role decisions

The source review reconfirmed that application-level ownership checks are still required: the backend RLS role is shared across accounts. The migration tests verify that these revisions do not expand existing ACLs/policies, not that every historical grant is minimal. Live legacy UPDATE/DELETE grants on evidence/content and broad migration-table privileges remain the previously documented least-privilege debt. No privilege revocation was guessed or applied. The restricted-role fixture models selected production baseline grants for its delivery operations; it is not proof that every deployed worker or maintenance script uses the intended role.

Do not interpret a green operator-role HTTP suite as a complete production role rehearsal. Retain the restricted-role gate and review the production-role grant inventory with the rollout approver. Narrowing evidence/migration-table permissions requires a separately tested runtime/maintenance-role change, including recovery snapshot updates.

### Exact approved production sequence (not executed)

1. Complete the Linux connected/HTTP gate above. Resolve every required failure; review actual skipped cases and runtime-role debt. Review both additive revisions. Obtain explicit production rollout approval.
2. Enter a short maintenance interval and pause new web writes/background synchronization traffic; devices retain queued offline attempts. Preserve a verified database backup and private object-storage backup, and verify restore in an isolated system. Record preflight counts/invariants and retain the existing release artifact. Do not run any pytest fixture, disposable runner or container reset command against production.
3. In a separate **production operator terminal**, securely provision the existing TLS direct/session-pooled migration connection as `DATABASE_URL`, an inspection connection as `DATABASE_AUDIT_URL`, and PostgreSQL 17 binaries as `PG_BIN`. Do not reuse the disposable-test environment. Use the repository at the approved release revision. This preparation changes no credential values.
4. Create a uniquely named backup outside the Git checkout and record current revision/read-only inventory. For example, with a securely selected fresh `QUESTRAA_BACKUP_DIR`:

   ```powershell
   .\.venv\Scripts\python.exe -m backend.tools.backup_database $env:QUESTRAA_BACKUP_DIR --pg-bin $env:PG_BIN
   if ($LASTEXITCODE -ne 0) { throw 'Backup failed: do not migrate' }
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
   .\.venv\Scripts\python.exe -m backend.tools.database_audit
   ```

   Stop unless current revision is `20261117_01` and the only expected preflight schema differences are these two pending revisions' indexes/checks. The audit returns nonzero for pending schema; inspect its full structured output rather than treating that exit as permission to ignore other differences. Restore verification and the storage backup are separate requirements; the backup utility deliberately sets `restore_verified=false`.
5. With writes still paused, apply and validate the schema using the migration/operator role. Pin the target revision explicitly:

   ```powershell
   $env:PGOPTIONS = '-c lock_timeout=5s -c statement_timeout=120s'
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade 20261120_02
   if ($LASTEXITCODE -ne 0) { throw 'Migration failed: retain maintenance mode' }
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
   .\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
   if ($LASTEXITCODE -ne 0) { throw 'Schema comparison failed' }
   .\.venv\Scripts\python.exe -m backend.tools.database_audit
   if ($LASTEXITCODE -ne 0) { throw 'Post-migration audit failed' }
   ```

   Verify `20261120_02`, valid intended indexes, validated checks, unchanged counts/evidence invariants, and unchanged RLS/ACLs. Use the separately reviewed concurrent-index plan in section 10 if sizes/uptime require it. PostgreSQL transaction failure requires investigation, not stamping or editing old answers.
6. Deploy the approved matching cloud application **only after separate deployment approval**. Old code's `/ready` is expected to reject the new revision during maintenance; new code's `/ready` rejects the old/intermediate revision. After deployment verify:

   ```powershell
   (Invoke-WebRequest 'https://startup-cloud.onrender.com/health').StatusCode
   Invoke-RestMethod 'https://startup-cloud.onrender.com/ready'
   ```

   Required results: `/health` HTTP 200 with `status=ok`; `/ready` HTTP 200 with `status=ready`, `database=ok`, `migration=current`. Stop if these differ. No real student submission or synthetic production account is needed for these read-only checks.
7. Resume traffic/synchronization only after validation, then monitor failed requests, duplicate-attempt conflicts, delivery acknowledgements and pool/DB errors. Keep backup/release records. No commit, push, migration or deployment in this sequence was performed by this follow-up.

If activation fails, keep maintenance mode. An approved schema rollback is `python -m alembic -c backend/alembic.ini downgrade 20261117_01`, followed by the previous compatible application release and read-only count/invariant/readiness checks. This removes only these two revisions' indexes/checks, not data columns or records. Do not downgrade further. A code-only rollback while retaining the new head does not satisfy the previous release's readiness contract.

## 14. Final GitHub Actions gate review — 20 November 2026

Historical preparation snapshot before publication; section 15 supersedes its pending-CI/publication statements.

**PHASE 1 — PARTIALLY READY.** The gate is prepared and locally validated; its PostgreSQL/HTTP execution is still pending. This section supersedes earlier gate-preparation counts, without changing their historical results. No GitHub publication, commit, push, deployment, live migration, credential change or Pi modification was performed.

### Gate gaps corrected

The earlier runner checked a short list of unqualified JUnit test names and inherited pytest filtering options. It could therefore miss excluded tests outside that list, or accept a same-named test from the wrong module. The runner now:

- Records real pytest collection, deselection, collection errors and setup/call/teardown outcomes by **full node ID** through an explicitly loaded pytest plugin.
- Requires all tests from **34 core suites** in the current checkout, plus **10 explicit critical node IDs**. Newly added core backend/API test files become mandatory automatically. Only the enumerated suites requiring a separate device checkout or optional image-preparation dependency may skip; those skips remain visible in artifacts and are not counted as passes. In particular, device-coupled `test_postgresql.py` remains optional without that checkout; the independent connected migration/constraint/retention/role gates are mandatory.
- Removes inherited `PYTEST_ADDOPTS`/`PYTEST_PLUGINS`, clears project `addopts` for the invocation, and fails for required skips, deselection, missing suites, missing critical cases, incomplete phases, teardown failures, duplicate execution or collection errors. Expected failures and unexpected passes under an xfail marker do not satisfy a required case.
- Gives each execution a fresh token and report filename. Collection-only or stale evidence cannot satisfy the gate, even if pytest exits 0. The initial summary is `RUNNING`, preventing an old successful summary from masquerading as a new result.
- Verifies PostgreSQL **major version 17** before fixture execution, in addition to the existing loopback/exact-database/empty-or-marked database/Supabase rejection safeguards.
- Has a separate workflow step requiring actual `summary.json` status `PASSED` and executed mandatory cases. A successful `--preflight-only` invocation cannot make the job green.

### Required coverage and runtime boundaries

| Requirement | Gate coverage | Current execution evidence |
|---|---|---|
| Isolated PostgreSQL 17 | Fresh GitHub service container per Python matrix job, random host port, fixed disposable DB identity, no mounted production volume, no repository/production secrets; runner also checks the server major. | YAML/static checks and safety regressions passed. Service provisioning itself has not run here. |
| Migrations `20261117_01` → `20261120_01` → `20261120_02` | Existing full migration suites and explicit deployed-revision preservation/rollback/re-upgrade tests are mandatory. | SQLite cases passed; connected PostgreSQL cases remain pending CI. |
| `/health` and `/ready` | Full HTTP transition test is a critical PostgreSQL case; default/intermediate/new/rollback revisions and safe response fields are asserted. | Test collected; actual PostgreSQL/HTTP transitions remain unexecuted. Direct SQLite/unavailable-route results remain the limited evidence recorded earlier. |
| 21-table preservation | Every selected table must be populated; exact rows, immutable bytes/hash, selections and installed delivery state are compared at each revision and after rollback/re-upgrade. | SQLite matrix passed; PostgreSQL case is mandatory and pending. |
| Runtime permissions / RLS | Restricted-role suite compares table and column ACLs, RLS policies, immutable-trigger definitions and function definition/security/ACL across both revisions, then exercises restricted delivery operations and anonymous denial. | Prepared/collected; actual connected role/RLS checks remain pending. No live privileges changed. |
| Published content / historical evidence | New critical PostgreSQL immutability test attempts pack-hash changes, published-byte changes and attempt content-version changes; each must raise IntegrityError, followed by exact retention comparison. Existing browser scoring/history/idempotency tests are mandatory. | PostgreSQL immutability test is collected but skipped locally because no connected DB is available. This does not claim every score/answer column is append-only; broad legacy runtime grants remain documented debt. |
| HTTP/security regressions | Core pairing, content, ownership, library, practice, institute, mobile upload, CORS and error-redaction suites cannot skip or be silently excluded. | Collection passed; HTTP execution remains blocked locally. |

### Actual validation results

- **Final focused local run: 66 passed, 14 skipped, 4 deselected, 6 warnings in 85.85 seconds.** The 14 skips need connected PostgreSQL, including the new immutability case. The 4 deselections are the blocked HTTP cases identified earlier. This is not a successful full CI run.
- The runner tests include actual isolated pytest subprocesses demonstrating ordinary pass, skip, deselection, xfail, xpass and collection-only behavior. They also test stale evidence, incomplete/duplicate execution and wrong-module test names. An initial test caught an empty-reason XPASS being misclassified; recording xfail-marker presence fixed it, and the final focused run passed.
- **Full collection: 318 tests collected**, no collection errors, all 34 mandatory suites and 10 critical full IDs present. Collection-only evidence correctly reports zero executed passes and is rejected as gate success. No fixtures were executed by that collection command.
- **Dependencies:** local `pip check` reported no broken requirements; every pinned backend lockfile distribution matched installed Windows metadata. Critical installed versions include Python 3.14.5, pytest 9.1.1, Ruff 0.17.3, FastAPI 0.162.0, Starlette 1.10.0 and psycopg 3.3.6. Linux installation/wheel availability for Python 3.13/3.14 was not executed or inferred from this. CI installs the existing lockfile, runs `pip check`, imports the required modules, and installs/checks PostgreSQL 17 dump/restore clients before verification.
- **Workflow:** parsed with PyYAML 6.0.3; static assertions checked the two Python versions, PostgreSQL image/DB/port/no-volume setup, read-only permissions, matching loopback test URLs, unconditional verification step, completed-result assertion and always-upload artifacts. No `secrets` inputs or `pull_request_target` trigger are used. This is syntax/static validation, not a GitHub runner or actionlint execution.
- **Ruff:** all changed Python files passed. **`git diff --check`: passed.** Docker, Podman, `act` and `actionlint` were not available in this environment. Earlier Windows socket/TestClient blockers remain; no infrastructure workaround was represented as a passed integration test.

Final focused command uses the section 13 command with `--junitxml=artifacts/phase1-gate-final-local.xml`. Full collection was:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml backend/tests tests --collect-only -q -p backend.tools.verify_database_phase1 --phase1-evidence artifacts/phase1-gate-final-collection.json --phase1-token final-gate-collection
```

### Publication boundary and remaining actions

GitHub Actions cannot run this uncommitted local workflow. **Explicit authorization is required before the following publication commands. They were prepared, not executed.** Use an approved feature branch, not a direct push to `master`; do not merge or deploy as part of publishing the verification gate.

```powershell
cd C:\folder\mainfolder\startup-cloud
git switch -c phase1-db-verification
git add .github/workflows/database-phase1.yml backend/app/api/routes/health.py backend/app/db/models.py backend/app/services/content.py backend/alembic/versions/20261120_01_database_indexes.py backend/alembic/versions/20261120_02_assessment_guards.py backend/tests/test_database_stabilization.py backend/tests/test_phase1_verification.py backend/tests/test_phase1_verification_runner.py backend/tests/test_workflow_permissions.py backend/tools/database_audit.py backend/tools/verify_database_phase1.py docs/DATABASE_STABILIZATION_AUDIT.md
git diff --cached --stat
git commit -m "Stabilize database integrity and require Phase 1 verification"
git push --set-upstream origin phase1-db-verification
gh pr create --repo Aksh-Agrawal/startup-cloud --base master --head phase1-db-verification --title "Verify Phase 1 database stabilization" --body "Additive migrations and mandatory disposable PostgreSQL 17 verification. No production migration or deployment."
```

The PR event starts the new workflow. On a machine with authenticated GitHub CLI, inspect and watch its run:

```powershell
gh run list --repo Aksh-Agrawal/startup-cloud --workflow database-phase1.yml --branch phase1-db-verification
gh run watch RUN_ID --repo Aksh-Agrawal/startup-cloud --exit-status
gh run download RUN_ID --repo Aksh-Agrawal/startup-cloud --dir artifacts/phase1-ci
```

Replace `RUN_ID` with the actual run ID. Do not treat a missing, cancelled, blocked or partially successful matrix as approval. Require **both Python jobs** to succeed for the exact reviewed commit, with fresh `status=PASSED` summaries, no required-not-passed/deselected/missing-suite entries, real execution evidence and reviewed optional skips. The uploaded `execution-<token>.json`, JUnit, log and summary document what actually executed. If dependency installation or a connected/API test fails, fix that failure and rerun; do not weaken the gate to obtain a green result.

Manual dispatch is an alternative only once the workflow is registered/available on the default branch; an unregistered new branch-only workflow should be verified through its approved PR event first.

**After CI passes:** review the additive migration, role-grant debt, backup/restore evidence and exact tested commit; request separate approval for production migration/deployment. Then use the maintenance/backup/preflight/pinned migration/readiness/deployment/resume sequence in section 13. CI success alone authorizes neither a production migration nor a merge/deployment. Phase 1 remains PARTIALLY READY until the required connected and HTTP results are actually obtained and reviewed.

## 15. Authorized publication and connected CI verification - 20 November 2026

The user explicitly authorized publishing the prepared branch, opening a PR and running CI. [PR #2](https://github.com/Aksh-Agrawal/startup-cloud/pull/2) targets `master` from `phase1-db-verification`. Initial commit: `d9177adf8d8ff1c07ab1b3fa1f0ddbb7abc8f21a`. The published tree matched the staged local Git tree exactly. Master was not changed. No merge, production migration/deployment, secret change or Pi modification was performed.

### Actual CI failures and their resolution

| Run | Commit | Actual result |
|---|---|---|
| [44742722674](https://github.com/Aksh-Agrawal/startup-cloud/actions/runs/44742722674) | `d9177ad` | Both Python 3.13 and 3.14 jobs failed: 308 passed, one required PostgreSQL schema-audit case failed, one optional runtime case skipped, ten optional modules skipped during collection. |
| [44743926192](https://github.com/Aksh-Agrawal/startup-cloud/actions/runs/44743926192) | `e1598df` | Both jobs reproduced the same failure with test diagnostics in the Actions log. No required tests were deselected or missing. Python 3.14 pytest: 1 failed, 308 passed, 11 skips including collection skips, 6 warnings in 238.10 seconds. |
| [44744946235](https://github.com/Aksh-Agrawal/startup-cloud/actions/runs/44744946235) | `e12ff30db86229198ca607cab270785b53441f36` | **PASSED on both Python versions.** Each job: 316 collected cases, **315 required cases passed**, one optional runtime skip and ten optional collection skips. No required case skipped, failed, deselected or missing; no collection errors, duplicate execution or unexpected reports; pytest exit 0. Both completed-result assertions and artifact uploads succeeded. |

The sole failure was a **false type mismatch in the read-only audit utility**, not a changed assessment column or lost row. PostgreSQL reflects the existing four SQLAlchemy `Float` columns (`marking_correct`, `marking_wrong`, `marking_skip`, `score`) as `DOUBLE PRECISION`. Literal compiled-name comparison incorrectly flagged all four. The audit now uses Alembic's dialect-aware type comparison, which recognizes that alias. Six new regression cases verify that the alias is accepted while REAL/Float, integer/Float, varchar-length and timestamp-timezone differences remain detectable. No migration was changed to hide the failure, and no required test was waived.

Actual local follow-up: **7 passed, 1 connected PostgreSQL case skipped, 12 unrelated cases deselected**, using `python -m pytest backend/tests/test_database_stabilization.py -k 'audit_accepts or deployed_upgrade' -q`. The focused runner/permissions run was **29 passed, 1 PostgreSQL case skipped**. Those focused runs are not the full CI gate. Ruff passed across `backend shared schemas tests`; workflow YAML and the added diagnostics/doc trigger parsed and passed static assertions; `git diff --check` passed.

The workflow now emits the last 250 test-log lines on failure, so diagnosis does not depend on downloading an artifact. Audit-document changes also trigger this gate. Neither change weakens the success conditions. A failed mandatory gate remains a failed workflow. The audit-only follow-up commit must also receive green checks before merge; its exact SHA is available on PR #2.

### Verified connected results

The required Windows-blocked verification is now completed on isolated Linux runners. The green run includes deployed-revision upgrade/rerun/rollback/re-upgrade, all 21 populated retention tables, foreign-key/check/unique constraints, prebuilt-index adoption and collision rejection, immutable pack hashes/published bytes/pinned attempt versions, restricted-role ACL/RLS preservation and denial checks, browser retries/server scoring/history, device replay and private-content/profile/revocation authorization. `/health` stayed HTTP 200; PostgreSQL `/ready` returned 503 at deployed/intermediate revisions, 200 at `20261120_02`, and 503 after rollback. Database-unavailable output remained safe. Existing student accounts, archived profiles, nullable legacy observations and valid skipped responses were preserved in the synthetic fixtures.

Artifacts on run `44744946235`: `phase1-python-3.13` (ID `14632896954`) and `phase1-python-3.14` (ID `14632588102`). Both contain the fresh summary, phase-by-phase execution evidence, JUnit and pytest log. The Actions logs were reviewed and explicitly reported `status=PASSED`, `mandatory_cases=315`, `passed=315`, `required_not_passed=[]`, `deselected_required=[]`, `missing_mandatory_files=[]` and `pytest_exitstatus=0`. These are executed results, not collection or preflight-only success.

Reproduce/watch/download this actual run from an authenticated terminal with GitHub CLI:

```powershell
gh run view 44744946235 --repo Aksh-Agrawal/startup-cloud
gh run download 44744946235 --repo Aksh-Agrawal/startup-cloud --dir artifacts/phase1-ci-44744946235
gh pr checks 2 --repo Aksh-Agrawal/startup-cloud --watch
```

For a new isolated local run use the guarded runner command in section 13 with a fresh disposable PostgreSQL 17 container. No connected or HTTP Phase 1 tests remain blocked by the Windows environment for release verification. Windows itself still cannot execute those cases here; no local workaround was claimed. **PHASE 1 - READY** for software verification. Production approval, current production backup/restore and pre/post-migration reconciliation remain operator rollout prerequisites.

### Isolation, evidence and remaining production boundary

Both failed runs actually provisioned fresh PostgreSQL 17 service containers and installed the pinned backend dependencies, PostgreSQL 17 backup clients, pytest and Ruff. `pip check` and the required module imports succeeded. The logs identify PostgreSQL **17.12**, Python **3.13.18 / 3.14.10**, and Ubuntu **26.04.1**. No production secrets were passed to these jobs. Fresh random host ports, exact loopback/database identity, PostgreSQL-version/empty-or-marked database checks and Supabase-role rejection were enforced before fixtures. The Linux TestClient probe and HTTP suites executed; the Windows socket/TestClient restrictions remain local limitations, rather than an unresolved explanation for the Linux failure.

The 21-table preservation fixture uses synthetic accounts and records created at `20261117_01`, then compares exact rows through both new revisions, repeated head, rollback and re-upgrade. It does not copy or test on live student data. The separate restricted-role suite compares RLS, table/column ACLs, immutable triggers and function security before/after migration, then exercises permitted delivery/save operations and denied deletes/anonymous reads. Immutable pack hashes/bytes and pinned attempt-version mutations are actively rejected. Passing these fixtures demonstrates preservation under the rehearsed migration; it does not replace production backup/restore verification or prove that all historical score/answer columns are append-only.

The optional skips are explicitly visible: nine suites need the independent device checkout, `test_jee_pack_preparation.py` needs optional Pillow, and the contract-copy test needs `DEVICE_REPO_PATH`. They are not represented as passes. The existing device/cloud integration workflow ran separately and succeeded on the initial published commit; this does not substitute for the mandatory PostgreSQL/HTTP cases.

Production records were untouched by this publication and CI. The original audit counts remain dated observations, not newly queried live counts. Broad legacy runtime UPDATE/DELETE and migration-table grants, shared-role application tenant isolation, and physical Pi validation retain the boundaries described in sections 8, 11 and 13. No new public policy or role grant was introduced. Before rollout, the approver must review that existing privilege debt, verify an isolated restore of the actual production backup and reconcile current live counts/invariants.

Repository-governance check: the repository ruleset listing returned no entries, while reading classic `master` branch protection returned HTTP 403 (`Resource not accessible by integration`). Therefore required-check enforcement on merges is **not verified**. A repository administrator must confirm that both `verify (3.13)` and `verify (3.14)` from this workflow, plus existing cloud/integration checks, are required before merging. No branch-protection setting was changed.

After this gate is green on the reviewed PR commit, request **separate merge and production rollout approval**. The exact production commands and stop conditions remain section 13: maintenance/pause writes, verified database and storage backups, read-only old-revision inventory, migration-role `upgrade 20261120_02`, metadata/invariant/index/constraint/RLS checks, approved matching application deployment, `/health` 200 and `/ready` 200/current, then resume. Never run the disposable runner or pytest against production. If approved rollback is needed, retain maintenance and use only `downgrade 20261117_01` plus the prior matching application, then reconcile evidence and readiness.
