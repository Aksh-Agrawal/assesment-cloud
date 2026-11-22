# Architecture Audit & Design: QR-Based Mobile Quick Add Questions

> Current implementation note (22 November 2026): Quick Add now renders the shared
> Create or Import editor. The additive import API and durable worker supersede
> the temporary PDF-only architecture proposed below. This original design is
> retained as historical context; do not use its automatic delivery assumptions,
> proposed signed-upload path, or version-1-only wording as current behavior.
> See [current API](UNIVERSAL_IMPORT_API.md) and
> [implementation/verification report](UNIVERSAL_UPLOAD_IMPLEMENTATION_REPORT.md).
> QR tokens still expire after ten minutes and recheck the original live grant.
> Refreshing a valid link lists only imports created by that session. Device
> polling projects durable processing/review/failure state through its existing
> protocol. Publication does not automatically send a pack to a Pi.

This document serves as the Phase 1 architectural audit and technical specification for introducing QR-based mobile question uploads to the Offline Assessment ecosystem.

---

## 1. Existing System Audit

### 1.1 Existing Web Upload Path
- **UI Entrypoint**: `startup-cloud/web/components/student-uploads.tsx`
  - Validates client-side JSON files (capped at 25 MB) and provides an interactive question builder form.
  - Interactive validation via `POST /api/v1/student/uploads/preview`.
  - Publication via `POST /api/v1/student/uploads` (for new packs) or `PUT /api/v1/student/uploads/{set_id}` (for new versions).
  - Practice selection via `POST /api/v1/student/profiles/{profile_id}/library` with body `{"set_id": "<set_id>"}`.
- **Backend Route**: `startup-cloud/backend/app/api/routes/uploads.py`
  - Auth: Enforces authenticated student session (`account: Student`).
  - Helper `save_pack(session, storage, content, now, *, owner_id=None, existing=None)`:
    1. Ensures default subject ("Student Practice") and chapter ("Private Question Sets") records exist in `subjects` and `chapters` tables.
    2. Upserts `QuestionSet` row (`set_id=content["set"]["id"]`, `owner_account_id=owner_id`, `archived=False`).
    3. Validates pack bytes through `shared.validator.validate_pack_bytes(data)`.
    4. Computes exact SHA-256 and writes bytes to storage (`key = f"pack-{valid.sha256}.json"`, `storage.put(key, data)`).
    5. Inserts `QuestionPack` record (`is_active=True`, metadata, `storage_path=key`).
    6. Inserts `ContentVersion` record (`state="PUBLISHED"`, `data=data`, `pack_id=pack.id`).

### 1.2 Question-Pack Schema & Validator
- **Canonical Schema**: `startup-cloud/schemas/pack.schema.json`
- **Validation Engine**: `startup-cloud/shared/validator.py` (`validate_pack_bytes`, `validate_pack_data`)
- **Key Constraints**:
  - `schema_version`: Must be integer `1`.
  - `set`: Object containing `id` (1–100 chars, alphanumeric/hyphens/underscores), `version` (int >= 1), `title` (1–200 chars), `subject` (1–64 chars), `chapter` (1–200 chars), and `marking` object (`correct`, `wrong`, `skip` numeric values).
  - `questions`: Array of question objects:
    - `id`: Non-empty string, unique across the set.
    - `position`: 1-indexed strictly consecutive integers (1, 2, ..., N).
    - `question_text`: Non-empty string.
    - `options`: Exactly 4 options with keys `"A"`, `"B"`, `"C"`, `"D"` in strict sequence, each having non-empty `text`.
    - `correct_key`: Must be one of `"A"`, `"B"`, `"C"`, `"D"`.
    - `explanation`: Optional string.
    - `media_ref`: `null` (or valid relative path if media exists).

### 1.3 Student-Upload Publication Logic
To publish a private student pack, the backend creates:
1. `QuestionSet`: `set_id="student-" + uuid4().hex`, `owner_account_id=account.id`
2. `QuestionPack`: Immutable pack metadata record
3. `ContentVersion`: With `state="PUBLISHED"`
4. `SavedLibraryItem`: Automatically saved to My Library collection for the account
5. `LibrarySelection`: Selected for the active `StudyProfile`
6. `ProfileContentDelivery`: Queued (`status="queued"`, `operation="install"`) for delivery to the linked Raspberry Pi.

