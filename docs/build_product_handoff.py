"""Build the inspected-state and student-first product handoff PDF."""
from pathlib import Path
from html import escape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle, KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output' / 'pdf'
OUT.mkdir(parents=True, exist_ok=True)
styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='TitleCustom', fontName='Helvetica-Bold', fontSize=32, leading=37, textColor=colors.HexColor('#122A42'), spaceAfter=20))
styles.add(ParagraphStyle(name='SectionCustom', fontName='Helvetica-Bold', fontSize=22, leading=27, textColor=colors.HexColor('#122A42'), spaceAfter=15))
styles.add(ParagraphStyle(name='SubCustom', fontName='Helvetica-Bold', fontSize=12, leading=16, textColor=colors.HexColor('#126C78'), spaceBefore=12, spaceAfter=5))
styles.add(ParagraphStyle(name='BodyCustom', fontName='Helvetica', fontSize=10.2, leading=14.5, spaceAfter=8))
styles.add(ParagraphStyle(name='SmallCustom', fontName='Helvetica', fontSize=8.5, leading=12, spaceAfter=6))
styles.add(ParagraphStyle(name='LabelCustom', fontName='Helvetica-Bold', fontSize=9, leading=12, textColor=colors.HexColor('#126C78'), spaceAfter=10))

story=[]
source=[]
def para(text, style='BodyCustom'):
    story.append(Paragraph(escape(text), styles[style]))
def sub(title,text):
    story.append(Paragraph(escape(title),styles['SubCustom']))
    para(text)
def bullet(text):
    story.append(Paragraph(escape(text), styles['BodyCustom'], bulletText='-'))
def page(number,title,tag='PRODUCT & ENGINEERING HANDOFF'):
    if story: story.append(PageBreak())
    para(f'{tag}  /  {number:02d}', 'LabelCustom')
    para(title,'SectionCustom')
    source.append('\n## '+title+'\n')
def table(rows,widths):
    data=[[Paragraph(escape(str(c)),styles['SmallCustom']) for c in row] for row in rows]
    t=Table(data,colWidths=widths,hAlign='LEFT',repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#E6F0F3')),
        ('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),
        ('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),7),
        ('BOTTOMPADDING',(0,0),(-1,-1),6),('LINEBELOW',(0,0),(-1,0),1,colors.HexColor('#126C78')),
        ('LINEBELOW',(0,1),(-1,-1),0.3,colors.HexColor('#D9E2E7')),
    ]))
    story.append(t)

page(1,'Assessment platform\nCurrent state and student-first redesign','PRODUCT DIRECTION / IMPLEMENTATION BASELINE')
para('A detailed handoff for the next implementation agent', 'TitleCustom')
para('Prepared 28 October 2026. Covers the cloud repository at E:\\startup-cloud and device software at E:\\startup. This is a specification and implementation assessment, not an implementation of the new product model.')
sub('The central product correction','The current website is a staff administration portal. The intended product is a student-first website connected to an offline Raspberry Pi app. Independent students must be able to own accounts and study profiles, link their Pi profiles themselves, choose library content and use it online or offline without a teacher or administrator approving the normal student journey.')
sub('Two parts of this document','Part I describes the implemented system and current workflow. Part II captures the requested replacement workflow, the gaps in both repositories, proposed implementation boundaries, migration safeguards and acceptance criteria.')
sub('Evidence labels used throughout','IMPLEMENTED means supported by the inspected source. REPORTED means the user said the hosted or physical-device flow worked. REQUIRED means explicitly requested by the user. PROPOSED means engineering guidance, not an approved product decision. OPEN means an unanswered decision that must not be silently invented.')
sub('Important boundary','The requested redesign has not been built. Working device pairing and results sync do not establish that student account login, profile ownership, institute groups or public-library access already exist.')

page(2,'Reading map and authority')
table([
['Part','Sections','Purpose'],
['I. Current baseline','3-7','Architecture, cloud features, device features, actual workflows and verification limits.'],
['II. Required product','8-13','Student-first entry, accounts, profiles, linking, library, practice, institutes and analytics placeholder.'],
['III. Implementation handoff','14-19','Ownership model, repository change map, synchronization, migration, phased delivery and acceptance gates.'],
['IV. Decisions and evidence','20-21','Open questions and source references for a new agent.'],
],[95,65,330])
sub('Order of authority','Use the latest explicit user requirements in this conversation as the product direction. Use source code to establish present behavior. Historical README files, acceptance checklists and this document are evidence and guidance, not permission to erase data or change unrelated systems. Confirm current repository instructions before editing.')
sub('What this document does not authorize','It does not choose a new authentication provider, a billing model, an institute consent policy, unrestricted teacher access, a new question format or analytics algorithms. It does not authorize a production schema reset, deletion of existing local profiles, or automatic association of old results with a new account.')
sub('Conversation-derived status','The user reported successful Render backend setup and website login, a temporary client pairing/download/hash test, attempt upload and retry checks, Windows device-app connection, physical Pi pairing and the Pi assessment-to-cloud flow. Hosted URLs, deployed commits and raw hardware evidence were not supplied for independent inspection in this document task. The final offline/reboot test and automatic startup were discussed but not confirmed complete.')
sub('How to use this handoff','Start with sections 3-7 to avoid rebuilding working infrastructure. Read the requirements in sections 8-13 before changing identity or access. Treat sections 14-19 as a proposed implementation plan. Resolve the open policies in section 20 before shipping behavior that depends on them.')

