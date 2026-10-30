# Student Web UX and Workflow Audit

**Audit Date**: October 2026  
**Scope**: Full application UX, navigation architecture, component duplication, device state machine presentation, responsive viewports (1440px, 1024px, 390px), accessibility (axe-core WCAG 2.2 AA), and visual hierarchy.  
**Tested Viewports**: Desktop (1440x900), Tablet (1024x768), Mobile (390x844).

---

## Executive Summary

The underlying assessment platform architecture is functional and robust, but the student-facing presentation suffers from:
1. **Severe Component & State Duplication**: Specifically in device delivery where conflicting statuses ("Ready on Pi" + "Send to Pi" / "Device received") appear simultaneously on the same card.
2. **Missing True "Home" Mental Model**: The landing page currently functions as an admin dashboard rather than answering the core student questions (*Who am I? What should I do next? What is my device doing? What did I do recently?*).
3. **Overloaded Content Cards & Cognitive Clutter**: Cards expose internal revision policies, raw metadata ("Selected / Latest available version"), multiple competing action buttons, and verbose technical status logs.
4. **Unclear Information Architecture**: 8 flat navigation items; "Library" and "Practice & Downloads" have overlapping responsibilities; JSON upload is treated as the primary content authoring tool.
5. **Accessibility & Contrast Issues**: Several muted labels fail WCAG 2.2 AA color contrast; button hierarchy lacks clear primary vs. secondary prioritization.

---

## Detailed Screen-by-Screen UX Audit

### 1. Home (`/` or `/home`)
- **Current Purpose**: Displays student name, profile select dropdown, in-progress practice, quick actions, device tile, and a list of text links.
- **Issue**: Lacks calm educational visual guidance; quick action buttons compete equally; profile switcher is duplicated between top header and page body; navigation links are dumped in a raw list at the bottom.
- **User Impact**: First-time students feel overwhelmed and do not know where to start or what their current focus should be.
- **Root Cause**: Home was built by assembling existing sub-components without a dedicated student-first information hierarchy.
- **Severity**: HIGH
- **Proposed Fix**: Rebuild Home around 4 student questions:
  1. *Who am I?* (Active learner greeting + instant profile switch)
  2. *What should I do next?* (Continue in-progress practice or pick up recommended set)
  3. *What did I do recently?* (Recent completed assessments with accuracy/score)
  4. *What is my device status?* (Linked Raspberry Pi connection and sync status)

### 2. Profiles (`/profiles` and `/profiles/[id]`)
- **Current Purpose**: Create, view, edit, switch, and archive study profiles (up to 3).
- **Issue**: Profiles are styled like generic database records; text labels fail contrast checks (`text-muted` on white); technical UUIDs or internal status labels are exposed; deletion vs. archiving distinction requires explanation.
- **User Impact**: Students think profiles are technical settings rather than learner identities (e.g. "Primary 6" or "Alex").
- **Root Cause**: Forms and cards use unstyled administrative inputs with low-contrast muted helpers.
- **Severity**: MEDIUM
- **Proposed Fix**: Style profiles as learner cards with distinct avatars, clear "Currently selected" badge, direct "Use this profile" primary action, and friendly copy clarifying that archiving frees a profile slot while safeguarding historical results.

### 3. Library (`/library` and `/library/[id]`)
- **Current Purpose**: Content discovery across Official packs, My Uploads, and Institute assignments.
- **Issue**: Shares the `StudentLibrary` component with Practice; cards display technical version policies ("Selected / Latest available version"); cards show device delivery progress even in discovery view; cards contain 4-5 buttons of equal visual weight.
- **User Impact**: Cognitive overload; students confuse discovering content with managing their active practice collection.
- **Root Cause**: Reusing a single component for both discovery and active practice management.
- **Severity**: BLOCKER
- **Proposed Fix**: Library has ONE purpose: *Find something to practice*. Cards prioritize Title, Subject/Chapter, Question count, Source badge, and exactly ONE primary action (`[ Add to Practice ]` or `✓ In Practice`). Remove detailed Pi delivery lifecycle from discovery cards entirely.

### 4. Practice & Downloads (`/practice` and `/practice/[id]`)
- **Current Purpose**: Manage active practice content for the profile, practice on web, or deliver to Raspberry Pi.
- **Issue**: **Critical rendering bug**: Cards render duplicate Assessment Device status sections simultaneously (e.g. "Ready on Pi" alongside "Send to Pi" or "Device received"). Heading says "Send to Raspberry Pi" even when content is already installed. Cards display a large, distracting "Refresh delivery status" button at the bottom. Destructive action says "Remove from My Library".
- **User Impact**: Extreme confusion. Students cannot tell if content is actually on their device, fear breaking their device sync, and do not understand the difference between Library and Practice.
- **Root Cause**: Disconnected state rendering: link mapping loops render a delivery row with button text `✓ Ready on Pi` while the section header remains "Send to Raspberry Pi", and orphaned/pending deliveries render a second delivery section.
- **Severity**: BLOCKER
- **Proposed Fix**:
  - Implement invariant: `ONE pack × ONE linked Pi = ONE AssessmentDeviceStatus block`.
  - Canonical delivery state machine: `Not on device` → `Queued` → `Waiting for device` → `Device received` → `Downloading` → `Installing` → `Ready on Pi` (and removal lifecycle).
  - Clean card layout: Browser practice section (`[ Practice on Web ]`) + Assessment Device section (`[ Send to Pi ]` or `✓ Ready on Pi`) + secondary actions (`[ View details ]`, `[ Remove from Practice ]`).
  - Automatic status refresh with a subtle inline refresh button in device details.

