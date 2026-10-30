# Assessment Cloud Design System Specification (`DESIGN.md`)

## 1. Visual Tone & Product Principles
- **Educational & Calm**: Soft sage/slate neutrals (`#f8faf8`, `#ffffff`, `#183a30`) with deep evergreen primary accent (`#1a5c43`).
- **No Distraction**: Clean borders (`1px solid #d8e2dc`), soft shadows (`0 2px 8px rgba(24, 58, 48, 0.05)`), zero aggressive neons, gradients, or dark crypto themes.
- **Task-Oriented**: Every card and screen has exactly **ONE** primary call to action.
- **Accessible Baseline**: WCAG 2.2 AA compliant contrast ($\ge 4.5:1$ text, $\ge 3:1$ UI controls), minimum $48\text{px}$ touch targets, visible keyboard focus indicators (`:focus-visible`).

---

## 2. Design Tokens

### 2.1 Colors & Semantic Palette
```css
:root {
  /* Brand & Accents */
  --color-primary: #1a5c43;        /* Calm forest evergreen */
  --color-primary-hover: #144934;
  --color-primary-active: #0e3727;
  --color-primary-light: #e8f3ee;  /* Tint for active pills */
  --color-primary-text: #ffffff;

  /* Surfaces & Backgrounds */
  --color-bg-app: #f6f8f6;         /* Soft warm gray/green canvas */
  --color-surface-card: #ffffff;
  --color-surface-subtle: #f0f4f1;
  --color-surface-overlay: rgba(18, 40, 32, 0.65);

  /* Typography & Ink */
  --color-text-main: #142e25;      /* Deep evergreen ink */
  --color-text-secondary: #3b5248; /* AA compliant muted text */
  --color-text-muted: #536b61;     /* Contrast ratio >= 4.5:1 */
  --color-text-inverse: #ffffff;

  /* Lines & Borders */
  --color-border-subtle: #dbe4dd;
  --color-border-focus: #1a5c43;
  --color-focus-ring: #0284c7;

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

  --color-status-error-bg: #fef2f2;
  --color-status-error-text: #991b1b;
  --color-status-error-border: #fecaca;
}
```

### 2.2 Spacing & Radii
- **Spacing Scale**: 4px, 8px, 12px, 16px, 20px, 24px, 32px, 48px.
- **Card Padding**: 20px on desktop/tablet, 16px on mobile.
- **Border Radius**:
  - Small (pills/badges): 6px
  - Medium (buttons/inputs): 8px
  - Large (cards/modals): 12px

### 2.3 Typography Scale
- **Display / H1**: 28px – 32px (`font-weight: 700`, `letter-spacing: -0.02em`)
- **H2**: 20px – 22px (`font-weight: 600`, `letter-spacing: -0.01em`)
- **H3**: 16px – 17px (`font-weight: 600`)
- **Body**: 14px – 15px (`line-height: 1.5`, `color: var(--color-text-main)`)
- **Caption / Meta**: 12px – 13px (`color: var(--color-text-secondary)`)

---

## 3. Canonical Delivery State Machine

A content pack and linked Raspberry Pi can ONLY exist in ONE delivery state:
1. `not_sent` → Label: "Not on device", CTA: `[ Send to Pi ]`
2. `queued` → Label: "Waiting for device (offline)", CTA: disabled progress
3. `device_seen` → Label: "Preparing on device", CTA: active progress step 1
4. `downloading` → Label: "Downloading…", CTA: active progress step 2
5. `downloaded` (installing) → Label: "Installing…", CTA: active progress step 3
6. `installed` → Label: "✓ Ready on Pi", CTA: none / badge only (impossible to show "Send to Pi")
7. `removal_requested` → Label: "Removal requested", CTA: step 1
8. `removing` → Label: "Removing from device…", CTA: step 2
9. `removed` → Label: "Removed from device", CTA: item deleted
10. `failed` → Label: "Delivery failed", CTA: `[ Retry ]`

---

## 4. Component Inventory
- `AppHeader`: Persistent branding, active profile indicator (`Alex · Primary 6 ▾`), and institution links.
- `NavTabs`: Top-level tab navigation (`Home`, `Library`, `Practice`, `History`, `Profiles`, `Institute`, `Account`).
- `StudentHome`: Educational landing dashboard answering the 4 student questions.
- `ContentCard`: Card container with clean metadata, single primary action, and modal details.
- `AssessmentDeviceStatus`: The unified, deduplicated device state renderer.
- `BrowserPracticeRunner`: Focused, distraction-free test interface.
- `ManualQuestionBuilder`: Interactive question authoring wizard.
- `JsonUploadModal`: Validated JSON importer with humanized error feedback.
- `ConfirmDialog`: Accessible confirmation dialog for archiving and removal.
- `ToastBanner`: Non-blocking, accessible announcement banner with action links.
