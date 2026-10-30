# Workspace Guidelines: Student Web Frontend & UX

These instructions govern all frontend and UX design/engineering work across `startup-cloud/web`.

## Product Principles

1. **Student-First & Calm Educational Tone**
   - The interface is built for learners, not administrators or engineers.
   - Maintain a clean, calm, distraction-free aesthetic with purposeful whitespace and readable typography.
   - Avoid aggressive gradients, neon accents, dark "hacker/crypto" themes, or dense data tables.

2. **Task-Oriented & Clear Hierarchy**
   - Every screen, section, and card must have exactly **ONE primary action**.
   - Navigation hierarchy:
     - **Primary**: Home (`/home`), Library (`/library`), Practice (`/practice`), History (`/history`)
     - **Secondary**: Profiles (`/profiles`), Account & Devices (`/account`), Institute (`/institutes`)
   - Home is the default landing experience answering: *Who am I? What should I do next? What is my device status? What did I do recently?*

3. **Simple, Human Language**
   - Use natural phrasing: "Ready to practice", "Preparing on device", "Waiting for device", "Ready on Pi", "Remove from Practice".
   - Never expose raw metadata or engineering jargon in standard UI (e.g. no "Selected / Latest available version", no UUIDs, no internal revision integers).

4. **One Canonical State Per Concept (No Duplication)**
   - Exactly **ONE status and action area** per content pack and linked device.
   - Impossible to render conflicting states simultaneously (e.g. `Ready on Pi` + `Send to Pi`).
   - Single canonical delivery state machine: `Not on device` → `Queued` → `Waiting for device` → `Device received` → `Downloading` → `Installing` → `Ready on Pi` (and removal lifecycle).

5. **State Resilience (Complete States)**
   - Every component must define all states: `default`, `hover`, `active`, `focus-visible`, `disabled`, `loading` (geometry-matched skeleton), `error` (actionable recovery), and `empty` (friendly text + direct CTA).
   - Never rely solely on transient toasts for critical mutations—card/button state must persist visually.

6. **Accessibility Standard (WCAG 2.2 AA Baseline)**
   - Native HTML elements first (`<button>`, `<a>`, `<label>`, `<input>`); minimal ARIA.
   - Visible focus indicators (`focus-visible`) preserved on all interactive elements.
   - Full keyboard operability (Tab order, Enter, Space, Escape on dialogs).
   - Minimum touch target size: 48px height/width on mobile.
   - Programmatic labels for all inputs and icon buttons.
   - Automated accessibility audits verified via `axe-core`.

7. **Responsive Design**
   - First-class support for Desktop (1440px), Tablet (1024px), and Mobile (390px).
   - Adapt layout structures (grid/flex) rather than just shrinking desktop cards; handle mobile navigation cleanly.

8. **Browser Verification Required**
   - Every UI refactor or bugfix must be verified rendered in a real browser via Playwright (`msedge` channel) before completion.
   - Check rendered layout, absence of horizontal viewport overflow, zero unhandled console errors, and successful end-to-end interactions.