page(3,'Current architecture and repository split','PART I / IMPLEMENTED BASELINE')
sub('Cloud repository: E:\\startup-cloud','FastAPI runs from backend.app.main:app using a create_app factory. SQLAlchemy with psycopg connects to Supabase PostgreSQL. Alembic manages the PostgreSQL schema. Object storage can use local files for development or a server-authenticated private Supabase bucket for production. The bucket configured by the prepared deployment is assessment-packs.')
sub('Web administration application','Next.js App Router lives in web/. The catch-all page renders web/components/portal.tsx. Its central helper, web/lib/api.ts, sends browser requests to /api/admin. A server route proxies approved operations to the FastAPI /api/v1/admin namespace using NEXT_PUBLIC_API_URL. WEB_ORIGIN supplies the expected browser mutation origin.')
sub('Device repository: E:\\startup','The device app is Python with a pygame-based graphical interface, a local SQLite repository, assessment engine, profile selection, content import/download, a device identity and credential store, and sync tooling. app/config.py reads ASSESS_API_URL and local path/interval configuration. The device does not need the cloud database or Supabase service key.')
sub('Network relationship','Website -> FastAPI -> PostgreSQL/private object storage. Pi -> authenticated FastAPI APIs -> the same cloud persistence. Local assessment operation uses installed content and SQLite; it is not a live remote desktop or browser session. Device and cloud repositories are separate delivery units, even though the device checkout contains legacy backend/helper files.')
sub('Hosting and deployment boundary','The backend was reported working on Render. The website was first discussed on Vercel, then Render was proposed as a separate Node web service. The final frontend provider/address is not independently established here. Production host values must be supplied through environment configuration, not hardcoded. No infrastructure was deployed or altered during creation of this handoff.')

page(4,'Current cloud: implemented capabilities')
table([
['Area','Implemented behavior','Current limitation'],
['Human authentication','Staff password login, hashed passwords, opaque server-side session, HttpOnly cookie; Secure cookie in production.','Admin/teacher accounts, not a consumer student account model.'],
['Staff portal','Dashboard, devices, content, assignments, results, releases and settings.','Main experience is operational, not student-first.'],
['Device trust','Request pairing code; admin approves; device claims bearer credential; hashes stored server-side; revocation supported.','Approval is staff-dependent and device-wide.'],
['Content lifecycle','Validate JSON; upload draft; validate stored version; publish immutable pack; archive version.','Student self-service library is absent.'],
['Distribution','Assignments to one/more devices or all devices; catalogue filters eligible active packs.','Access is device assignment based, not student/profile library selection.'],
['Attempt storage','UUID idempotency, fingerprint conflict checks, transactional attempt/responses persistence.','Local profile IDs are not verified student ownership.'],
['Results','Staff list/detail with score, accuracy, duration, confidence and response fields.','No account-scoped student history or institute tenant isolation.'],
['Operations','/health, DB/migration /ready, configurable CORS, production guards, secret-safe errors, deployment tools.','These checks do not implement student product authorization.'],
],[75,215,200])
sub('Teacher role is not an institute system','The current teacher role grants a subset of staff actions. It does not create institute folders, membership relationships or a teacher-to-student consent scope. Existing result and content access must not be reused as if it already enforces organization boundaries.')

page(5,'Current device: implemented capabilities')
sub('Startup and profile workflow','The GUI starts local integrity/configuration checks and then presents a profile picker. The app can add local profiles without first logging in to a cloud student account. This is a direct mismatch with the requested login-before-profile-creation rule. Existing local profiles are records on a device, not cloud-owned exam sub-profiles.')
sub('PIN behavior','PIN-protected existing profiles can be checked through the implemented verifier/lockout path. Documentation states that new local profiles have no PIN and that complete PIN provisioning is not supplied by this UI. A local unlock PIN is not currently a student cloud login, a self-service ownership code or an institute enrollment code.')
sub('Assessment engine','Installed versioned packs supply questions, options, correct keys, explanations and marking. The engine supports answer selection, confidence, review flags, navigation, scoring, result review, persistence and resume. In-progress attempts retain their stored content version and question order; new content must not replace an active attempt underneath the learner.')
sub('Connectivity and content','Settings expose Wi-Fi, device pairing, sync, content updates, diagnostics and software-update surfaces. Network jobs run independently of normal GUI operation. Content downloads pass size/hash/schema validation and atomic import. Existing installed content remains available when network access fails.')
sub('Sync and operational metadata','Attempt UUIDs persist across retries. A durable server acknowledgement marks successful synchronization. The background service supports periodic uploads and safe heartbeats. Default sync cadence is 60 seconds and heartbeat cadence is 300 seconds, configurable through the environment. Installing/enabling the service on a physical Pi is separate from the existence of its code.')
sub('Known scope limits','The device has local progress/result presentation, not the requested future analytics board. Software-update staging exists, but repository documentation does not establish a complete automatic activation/restart launcher. The fullscreen exit difficulty reported in the conversation is a separate usability issue; it should be tracked explicitly rather than treated as solved by the student redesign.')