### 1.4 `saved_library_items` Behavior
- Table: `saved_library_items(account_id, set_id, status ['saved', 'removed'], created_at, updated_at)`
- Functions: `save_to_collection(set_id)` in `backend/app/api/routes/library.py`.
- Effect: Controls appearance in student's "My Library" / saved collection.
- Publication of mobile uploads MUST automatically add the new pack to `saved_library_items` using `status="saved"`.

### 1.5 `library_selections` Behavior
- Table: `library_selections(id, student_account_id, study_profile_id, set_id, version_policy, status ['active', 'removed'], created_at, updated_at)`
- Functions: `add(profile_id, body)` in `backend/app/api/routes/library.py`.
- Effect: Binds the question set to a specific `StudyProfile` for practice and offline device provisioning.

### 1.6 `profile_content_deliveries` Behavior
- Table: `profile_content_deliveries(id, selection_id, link_id, status, operation, revision, acknowledged_pack_id, created_at, updated_at)`
- Lifecycle states: `queued` → `device_seen` → `downloading` → `downloaded` → `installed` (or `failed`, `removed`).
- Device synchronization:
  - Pi calls `GET /api/v1/profile-content/{link_id}/operations` to discover desired installations and removals.
  - Pi downloads pack via `GET /api/v1/profile-content/{link_id}/packs/{set_id}/{version}`.
  - Pi acknowledges delivery via `POST /api/v1/profile-content/{link_id}/status`.
  - Functions: `sync_profile_deliveries` in `startup/app/content/profile_library.py`.

### 1.7 Supabase Storage Integration
- Storage abstraction: `ObjectStorage` protocol in `backend/app/services/storage.py` implemented by `LocalStorageBackend` and `SupabaseStorageBackend`.
- Target private bucket: `assessment-packs`.
- Objects stored under hash-addressed keys like `pack-{sha256}.json`.
- For mobile uploads:
  - Temporary object namespace: `mobile-imports/{account_id}/{session_id}/{safe_filename}`.
  - Upload mechanism: Backend generates scoped signed upload capability for direct upload to private Supabase Storage (or standard multipart fallback for local backend).
  - Credentials: Raw service role key is NEVER exposed to mobile browser; only browser-safe upload capability or server-proxied streaming is utilized.

### 1.8 StudyProfile & Device Ownership Model
- **Device Credential**: The Raspberry Pi authenticates with an immutable bearer token issued during device pairing.
- **Account & Device Binding**:
  - `account_device_links` maps `Device` to `StudentAccount`.
  - `profile_device_links` maps `StudyProfile` to `Device` with a local profile ID (e.g., `cloud-{profile_id}`).
- **Security Rule**:
  - The Pi CANNOT dictate account ownership. The backend resolves `Device` from `DeviceCredential`, resolves active `AccountDeviceLink`, and confirms that the requested `study_profile_id` belongs to `account_id` and is actively linked to the device via `ProfileDeviceLink`.

---

## 2. Reused Services & Non-Duplication Matrix

| Capability | Existing Service / Location | Reuse Plan |
| :--- | :--- | :--- |
| **Pack Validation** | `shared.validator.validate_pack_bytes` | Used identically for manual mobile questions and parsed PDF questions. |
| **Pack Saving & Versioning** | `backend.app.api.routes.uploads.save_pack` | Canonical pack creation logic reused directly. |
| **Saved Library Items** | `backend.app.api.routes.library.save_to_collection` | Adds newly published mobile packs to `saved_library_items`. |
| **Practice Selection** | `backend.app.api.routes.library.add` | Adds newly published mobile packs to `library_selections`. |
| **Device Delivery Queue** | `backend.app.api.routes.library.send` | Creates `ProfileContentDelivery` (`status='queued'`) for active linked devices. |
| **Device Sync Pipeline** | `app.content.profile_library.sync_profile_deliveries` | Pi downloads, verifies, installs, and acknowledges via existing pipeline. |
| **Storage Abstraction** | `backend.app.services.storage.make_storage` | Manages raw uploads and published pack artifacts. |
| **Device Authentication** | `backend.app.api.dependencies.authenticate_device` | Authenticates Pi requests to initiate sessions and poll status. |

---

## 3. QR Mobile Quick Add Architecture

