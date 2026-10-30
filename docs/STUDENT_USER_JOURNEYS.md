# Student Assessment Platform: User Journeys & Flow Specifications

This document defines the canonical student workflows across the `startup-cloud` web frontend. The user interface must guide students naturally through these journeys without requiring external documentation.

---

## Journey A: First Practice to History (Web Practice Flow)

**Goal**: Student logs in, discovers content, practices directly in the browser, and reviews completed results.

```text
[ Sign in / Register ]
       │
       ▼
[ Select Active Study Profile (e.g. Alex · Primary 6) ]
       │
       ▼
[ Student Home ] ─── "What should I do next?" ───► [ Browse Library ]
                                                         │
                                                         ▼
[ Library Discovery ] ─── [ Add to Practice ] ───► [ ✓ In Practice ]
                                                         │
                                                         ▼
                                              [ Practice & Downloads ]
                                                         │
                                                         ▼
                                               [ Practice on Web ]
                                                         │
                                                         ▼
                                              [ Focused Browser Test ]
                                              (Questions, Confidence, Flags)
                                                         │
                                                         ▼
                                                [ Confirm & Submit ]
                                                         │
                                                         ▼
                                                [ Assessment Results ]
                                                         │
                                                         ▼
                                                [ Practice History ]
                                                 (Review Answers)
```

### Key UI Invariants:
1. `Add to Practice` gives instant, persistent feedback (`Adding…` → `✓ In Practice`).
2. Browser practice reduces all unrelated site chrome to maximize focus.
3. Once completed, the attempt immediately appears in **History** with accurate score, accuracy %, and timestamp.

---

## Journey B: Device Delivery Flow (Send to Raspberry Pi)

**Goal**: Student selects practice content in cloud and sends it to their linked Raspberry Pi assessment device for offline work.

```text
[ Library Discovery ]
       │
       ▼
[ Add to Practice ]
       │
       ▼
[ Practice & Downloads ]
       │
       ▼
[ Assessment Device Block: "Alex's Raspberry Pi" ]
       │
       ├─ If not yet sent: [ Send to Pi ]
       │
       ├─ [ Queued ] ──────► "Waiting for device..." (device offline)
       │
       ├─ [ Device seen ] ─► "Preparing on device..."
       │
       ├─ [ Downloading ] ─► "Downloading..." (progress indicator)
       │
       ├─ [ Installing ] ──► "Installing..." (progress indicator)
       │
       └─ [ Installed ] ───► [ ✓ Ready on Pi ] (persistent badge)
                             (Impossible to click "Send to Pi" again)
```

### Key UI Invariants:
1. **ONE pack × ONE linked Pi = EXACTLY ONE Assessment Device status block**.
2. Impossible to render `Ready on Pi` and `Send to Pi` simultaneously for the same device/pack.
3. State automatically updates via polling; no manual "Refresh delivery status" button required.

---

## Journey C: Content Removal Lifecycle Flow

**Goal**: Student removes completed or unwanted packs from Practice, ensuring clean local removal on the Raspberry Pi while keeping historical attempts safe.

```text
[ Practice & Downloads ]
       │
       ▼
[ Action: Remove from Practice ]
       │
       ▼
[ Confirm Removal Dialog ] ─── "Content will be removed from your Pi. Past test scores are safe."
       │
       ▼
[ Assessment Device Block: Single Removal State ]
       │
       ├─ Step 1: "Removal requested..."
       ├─ Step 2: "Waiting for device..."
       ├─ Step 3: "Removing locally..."
       └─ Step 4: [ Removed ] ───► Pack disappears from Practice collection.
```

### Key UI Invariants:
1. No conflicting actions displayed while removal is pending (`Send to Pi` is disabled/hidden).
2. Pack is retained in removal state until device acknowledges or retry is executed.
3. History records for past attempts on this pack remain intact.

---

## Journey D: Global StudyProfile Context Switching

**Goal**: Student switches between profiles (e.g. "Primary 6" to "O-Level") from anywhere in the application.

```text
[ Any Page ] ─── Header: [ Alex · Primary 6 ▼ ]
                           │
                           ├─ Click to switch: [ Sam · O-Level ]
                           │
                           ▼
                  [ Active Profile Switched ]
                           │
         ┌─────────────────┼──────────────────┐
         ▼                 ▼                  ▼
  [ Home Updates ]   [ Library Updates ]   [ Practice Updates ]
  (Recent tests)     (Selected packs)      (Device deliveries)
```

### Key UI Invariants:
1. Active profile is prominently visible in the AppShell header at all times.
2. Changing the profile immediately updates Home, Library, Practice, and History without requiring navigation to a settings page.

---

## Journey E: Custom Question Creation (Manual & Advanced Import)

**Goal**: Student or parent authors a custom question set and practices or sends it to the Raspberry Pi.

```text
[ Library ] ───► [ My Uploads ] ───► [ Create Question Set ]
                                            │
               ┌────────────────────────────┴──────────────────────────┐
               ▼                                                       ▼
      [ Recommended: Manual Builder ]                        [ Advanced: Import JSON ]
      - Title, Subject, Chapter                              - Download Template
      - Question text                                        - Select JSON file
      - Options A, B, C, D                                   - [ Validate ] ──► Schema Feedback
      - Correct Key selector                                 - [ Upload ]
      - [ + Add Question ]                                             │
               │                                                       │
               └────────────────────────────┬──────────────────────────┘
                                            ▼
                                  [ Save & Publish ]
                                            │
                                            ▼
                                  [ Available in Library ]
                                            │
                                            ▼
                                  [ Add to Practice ] ──► [ Send to Pi / Web Practice ]
```

### Key UI Invariants:
1. Manual creation is the primary, accessible path for ordinary students.
2. JSON import provides clear client-side validation errors before upload.
3. Created sets appear under "My Uploads" with standard `[ Add to Practice ]` capability.