page(6,'Current end-to-end workflows')
sub('A. Staff-controlled content to Pi','1. Operator bootstraps a staff admin. 2. Staff logs into the web dashboard. 3. A question pack is uploaded, validated and published. 4. A Pi requests a pairing code. 5. Admin approves it in the website. 6. The Pi claims a device credential. 7. Staff assigns published content to that device or all devices. 8. The authenticated Pi catalogue lists eligible content. 9. Pi downloads, verifies and installs the exact bytes. 10. Local profiles use the installed content offline.')
sub('B. Local assessment to staff Results','1. Learner selects/creates a local profile, optionally unlocks an already protected profile. 2. Learner starts or resumes a version-pinned assessment. 3. Answers, confidence, timing and review state persist locally. 4. Completion stores the attempt and result in SQLite. 5. Sync authenticates with the device credential and uploads the stable UUID and response payload. 6. FastAPI writes PostgreSQL records transactionally. 7. Staff sees the attempt in the web Results list/detail. 8. Identical retry returns already_uploaded; conflicting content for the same UUID is rejected.')
sub('C. Operational monitoring and revocation','Authenticated heartbeat updates last_seen and an allowlisted metadata set such as software version, installed-pack count, pending-attempt count and storage state. The dashboard displays device availability. Revocation blocks further authenticated device requests; re-pairing issues a fresh credential. This process establishes hardware trust, not student identity.')
sub('Why this differs from the requested product','All three loops can work while no student has a website account. Content is assigned to hardware; student ownership is not the source of authorization. A shared device does not currently provide a securely linked cloud account and exam-profile hierarchy. Successful integration of the current loops is useful infrastructure evidence, but it does not mean the new workflow is available.')

page(7,'Current data, contracts and verification limits')
sub('Cloud entities in the inspected model','Device, PairingSession and DeviceCredential represent device trust. AdminUser and AdminSession represent human staff access. Subject, Chapter, QuestionSet, ContentVersion and QuestionPack represent published learning material. Assignment connects a pack to a device or a null/all-devices audience. Attempt and AttemptResponse store submitted performance evidence. SoftwareRelease stores signed update metadata.')
sub('Ownership gap','Attempt.profile_id is a local identifier. Attempt.server_user_id is an optional string, not an implemented student-account/profile foreign-key ownership system. Its presence must not be mistaken for completed account linking. Requests currently authenticate a device, and the backend records that authenticated device. The redesigned service must verify who owns the submitted profile rather than trust an arbitrary client-supplied account identifier.')
sub('Existing API surface','Pairing: POST /api/v1/pairing/request, status and claim routes. Content: GET /api/v1/content/catalog and /packs/{set_id}/{version}. Sync: PUT /api/v1/attempts/{attempt_id}, with Idempotency-Key and X-Attempt-Payload-Version headers. Heartbeat: POST /api/v1/devices/heartbeat. Human administration: /api/v1/admin. Preserve compatibility deliberately if these are extended.')
sub('Question format constraint','The inspected cloud pack schema currently restricts subject values to Biology and Chemistry. NEET, JEE and UPSC are requested exam-profile examples, not proof of existing support for all their subjects and question formats. The engine currently models single-correct A/B/C/D questions. Expanding exam labels does not automatically implement numerical answers, multiple-correct questions, essays or exam-specific rules.')
sub('Verification status','Previous local readiness work recorded 44 passing backend tests, 4 optional integrations skipped, 6 frontend tests, successful lint/typecheck/build and Ruff, plus live disposable Supabase flows. Those are historical baseline results, not tests rerun for this PDF. The user subsequently reported hosted and Pi success. No new test suite or hosted check was run during this documentation task. Re-inspect deployed versions before migration.')

page(8,'Required product: student-first entry','PART II / USER REQUIREMENTS')
sub('R01. The student experience is the primary product','Opening the website must lead to a student-oriented main experience, with a separate teacher/institute entrance. The user described two panels, student and teacher, while making clear that the student panel is the main panel. Exact landing-page layout, routes and branding remain design work; do not default back to the existing operational dashboard.')
sub('R02. Independent students must not need an institute','A student can use the product without a teacher, class, institute, assignment or administrator approval. Core access includes an account, owned study profiles, self-service Pi linking, a general question library, practice, history and the reserved analytics area. An institute relationship is an optional additional capability, not an activation requirement.')
sub('R03. Staff tooling is separate from student access','The present staff dashboard is not suitable as the student homepage. Existing publishing, device support and release functions may remain as restricted operational tooling. Whether and where a dedicated internal admin surface remains is a proposed operational decision; the user did not request ordinary students to manage other users, devices or releases.')
sub('Student navigation proposal','A reasonable proposed shell is Home, Profiles, Library, Practice/Downloads, History, Analytics and Account/Devices. Institute work should appear only for students who join an institute or have relevant assigned work. This menu is a design proposal; the explicit requirement is student independence and library-first use, not a mandatory tab vocabulary.')
sub('What must not leak from the current portal','Do not show global student results, operational device fleets, admin user creation, staff pairing approval or global content publishing to ordinary students. Replacing page titles is insufficient: backend queries, object access and mutations must be scoped to the authenticated student and selected profile.')

