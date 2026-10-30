# Assessment Cloud Design System Specification (`DESIGN.md`)

## 1. Visual Tone & Product Principles
- **Educational & Calm**: Soft sage/slate neutrals (`#f7f9f6`, `#ffffff`, `#132c24`) with deep evergreen primary accent (`#185a42`).
- **Distraction-Free**: Purposeful whitespace, clean subtle borders (`1px solid #d5e0d7`), soft natural elevation (`0 2px 8px rgba(18, 44, 34, 0.05)`), zero aggressive neons, gradients, or dark crypto themes.
- **Task-Oriented & Single Focus**: Every screen and card has exactly **ONE primary action**.
- **Accessible Baseline**: WCAG 2.2 AA compliant contrast ($\ge 4.5:1$ text, $\ge 3:1$ UI controls), minimum $48\text{px}$ touch targets on mobile, visible focus indicators (`:focus-visible`).
- **Consistent Page Width**: Standard centered application shell with `max-width: 1240px` and responsive padding (`24px` desktop/tablet, `16px` mobile).

---

## 2. Design Tokens

### 2.1 Colors & Semantic Palette
```css
:root {
  /* Brand & Accents */
  --color-primary: #185a42;          /* Calm forest evergreen */
  --color-primary-hover: #124633;    /* Deep hover state */
  --color-primary-active: #0c3325;   /* Active state */
  --color-primary-subtle: #e8f3ee;   /* Subtle tinted background */
  --color-primary-border: #9dc4b1;   /* Soft primary border */
  --color-primary-text: #ffffff;     /* High-contrast button text */

  /* Surfaces & Backgrounds */
  --color-bg-app: #f7f9f6;           /* Warm off-white/sage canvas */
  --color-surface-card: #ffffff;     /* Pure white card surface */
  --color-surface-subtle: #f0f4f1;   /* Light gray/green tinted surface */
  --color-surface-muted: #eaf0eb;    /* Secondary surface */
  --color-surface-overlay: rgba(14, 34, 26, 0.65); /* Modal overlay */

  /* Typography & Ink (WCAG AA compliant contrast) */
  --color-text-main: #132c24;        /* Deep evergreen ink (> 11:1 on white) */
  --color-text-secondary: #3b5248;   /* Muted text (> 5.5:1 on white) */
  --color-text-muted: #546d62;       /* Subtle meta text (> 4.5:1 on white) */
  --color-text-inverse: #ffffff;

  /* Lines & Borders */
  --color-border: #d5e0d7;           /* Standard card and input border */
  --color-border-subtle: #e4ede6;    /* Divider lines */
  --color-border-focus: #185a42;     /* Focus outline */
  --color-focus-ring: #0284c7;       /* Keyboard focus ring */

  /* Status Tokens */
  --color-status-success-bg: #ecfdf5;
  --color-status-success-text: #065f46;
  --color-status-success-border: #a7f3d0;

  --color-status-info-bg: #eff6ff;
  --color-status-info-text: #1e40af;
  --color-status-info-border: #bfdbfe;

  --color-status-warning-bg: #fffbeb;
  --color-status-warning-text: #92400e;
  --color-status-warning-border: #fde68a;

  --color-status-danger-bg: #fef2f2;
  --color-status-danger-text: #991b1b;
  --color-status-danger-border: #fecaca;
}
```

### 2.2 Typography Scale
- **Page Title (`h1`)**: `30px – 34px`, `font-weight: 700`, `letter-spacing: -0.02em`, `line-height: 1.2`
- **Section Title (`h2`)**: `20px – 24px`, `font-weight: 600`, `letter-spacing: -0.01em`, `line-height: 1.3`
- **Card Title (`h3`)**: `16px – 18px`, `font-weight: 600`, `line-height: 1.4`
- **Body Text**: `14px – 15px`, `font-weight: 400`, `line-height: 1.6`, `color: var(--color-text-secondary)`
- **Metadata / Caption**: `12px – 13px`, `font-weight: 500`, `color: var(--color-text-muted)`

### 2.3 Spacing Rhythm & Layout Scale
- **Scale**: `4px`, `8px`, `12px`, `16px`, `20px`, `24px`, `32px`, `48px`, `64px`
- **Container**: `max-width: 1240px`, centered with `auto` horizontal margins.
- **Card Padding**:
  - Desktop/Tablet: `20px 24px`
  - Mobile: `16px`