```text
Raspberry Pi (Device)                Cloud Backend (FastAPI)              Mobile Web Browser (/quick-add/[token])
       │                                       │                                            │
       ├─ POST /mobile-upload-sessions ───────>│                                            │
       │  (auth: DeviceCredential, local_prof) │ Verify device+profile ownership            │
       │<─ 201 Created (session_id, QR URL) ───┤ Create mobile_upload_sessions row         │
       │                                       │ (token_hash, 10-min expiry)                │
       ├─ Renders QR Code (Segno)              │                                            │
       │  Polls status every 2-3s ────────────>│                                            │
       │                                       │                                            │
       │                                       │<─ GET /mobile-upload-sessions/token ───────┤
       │                                       │   Validate token & session state           │
       │                                       ├─ 200 OK (Profile name, context) ──────────>│
       │                                       │   Session status -> PHONE_CONNECTED        │
       │<─ Status: PHONE_CONNECTED ────────────┤                                            │
       │                                       │                                            │
       │                                       │<─ POST /mobile-upload-sessions/token/upload┤ (PDF or JSON)
       │                                       │   Save to storage & trigger parse job      │
       │                                       ├─ 202 Accepted ────────────────────────────>│
       │<─ Status: PROCESSING ─────────────────┤                                            │
       │                                       │ Parse PDF with PyMuPDF                     │
       │                                       │ Extract candidates & confidence            │
       │                                       │ Session status -> NEEDS_REVIEW             │
       │                                       │<─ GET /mobile-upload-sessions/token ───────┤
       │                                       ├─ Return candidate questions ──────────────>│
       │                                       │                                            │
       │                                       │                                            ├─ Student reviews, edits,
       │                                       │                                            │  fills missing answers
       │                                       │<─ POST /token/publish (Reviewed questions) ┤
       │                                       │ Canonical save_pack()                      │
       │                                       │ + save_to_collection()                     │
       │                                       │ + add() to Practice                        │
       │                                       │ + queue ProfileContentDelivery             │
       │                                       ├─ 200 OK (Published pack info) ────────────>│
       │<─ Status: SYNCING_TO_DEVICE ──────────┤ Session status -> COMPLETED                │
       │                                       │                                            │
       │ Normal device sync runs               │                                            │
       │ Pi downloads & installs pack          │                                            │
       │ Pi acknowledges delivery              │                                            │
       │ Pi screen transitions to:             │                                            │
       │ "Ready to practice"                   │                                            │
```

---

## 4. Key Design Decisions

1. **Token Security**:
   - 32-byte cryptographically secure random token (`secrets.token_urlsafe(32)`).
   - Only `sha256(token)` is stored in the database.
   - Capability QR URL: `<web_origin>/quick-add/<raw_token>`.
   - Never leaks student ID, profile ID, or device credentials in the URL.
2. **Session Lifetime & Invalidation**:
   - Default lifetime: 10 minutes (`expires_at = now + 600s`).
   - Starting a new session on the device for the same profile cancels any prior pending sessions.
   - Once published, session status is marked `completed` and cannot be reused (idempotency key protection).
3. **Pure Cloud PDF Extraction**:
   - Extraction runs on the Cloud backend using PyMuPDF (`fitz` / `pymupdf`).
   - Low-confidence items (e.g. uncertain answer keys) are flagged with `needs_answer=True`.
   - Student MUST review and confirm candidate questions before canonical publication.
4. **Zero Duplication of Content Engine**:
   - Mobile publish routes candidate questions directly into `save_pack` and the existing delivery pipeline.
   - Resulting packs are standard canonical packs visible in Web Library, My Library, and offline on the Pi.

## Authorization and abuse controls (current implementation)

QR creation requires the active device credential, active device-account ownership, an active StudyProfile, and an active profile-device link. The device-bound status and cancel operations check the owning device. The browser capability token is high-entropy and expires after ten minutes; every token use now rechecks that the original account, device, profile and link are still active. Revoking the link cancels the capability.

The 8-character short-code exchange is rate-limited to 30 requests per direct peer IP per 60 seconds. The limiter is process-local and resets on process restart; production deployment with multiple workers should also enforce an IP-based rate limit at the trusted ingress/WAF. The application does not trust client-supplied forwarded-IP headers for this limit.