page(9,'Required identity: account and sub-profiles')
sub('R04. Main account before sub-profile creation','The student must log in to the Pi app before creating profiles. Anonymous local profile creation is no longer the intended normal workflow. The website has a main student identity/account and sub-profiles within it. Pi-created sub-profiles must belong to that same account and become visible on the website after synchronization.')
sub('R05. Multiple study profiles','A student can maintain separate study contexts such as NEET, JEE and UPSC. These are sub-profiles inside the student account, not separate teacher accounts, separate hardware identities or institute memberships. History, chosen content and future analytics must retain the relevant sub-profile context.')
sub('Account/profile/device vocabulary','Account: the authenticated human identity and owner. Study profile: an account-owned study context. Device: a physical installation with its own technical identifier/credential. Local profile: a SQLite representation that must map to an owned cloud profile after migration. Institute membership: optional relationship to a group, independent of ownership. These concepts must not share one ambiguous ID or overloaded PIN field.')
sub('One Pi can hold multiple profiles','The user explicitly wants multiple profiles on one device. The conversation suggests a main account can own multiple sub-profiles, but it does not settle whether several unrelated student accounts can use the same Pi installation. Design identifiers so that this question can be answered without merging different people. Do not assume all local profiles on a device belong to whichever account logs in first.')
sub('Account workflows still to specify','Registration, verification, password recovery, account switching, logout semantics and authentication-provider choice have not been selected. The requirement to log in does not imply a specific provider or require adoption of Supabase Auth. Existing custom staff sessions should not be silently repurposed into a complete student identity system.')

page(10,'Required linking: students pair their own profiles')
sub('R06. Self-service linking without staff approval','The student must be able to link each Pi study profile with their account/web profile using a PIN/code. Neither an admin nor a teacher should be required to approve the ordinary independent-student link. Current admin-approved device pairing therefore cannot remain the only route into the student product.')
sub('Recommended profile-link flow (PROPOSED)','1. Student is authenticated on the website and selects an owned study profile. 2. Pi app has an authenticated account context and a selected local profile, or a clearly scoped pending link state. 3. One side generates a short-lived code bound to that intended profile/device context. 4. Student enters it on the other side. 5. Server verifies the signed-in account and ownership, then creates an explicit link. 6. Both sides show the linked profile and status. The direction of code generation and the order relative to first device login remain open.')
sub('Separate three kinds of secret','A local unlock PIN protects access on the Pi. A pairing/link code proves a short-lived connection intent. An institute invitation/enrollment code connects a student to an institute. These must have distinct purposes, expiry and authorization. A teacher must not obtain the student login PIN or account password to enroll them.')
sub('Device trust still matters','Self-service does not mean unauthenticated unrestricted device API access. Retain device identity and revocable credentials for transport, while adding account/profile ownership checks. One device credential must not authorize upload or download for every student in the system. Linking should not disclose or transfer another account\'s profiles merely because they share hardware.')
sub('Required outcomes and open details','Linking is per profile and user-controlled. Existing paired devices need a migration path; technical device credentials may remain useful without becoming proof of profile ownership. Code lifetime, replay prevention, relinking, recovery, device limits and account mismatch behavior are proposed security design work to settle before shipping.')

page(11,'Required library and practice experience')
sub('R07. General question library without assignments','Independent students browse a general library, choose content and use it without any teacher assignment. The user asked for multiple libraries and downloadable questions. The exact hierarchy of libraries, subjects, exams, chapters and collections is not yet specified; the design must support useful organization without inventing an approved catalogue taxonomy.')
sub('R08. Website and Pi use','The user wants content usable on the website and on the offline Pi. The present website has no student assessment runner. A browser practice experience must therefore be implemented, including question navigation, answer state, completion, result history and the correct study-profile context. Parity rules for timing, confidence, scoring and resume should be defined, not assumed from the Pi interface.')
sub('Proposed independent-student loop','Log in -> choose/create study profile -> browse library -> select pack -> practice in browser OR choose/download to linked Pi profile -> complete assessment -> retain versioned history -> synchronize progress/results when connected. No institute lookup or assignment approval belongs in this normal path.')
sub('Content selection versus physical storage','A student choosing a library item is different from a teacher assigning work. Store the selection/entitlement or download intent separately. A Pi may physically store one verified pack once, but the app must present it under the appropriate linked profile access. Content deduplication must not become a way to reveal another student\'s private assignments or results.')
sub('Preserve working content guarantees','Reuse immutable versions, catalogue metadata, exact-byte hash verification, size limits, schema validation, atomic import and version-pinned active attempts. Keep storage private and deliver content through authorized application APIs. A general library does not mean publishing the service key or opening every object in Supabase Storage.')
sub('Open scope','Library curation, authoring roles, free/paid access, licensing, exam coverage and whether every pack is usable on both platforms are undecided. NEET/JEE/UPSC support requires reviewing schema and engine capabilities, not only adding three labels to a dropdown.')