### 5. History (`/history` and `/history/profile/[id]`)
- **Current Purpose**: Review completed assessment attempts from both Web and Raspberry Pi.
- **Issue**: Source filtering is rudimentary; cards show raw ISO timestamps and technical IDs; no quick summary of overall accuracy or trend; review screen transition is abrupt.
- **User Impact**: Difficult for students or parents to quickly assess learning progress or review mistakes.
- **Root Cause**: Minimal presentation component that maps raw DB rows without educational framing.
- **Severity**: MEDIUM
- **Proposed Fix**: Educational history cards with clear score badges (e.g. "8/10 • 80%"), human-readable time ("Today at 4:30 PM"), distinct source pills ("Web Practice" vs "Raspberry Pi"), and a distraction-free Review modal/screen.

### 6. Institute (`/institute` and `/institute/[id]`)
- **Current Purpose**: View assigned institute homework, tests, and enrollment invitations.
- **Issue**: Separate from normal student workflow; unclear how institute assignments synchronize to the Raspberry Pi.
- **User Impact**: Students miss teacher assignments or struggle to start institute practice.
- **Root Cause**: Isolated sub-system with disconnected styling.
- **Severity**: MEDIUM
- **Proposed Fix**: Harmonize card designs with Library/Practice; clarify that institute assignments automatically synchronize to linked devices; provide direct "Start Assignment" action.

### 7. Account & Devices (`/account`)
- **Current Purpose**: Student credentials, paired Raspberry Pi hardware connection, pairing code flow.
- **Issue**: Dense, intimidating pairing form; color contrast violations on helper text; technical pairing session details exposed.
- **User Impact**: Intimidating hardware setup; students or parents struggle to pair device without technical help.
- **Root Cause**: Hardware engineering debug interface mixed into student settings.
- **Severity**: HIGH
- **Proposed Fix**: Reorganize into 3 calm cards:
  1. *Student Account* (Email, display name, logout)
  2. *Assessment Device* (Device status pill, last seen heartbeat, auto-sync toggle, disconnect)
  3. *Connect a Device* (Step-by-step visual pairing code entry: 1. Turn on Pi, 2. Enter code)

### 8. Browser Practice Assessment Flow (`/web-practice`)
- **Current Purpose**: Focused question answering, confidence rating, review, and submission.
- **Issue**: Standard application navigation is still partially present; timer/confidence rating can feel cramped on mobile; autosave error messages can be too technical.
- **User Impact**: Distractions during assessment; mobile tap targets on option buttons can feel tight.
- **Root Cause**: Embedded inside main layout without complete focused assessment isolation.
- **Severity**: HIGH
- **Proposed Fix**: Full-screen focused mode (minimal chrome), generous 48px+ option cards, clear progress indicator, review flag toggle, and smooth finish/results screen.

### 9. Content Upload & Creation (`/library` -> My Uploads)
- **Current Purpose**: Create custom questions or import existing question sets.
- **Issue**: JSON file upload is presented as the primary path, requiring students to write structured JSON files. Schema errors produce technical validation messages.
- **User Impact**: Ordinary students cannot create their own revision questions without coding skills.
- **Root Cause**: Backend API is JSON-native, and frontend simply exposed the raw API schema.
- **Severity**: HIGH
- **Proposed Fix**:
  - Primary path: **Manual Question Creator** (Title, Subject, Chapter, interactive Question 1..N builder with options A-D, correct key selector).
  - Secondary path: **Advanced: Import JSON** (with template download, validation preview, and humanized error explanations).

---

## Architectural Duplications & Dead UI Identified

1. **Duplicate Assessment Device UI**:
   - `student-library.tsx`: Lines 545-563 (removal box) + Lines 578-636 (delivery box) + Lines 638-644 (orphaned delivery rows).
   - Invariant violated: Multiple device boxes can render simultaneously on a single card.
2. **Duplicate Profile Switching UI**:
   - Header dropdown vs. Home hero dropdown vs. Profiles management list.
3. **Dead / Stale UI Controls**:
   - "Refresh delivery status" button below grid (redundant with automatic polling).
   - "Selected / Latest available version" text (redundant metadata).
   - "Browser • Ready" text badge next to "Practice on Web" button.
4. **Duplicate State Models**:
   - `chosenMap` vs `locallyAdded` vs `selection.deliveries` desynchronization during active mutations.

---

## WCAG 2.2 AA Automated & Manual Accessibility Findings

1. **Color Contrast Failures**:
   - `text-muted` (`#6b7280` on light gray backgrounds in profiles and account) produced contrast ratios $< 4.5:1$.
   - Must use accessible foreground token `#374151` or `#1f2937`.
2. **Touch Target Dimensions**:
   - Several secondary link buttons (`.btn-sm`) had heights of $36\text{px}$, below the mobile minimum of $44\text{px}$–$48\text{px}$.
3. **Screen Reader Announcements**:
   - Asynchronous mutations (Add to Practice, Send to Pi, Save Profile) lacked `aria-live="polite"` feedback containers, relying on visually rendered toast elements without screen-reader focus.

---

## Conclusion & Action Plan

This audit confirms that the refactor must address **architecture, component isolation, and information design** rather than mere styling. The prioritized roadmap:
- **Phase 2**: Fix duplicate Assessment Device rendering by implementing `AssessmentDeviceStatus`.
- **Phases 3-5**: Rebuild Information Architecture, global profile context, and student-first Home.
- **Phases 6-9**: Redesign Library (discovery) and Practice (active management) with clear action hierarchy.
- **Phases 10-21**: Asynchronous state resilience, terminology cleanup, manual question builder, loading/error states.
- **Phases 22-26**: Consolidate `DESIGN.md` design system tokens, responsive polish, and accessible routing.
- **Phases 27-37**: Dead UI cleanup, regression testing, and Playwright verification across all viewports.