- **Border Radii**:
  - Badges & Pills: `6px` or `9999px` (fully rounded chips)
  - Inputs & Small Buttons: `8px`
  - Cards & Modals: `12px`

### 2.4 Elevation & Shadows
- `--shadow-sm`: `0 1px 3px rgba(18, 44, 34, 0.04), 0 1px 2px rgba(18, 44, 34, 0.02)`
- `--shadow-md`: `0 4px 12px rgba(18, 44, 34, 0.06), 0 1px 3px rgba(18, 44, 34, 0.03)`
- `--shadow-lg`: `0 10px 25px -3px rgba(18, 44, 34, 0.08), 0 4px 8px -2px rgba(18, 44, 34, 0.03)`

---

## 3. Button & Interactive Hierarchy

- **Primary Button (`.button-primary`)**:
  - Forest green background (`#185a42`), white bold text, `48px` minimum touch target height.
  - Used for the **single primary action** on the card or view (e.g. `[ Continue practice ]`, `[ Add to Practice ]`, `[ Start Practice ]`).
- **Secondary Button (`.button-secondary`)**:
  - White surface with crisp border (`1px solid #d5e0d7`), dark text (`#132c24`), hover subtle sage background (`#f0f4f1`).
  - Used for auxiliary actions (e.g. `[ View details ]`, `[ Edit profile ]`).
- **Danger Button (`.button-danger`)**:
  - Soft red tinted surface (`#fef2f2`), red border (`#fecaca`), dark red text (`#991b1b`).
  - Used exclusively for destructive actions (e.g. `[ Disconnect Device ]`, `[ Archive profile ]`, `[ Remove from My Library ]`).
- **Tab Chip (`.tab-chip`)**:
  - Rounded pill filter (`border-radius: 9999px`), active green state, inactive clean white.

---

## 4. Header & Navigation Architecture

- **Desktop ($\ge 1024\text{px}$)**:
  - **Brand Lockup**: Bold "Assessment" wordmark + spaced tagline "Your space to study".
  - **Primary Navigation**: `Home`, `Library`, `Practice`, `History` with active indicators.
  - **Utility Cluster**:
    - Global Study Profile Selector: `Alex · NEET ▾`
    - Device Status Indicator: `Device ●`
    - Account & Secondary Navigation: Link to `Account`, `Institute`, `Staff portal`.
  - **No desktop hamburger**: Desktop navigation is directly visible and cleanly integrated.
- **Mobile ($< 1024\text{px}$)**:
  - Clean top bar with brand lockup, active profile pill, and mobile hamburger button.
  - Accessible mobile menu drawer with primary and secondary routes.

---

## 5. Single Canonical Assessment Device Status Invariant

$\text{ONE pack} \times \text{ONE linked Pi} = \text{ONE AssessmentDeviceStatus block}$
1. `Not on device` → Label: "Ready to send", CTA: `[ Send to Pi ]`
2. `Queued` → Label: "Queued - device is offline. It will download when the Pi reconnects.", CTA: none (Send to Pi suppressed)
3. `Device received` → Label: "Device received", Step 1/4 progress bar
4. `Downloading` → Label: "Downloading…", Step 2/4 progress bar
5. `Installing` → Label: "Installing…", Step 3/4 progress bar
6. `Ready on Pi` → Label: "✓ Ready on Pi", Step 4/4 progress bar, CTA: none (NEVER show Send to Pi)
7. Removal lifecycle: `Removal requested` → `Device received` → `Removing locally` → `Removed` (with `[ Retry ]` on failure).

## Components

- `web/components/student-library.tsx`: existing Library/Practice cards; independent account collection actions.
- `web/components/assessment-device-status.tsx`: one current device state per pack/device; active timelines only.

## Decisions

- 2026-10-31 — Keep existing tokens, card layout and responsive rules. My Library is saved account membership; Practice remains profile membership. Device status follows current Practice intent and delivery revision. Remove/re-add supersedes prior operations. Loading uses the existing card/button geometry; error recovery remains visible. No new animation or visual theme.