page(12,'Optional teacher and institute workflow')
sub('R09. Separate institute panel','The teacher panel serves institutes that adopt the product. It must not be required for direct-to-student use. Teachers can add/connect students into an institute folder or group and manage work for those connected students. Multiple institutes, classes, folders, staff roles and membership limits are design decisions, not existing implemented features.')
sub('R10. Enrollment using a student/device code','The user described adding students through a device PIN. Preserve the simple code-based enrollment intent, but do not interpret that as permission to expose a private unlock PIN or enroll everyone sharing a device. The code must resolve an explicit student or study-profile context. Whether enrollment requires student confirmation and the exact sharing scope remain open; consent-based membership is the recommended design.')
sub('R11. Assignments target connected students','Teachers should select students/groups and assign content or assessments. Work appears for the appropriate student on their Pi, rather than merely in a hardware-wide catalogue. The association between an assignment, student account, chosen profile and local delivery must be explicit. A device may serve several profiles, so hardware identity alone is not a valid assignment recipient.')
sub('R12. Teacher sees relevant student statistics','Teachers can view performance/statistics for students added to their institute group. This does not grant access to arbitrary students or every personal exam profile. The user has not specified whether teachers see all past history, only assigned work, a selected profile or activity after joining. Treat that visibility boundary as an open decision; implement strict server-side membership scope once agreed.')
sub('Independent and institute workflows coexist','A student remains the owner of their personal account/profiles. Joining or leaving an institute must not make ordinary library use dependent on a teacher. Suggested behavior is a separate institute work area alongside personal practice. Membership removal should revoke teacher access as defined by retention policy without deleting personal learning history; the final policy requires approval.')

page(13,'Analytics reservation and offline-login boundary')
sub('R13. Student analytics page now; metrics later','The user explicitly requested an analytics area for the student, based eventually on past performance, but has not specified the metrics. For now leave the board empty or show a neutral message such as "Your performance analytics will appear here." Do not invent charts, rankings, predicted scores, recommendations or calculated trends for this redesign.')
sub('Teacher analytics scope','Reserve a corresponding student statistics/analytics surface within the teacher\'s institute context. Until metrics and permissions are defined, this is a placeholder, not a working analytical dashboard. Existing score/confidence fields in result details are raw history features; their existence does not define the future analytics product.')
sub('Preserve evidence for the future','Retain profile/account mapping, immutable attempt ID, source platform, content identity/version, timestamps, answers, confidence and stored result evidence where supported. Collect no extra analytics telemetry merely because it might be useful. Keep existing historical scoring snapshots intact so later calculations can be versioned and explained.')
sub('R14. Offline-first use must be reconciled with login','The new requirement says login is required before profile creation. The earlier product also relies on offline assessment. The assistant suggested first login online followed by an offline unlock of a previously authenticated account, but the user did not explicitly approve that policy. It must be recorded as OPEN, not as a confirmed requirement.')
sub('Offline decisions needed before implementation','Can an authenticated account create a new study profile while offline? How long can an account remain usable without reauthentication? What does logout remove from a shared Pi? Can revoked accounts retain offline access? How are password recovery and missing clock/network handled? A temporary outage should not erase pending work. The exact offline access rights must be chosen before replacing the local profile picker with a hard network gate.')

page(14,'Proposed ownership model and authorization','PART III / IMPLEMENTATION GUIDANCE')
table([
['Concept','Proposed relationship','Authorization consequence'],
['StudentAccount','Human owner with authentication identity.','Access only own personal data unless an explicit sharing relationship applies.'],
['StudyProfile','Belongs to one account; stable cloud ID; exam context metadata.','Never infer ownership from a client-supplied local profile string.'],
['DeviceInstallation','Technical device identity and revocable credential.','Transport trust does not replace user/profile ownership.'],
['ProfileDeviceLink','Explicit account/profile/local-profile/device binding.','Scope each sync item and selected-content delivery to a valid link.'],
['Institute / Membership','Organization, staff roles and enrolled student relationships.','Tenant and relationship checks on every read/write.'],
['LibrarySelection','Personal selection/download state distinct from assignment.','Independent library access must not require a teacher.'],
['Assignment / Recipient','Institute work targeted to defined students/profiles/groups.','Only authorized teachers assign; only recipients receive it.'],
['Attempt','Owned profile, stable UUID, source and content version.','Validate profile link and preserve idempotency across platforms.'],
],[90,205,195])
sub('Proposal, not a mandatory schema','These names describe responsibilities, not final table names or an approved migration. An agent may choose a simpler coherent implementation after inspecting the current schema. Required invariants matter more than matching this vocabulary.')
sub('Do not elevate device or teacher trust','Knowing a device UUID, profile ID or pairing code is not enough to read a student\'s results. Authenticate the actor and validate its relationship to the target object. A teacher role by itself must not authorize global result queries. Browser practice must obtain authorization directly from the student session, not from a fabricated device credential.')

