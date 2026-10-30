# Student Web Platform: Workflows & Architecture Guide

This document describes the end-to-end information architecture, user journeys, state machines, and operational contracts for the student-facing web platform.

---

## 1. Information Architecture & Navigation

The student platform follows a strict separation of concerns to ensure the interface is immediately understandable without onboarding or documentation.

```
STUDENT PLATFORM NAVIGATION
├── Home                  Dashboard overview, active profile greeting, Pi status & quick actions
├── Profiles              Study Profile manager (create, switch, edit, archive, safe-delete)
├── Library               Discovery engine for available content (Official, Sample, My Uploads)
├── Practice & Downloads  Action center for active StudyProfile (Web practice & Pi synchronization)
├── History               Archive of completed assessments (Web + Raspberry Pi)
├── Institute             Classrooms, enrollments, and teacher-assigned coursework
├── Analytics             Performance breakdowns by profile and exam context
└── Account & Devices     Account security, profile quotas, and Raspberry Pi hardware pairing
```

### 1.1 Distinct Page Purposes

| Page | Purpose | What Belongs Here | What Does NOT Belong Here |
| :--- | :--- | :--- | :--- |
| **Library** | Discovery | Official packs, Sample packs, Uploaded packs, Institute curriculum | Download states, offline sync, practice attempts |
| **Practice & Downloads** | Action Center | Selected packs, "Start Practice", "Send to Pi", delivery progress | Unselected content discovery |
| **History** | Records Archive | Completed assessments, scores, question review, breakdown | Discovery cards, pending deliveries |
| **Account & Devices** | Hardware & Auth | Account email, Raspberry Pi pairing code, sync health, disconnect | Study profile creation/switching |

---

## 2. Study Profile Context & Lifecycle

Study Profiles isolate curriculum, practice selections, and attempt histories for students preparing for multiple distinct examinations (e.g. NEET, JEE, Foundation).

### 2.1 Quotas & Constraints
- **Maximum 3 Active Profiles**: Enforced both client-side (button disabled with clear warning badge) and server-side (`HTTP 409 Conflict` if attempting to create a 4th active profile).
- **Global Context Bar**: On all profile-scoped pages (`Library`, `Practice & Downloads`, `History`, `Institute`, `Analytics`), the top header displays the active profile dropdown (`Study Profile: [Name] ▼`). Switching profiles immediately refreshes the active data without requiring a visit to the Profiles page.

### 2.2 Profile Management Actions

```
[ Active Profiles (X of 3) ]
  ├── Select Profile     -> Switches active context across all views & persists in localStorage
  ├── Edit / Rename      -> Renames profile or updates target exam context
  ├── Archive Profile    -> Hides profile from active switcher while permanently preserving attempt history
  ├── Restore Profile    -> Reactivates an archived profile (subject to the 3 active profile quota)
  └── Safe Delete        -> Hard deletes profile ONLY IF zero attempts/sessions exist.
                            If assessment history exists, rejects deletion and instructs student to Archive.
```

---

## 3. Library & "Add to Practice" Workflow

The Library provides a clean, decluttered catalog of question sets. Each card features a clear visual hierarchy with exactly one primary action.

```
┌────────────────────────────────────────────────────────┐
│ Cell Biology                               [ Sample ]  │
│ Biology • 20 questions • Version 1                     │
│                                                        │
│ A short practice set covering cells and organelles.     │
│                                                        │
│ [ Add to Practice ]                    ⋯ More Details  │
└────────────────────────────────────────────────────────┘
```

### 3.1 "Add to Practice" State Machine

```mermaid
stateDiagram-v2
    [*] --> Idle: Unselected Pack
    Idle --> Adding: Click [ Add to Practice ]
    Adding --> InPractice: HTTP 201 Created / 200 OK
    Adding --> Failed: Network Error / API Failure
    InPractice --> Viewing: Click [ View in Practice ]
    Failed --> Adding: Click [ Retry ]
```

1. **Before Action**: Button displays `[ Add to Practice ]` (Primary).
2. **During Action**: Button displays `Adding…` (Disabled, wait cursor).
3. **After Success**:
   - Card button permanently changes to `✓ Added to Practice` or `✓ In Practice`.
   - Toast notification appears: `Added to Practice: [Pack Title]` with quick link `[ View in Practice ]`.
   - The card does **not** revert back to `Add to Practice`.
   - Re-clicking or idempotent calls succeed safely without duplicating records.
4. **On Failure**:
   - Inline card error message displays: `"Couldn't add this set to Practice. Try again."`
   - A dedicated `[ Retry ]` button is presented. Raw HTTP stack traces are never exposed to students.

---

## 4. Question Set Upload Wizard

Students and tutors can upload private JSON question sets or compose them using an interactive manual builder.

### 4.1 Step-by-Step Flow

```
Library -> My Uploads -> [ Create Question Set ] / [ Upload JSON ]
   │
   ▼
[ 1. Select / Drop File ]  (Inspects JSON structure, schema version, max 25 MB)
   │
   ▼
[ 2. Validate File ]       (Runs backend schema and integrity checks)
   │
   ├─► Valid   -> Shows summary: "✓ 20 questions • Biology" -> [ Upload / Save ]
   │
   └─► Invalid -> Shows humanized error panel:
                  "We found 2 problems:
                   - Question 4: Correct answer must be A, B, C or D.
                   - Question 7: Question text is missing."
```

### 4.2 Immediate Placement
Upon successful upload:
- Form automatically resets.
- Immediate feedback banner: `"Private question set saved."`
- The item appears directly in the student's `My Uploads` grid with an active `[ Add to Practice ]` action.

---

## 5. Practice & Raspberry Pi Synchronization

The `Practice & Downloads` page manages both web-based practice execution and offline Raspberry Pi delivery.

### 5.1 Browser Practice Lifecycle
1. **Setup**: Choose timed or untimed practice session.
2. **Execution**:
   - Clean question layout with 48px touch targets for answer options.
   - Autosave with immediate visual feedback.
   - Confidence tagging (`Sure` vs `Guessing`) for deeper revision insights.
   - Resilient state: Automatic recovery from network interruptions with explicit `[ Retry save ]`.
   - Full session resumption on page refresh.
3. **Submission & Results**: Immediate score computation, answer key breakdown, and historical archiving.

### 5.2 Raspberry Pi Delivery States

When a student selects `[ Send to Pi ]`:

```mermaid
flowchart LR
    A["Queued"] --> B["Device Received"]
    B --> C["Downloading"]
    C --> D["Downloaded"]
    D --> E["Ready on Pi"]
```

- **Queued**: Delivery record created; cloud is waiting for Pi polling.
- **Device Received**: Pi received the catalog update.
- **Downloading**: Content payload is transferring to local device storage.
- **Downloaded**: Transfer complete, awaiting local verification and unpacking.
- **Ready on Pi**: Fully installed and ready for zero-latency offline examination on the Raspberry Pi.

The page automatically polls device status in the background without requiring manual browser reloads.

---

## 6. Accessibility & Responsive Design Standards

- **Touch Targets**: All interactive elements (buttons, inputs, links, option pills) have a minimum height of 48px.
- **Keyboard Navigation**: Focus rings (`outline: 3px solid #174f99`) are visible across all navigation links, buttons, and form inputs.
- **Responsive Layout**:
  - Desktop (>= 1024px): Persistent navigation sidebar and multi-column content grids.
  - Mobile (< 1024px): Sliding navigation drawer with prominent hamburger toggle button and single-column touch cards.
  - Zero horizontal overflow (`scrollWidth <= innerWidth`) across all viewports.