page(15,'Cloud repository change map')
sub('Identity and authentication','Add the agreed student registration/login/account lifecycle, study-profile ownership and account-scoped APIs. Preserve staff authentication or migrate it intentionally. Define browser sessions and device account sessions separately where their threat and offline requirements differ. Do not store Supabase server keys, database secrets or raw account passwords on devices.')
sub('Authorization and schema','Extend backend/app/db/models.py and Alembic with account/profile links, institute membership and student recipients/selections as needed. Update API dependencies to validate both device trust and profile ownership. Add student-only queries and institute-scoped teacher queries. Existing server_user_id strings are not a substitute for verified ownership constraints.')
sub('Content and distribution','Separate general-library visibility from device assignments. Update backend/app/services/access.py and content routes deliberately. Keep exact-byte storage and immutable content logic. Decide whether to add new student/profile-scoped catalogue endpoints or version the existing device contract; do not silently broaden every authenticated device\'s access to all published content.')
sub('Web application','Replace the main student journey in web/components/portal.tsx or split into dedicated student, institute and restricted operations shells. Implement account/profile selection, library browsing, web practice, owned result history and blank analytics. Keep API configuration centralized. Update the proxy/route boundaries so student traffic is not accidentally routed through admin-only assumptions.')
sub('Attempts and browser practice','Extend ingestion to distinguish browser and device sources while keeping stable UUIDs, transactions, conflicts and content version snapshots. Validate caller-to-profile ownership. Define scoring trust: current device payloads submit a score/correctness snapshot; browser-created attempts need a deliberate validation strategy. Do not claim anti-cheating or certified scoring integrity without implementing it.')
sub('Operations and tests','Reuse health/readiness, private storage, secret hygiene and reproducible builds. Add cross-account and cross-institute authorization tests, link-code abuse/replay tests, independent library access and browser/Pi end-to-end tests. Update deployment variables/docs only when implementation introduces real configuration needs. No particular auth provider is selected by this specification.')

page(16,'Device repository change map')
sub('Login gate and routing','Change startup/profile navigation so an unauthenticated person cannot create a new ordinary profile. Introduce a signed-in main-account context, account-owned sub-profile management and explicit account switching/logout behavior. Preserve local startup checks and recovery. Keep authentication/network work off the GUI thread so the device remains responsive.')
sub('Local schema and ownership mapping','Add durable cloud account/profile identifiers and link/sync metadata in local migrations. Treat current profiles as legacy/unclaimed until a safe ownership association is confirmed. Preserve attempts, answers, content versions and local IDs during this transition. New profiles must carry a verified owner or an explicitly allowed offline pending-owner state, never an invented default owner.')
sub('Pairing and credentials','Extend app/auth and app/api flows to support student-controlled account/profile linking. Preserve device credential separation, secure local storage and revocation. Replace the assumption that admin approval is required for independent students. Show the intended account/profile at link time and handle mismatches, expiry and cancellation visibly.')
sub('Library and institute work','Support the student\'s personally selected library content independently of assignments. Display optional institute work in the correct profile. Separate downloaded physical bytes from profile visibility and progress. Keep download validation, atomic import and old-version retention. Expand schema/model subjects only through a compatible agreed contract.')
sub('Sync, history and offline use','Update app/sync payloads and worker validation to include the agreed ownership/link representation and platform source. A background worker may hold device transport trust but must route each item to its rightful account/profile. Preserve UUIDs and durable acknowledgements. Account switching must never relabel old pending attempts as the newly active student.')
sub('Pi deployment and usability','Graphical launcher and sync service must use the same data/credential/environment paths. Test real Pi Zero resource use, keyboard/touch input, offline resume and reboot persistence. Add a dependable, intentional exit or maintenance path for operators because the reported fullscreen behavior caused difficulty. Automatic startup/background service activation remains a separate task, not assumed complete.')

page(17,'Cross-platform synchronization and history')
sub('Identity is the first contract','Before syncing a result, resolve authenticated actor -> account -> study profile -> device/local profile link where relevant. Validate this server-side. Local profile identifiers may collide between installations; retain their device/account namespace. A profile label such as NEET is editable metadata, not a unique identity.')
sub('Profile lifecycle and conflicts','Specify who can create, rename, archive and restore a profile, which changes sync, and what happens when web and Pi edit while disconnected. Proposed baseline: stable IDs, explicit archive/tombstone state and deterministic conflict rules; never delete historical attempts because a profile name changes. Account merges and profile transfers require a separate verified process, not code entry alone.')
sub('Attempts must remain immutable evidence','Each completed attempt keeps its UUID, owning study profile, source, content version, result snapshot and response set. Retries of the same completed payload must create one server attempt. A changed payload with the same identity must surface a conflict. If the ownership mapping is unavailable, quarantine/retry the upload rather than silently attaching it to another profile.')
sub('Shared history without false equivalence','Website and Pi attempts should be visible under the same owned profile, but two distinct attempts must not collapse just because they share a pack, time or score. Conversely, network retries must not create duplicates. Store enough source/context metadata to explain where an attempt originated without exposing private device data to unrelated viewers.')
sub('Library and work delivery','Distinguish published content, a student\'s choice, a teacher assignment, physical installation and completion. These have different lifecycles. The server should express which profile is eligible for which content/work, and the Pi should persist delivery status safely. Downloading a new version must not rewrite an already started assessment.')
sub('Logout, membership removal and revocation','Define cache access and pending-upload handling before implementation. Proposed principle: prevent unauthorized viewing while preserving completed work for its rightful owner. Institute removal affects sharing according to approved policy; it does not automatically erase student-owned history. A revoked device requires reauthentication/relink recovery, not loss of SQLite data.')

page(18,'Migration and compatibility safeguards')
sub('Inventory before changing anything','Record actual cloud and Pi deployed versions, schema revisions, current account/device/profile counts, and the non-secret deployment configuration. Take verified database backups and device SQLite backups through the existing supported process. Record a rollback procedure. The inspected workspaces alone do not establish the hosted release revision.')
sub('Add first, replace later','Use additive cloud and local migrations before enabling new ownership requirements. Keep existing admin publishing and device sync available during a controlled transition where necessary. Introduce explicit contract versions or compatible optional fields, with a defined old-client policy. Do not rely on startup to perform destructive production migrations.')
sub('Legacy profiles and results','Current local profiles can exist without a cloud owner. Present an explicit claim/import decision under an authenticated account, with proof and collision handling. Do not assign every profile on a Pi to the first student who logs in. Preserve original device/local IDs, attempt UUIDs and result versions. Unresolved legacy items should remain recoverable, not be discarded or globally exposed.')
sub('Legacy staff and devices','Current admin/teacher accounts need intentional mapping into staff or institute structures; the teacher role does not automatically prove institute ownership. Already paired devices may retain technical credentials while their profiles are linked to student owners. Revocation/re-pairing must not duplicate accounts or reassign another student\'s history.')
sub('Rollout gates','Use disposable accounts and a test institute first. Verify independent students without a teacher, multi-profile use, account isolation on shared hardware, membership isolation and mixed old/new client behavior. Then deploy behind a deliberate transition plan. Verify data reconciliation before tightening compatibility and removing old routes.')
sub('Non-negotiable preservation','Do not reset Supabase, make storage public, copy service keys to browsers/devices, rewrite historical scores, discard pending attempts, or break the exact-version resume contract. Repository contents and operational dashboards are implementation assets, not authorization to broaden access to real student data.')

page(19,'Proposed implementation sequence and acceptance')
table([
['Phase','Deliverable','Acceptance gate'],
['1. Clarify policy','Account model, offline rights, profile linking, institute sharing and exam scope.','Decisions documented; no silent assumptions from assistant suggestions.'],
['2. Identity foundation','Student login, owned profiles, additive cloud/device mapping.','No anonymous creation; cross-account access rejected; legacy data retained.'],
['3. Self-service linking','Account/profile code flow independent of staff.','Each profile links correctly; no admin approval; expired/replayed/mismatched codes rejected.'],
['4. Student library','Student-first shell, general catalogue, personal selection and Pi delivery.','Independent student downloads/uses content without institute or assignment.'],
['5. Web practice/history','Browser runner and unified owned result history.','Website and Pi results reach the correct profile; retry/conflict rules preserved.'],
['6. Institutes','Groups, enrollment, student recipients and scoped teacher access.','Teacher A cannot see institute B; unconnected students stay private.'],
['7. Analytics placeholder','Reserved student and teacher views only.','No invented metrics or fabricated charts.'],
['8. Migration/pilot','Backups, compatibility, physical-Pi and hosted acceptance.','Offline/reboot/resume, security and data reconciliation proven.'],
],[65,190,235])
sub('Essential scenario set','Test an independent student with multiple exam profiles; a Pi with several profiles; two unrelated accounts if that policy is allowed; browser and Pi attempts for one profile; an optional institute student; membership removal; expired links; revoked device credentials; interrupted uploads and downloads; content version upgrades during active attempts; and legacy unclaimed profiles.')
sub('Completion meaning','The redesign is complete only when those agreed scenarios work end to end in the intended user interfaces and authorization is enforced in the backend. A successful build, renamed dashboard or one happy-path pairing test is not sufficient.')

page(20,'Open decisions: do not guess','PART IV / DECISION REGISTER')
table([
['ID','Decision needed','Why it blocks a final design'],
['D01','Can multiple unrelated accounts share one Pi?','Determines account switching, cache isolation and local login UX.'],
['D02','First login online, then offline unlock? For how long?','The assistant proposed this; user confirmation is not recorded.'],
['D03','Can a previously authenticated student create profiles offline?','Login-before-creation does not specify offline permission.'],
['D04','Which side generates the profile link code, and when?','Must reconcile initial login, device trust and per-profile linking.'],
['D05','What does a teacher enrollment code identify?','Device-wide PIN must not expose unrelated accounts or profiles.'],
['D06','What student history/statistics can an institute see?','All personal practice vs assigned work vs selected profiles remains unspecified.'],
['D07','What consent, withdrawal and retention rules apply?','Controls joining, leaving and teacher access revocation.'],
['D08','Which auth provider and account recovery process?','No provider, verification method or password-reset flow selected.'],
['D09','What constitutes NEET/JEE/UPSC support?','Current subject schema/question engine has narrower coverage.'],
['D10','How are libraries organized, curated and licensed?','Multiple libraries requested; catalogue taxonomy and access model are open.'],
['D11','Which analytics metrics and calculations?','Explicitly deferred; keep the board blank.'],
['D12','How should existing profiles/results be claimed?','Avoid incorrect ownership or loss during migration.'],
],[35,215,240])
sub('Approved versus recommended','Student-first access, account-before-profile creation, multiple study profiles, independent self-service linking, general library, website/Pi use, optional institute assignments and a deferred analytics board are user requirements. Consent mechanics, specific route/table names, offline session policy and detailed rollout architecture in this document are proposals or open decisions.')

page(21,'Source map and next-agent instructions')
sub('Cloud code references (relative to E:\\startup-cloud)','backend/app/main.py and config.py: app creation, production checks, CORS and service setup. backend/app/db/models.py: current entities and relationships. backend/app/services/auth.py: staff sessions/passwords. backend/app/services/access.py: device assignment-based content access. backend/app/api/routes/admin.py: staff content/results/devices. routes/pairing.py, attempts.py, content.py and heartbeat.py: device contracts. schemas/pack.schema.json: current subject/question constraints.')
sub('Cloud web and operational references','web/components/portal.tsx: actual staff-oriented navigation and UI. web/lib/api.ts and web/app/api/admin/[...path]/route.ts: browser helper and same-origin proxy. docs/CLOUD_PRE_DEPLOYMENT_READINESS.md: historical local verification. docs/DEPLOYMENT.md, RENDER_DEPLOYMENT.md and VERCEL_DEPLOYMENT.md: prepared hosting guidance. backend/tools/smoke_supabase.py: disposable live regression flow.')
sub('Device references (relative to E:\\startup)','app/config.py: environment and data paths. app/ui/app.py, controller.py and router.py: UI entry/navigation. app/core/models.py and app/assessment.py: assessment domain/orchestration. app/data/repo.py and migrations: local persistence. app/auth/pairing.py and credentials.py: device pairing/trust. app/sync and tools/sync_once.py: attempt synchronization. app/content and tools/sync_content.py: verified content acquisition.')
sub('Device design/acceptance references','docs/UI_FLOW.md: current profile-first navigation, PIN limits and update activation caveat. docs/CLOUD_CONNECTION.md and DEVICE_CLOUD_CONTRACT.md: current connectivity/pairing workflow. docs/HOSTED_ACCEPTANCE_TEST.md: original hardware acceptance checklist; its pending wording predates the user\'s later reported success. scripts/systemd/assessdev-sync.service: example background service, not proof of activation on the actual Pi.')
sub('Start here, next agent','Read this whole handoff and the latest user clarifications. Inspect both repositories and their instructions. Confirm D01-D12 as needed before dependent work. Preserve current data and working content/sync behavior. Implement the student journey as a real identity/ownership change, not a cosmetic dashboard conversion. Keep analytics empty. Update source contracts, tests, migration instructions and the product specification together.')
para('Evidence boundary: source inspected for this document on 28 October 2026; hosted/Pi success is user-reported. No secrets, real student data, device credentials or production connection strings are included.', 'SmallCustom')

def decorate(canvas, doc):
    canvas.saveState()
    w,h=A4
    canvas.setStrokeColor(colors.HexColor('#D9E2E7'))
    canvas.line(48,45,w-48,45)
    canvas.setFont('Helvetica',8)
    canvas.setFillColor(colors.HexColor('#586B7A'))
    canvas.drawString(48,31,'ASSESSMENT PLATFORM  |  CURRENT STATE + STUDENT-FIRST REDESIGN')
    canvas.drawRightString(w-48,31,str(doc.page))
    canvas.restoreState()

pdf=OUT/'Assessment_Platform_Current_State_and_Student_First_Redesign.pdf'
doc=SimpleDocTemplate(str(pdf),pagesize=A4,rightMargin=48,leftMargin=48,topMargin=46,bottomMargin=61,
                      title='Assessment Platform: Current State and Student-First Redesign',
                      author='Product and Engineering Handoff',pageCompression=1)
doc.build(story,onFirstPage=decorate,onLaterPages=decorate)
print(pdf)
