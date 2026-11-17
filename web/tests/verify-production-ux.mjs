import { createRequire } from "node:module";
import { mkdtempSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { spawn, spawnSync } from "node:child_process";
import assert from "node:assert/strict";
import { seedJeeMainStream } from "./browser-stream-fixture.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const axePath = require.resolve("axe-core/axe.min.js");

const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "prod-verify-"));
const screenshotsDir = process.env.UX_SCREENSHOTS && resolve(process.env.UX_SCREENSHOTS);
if (screenshotsDir) mkdirSync(screenshotsDir, { recursive: true });

const webOrigin = "http://localhost:3110";
const apiOrigin = "http://127.0.0.1:8110";

const env = {
  ...process.env,
  ENVIRONMENT: "development",
  STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "verify.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin,
  CORS_ALLOWED_ORIGINS: webOrigin,
  API_URL: apiOrigin,
  NEXT_PUBLIC_API_URL: apiOrigin,
  CONTENT_STORAGE_PATH: join(temporary, "content"),
};

const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const backend = spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8110", "--no-access-log"], {
  cwd: root,
  env,
  stdio: ["ignore", "ignore", "inherit"],
});
const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3110"], {
  cwd: process.cwd(),
  env,
  stdio: ["ignore", "ignore", "inherit"],
});

let browser;
const failures = [];

async function ready(url) {
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(url)).ok) return;
    } catch {
      /* wait */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("Server did not become ready: " + url);
}

async function runAxeAudit(page, screenName, viewportName) {
  await page.addScriptTag({ path: axePath });
  const results = await page.evaluate(async () => {
    // @ts-ignore
    return await window.axe.run({
      runOnly: {
        type: "tag",
        values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
      },
    });
  });

  for (const violation of results.violations) {
    failures.push(`${screenName} (${viewportName}): ${violation.id} ${violation.nodes.map((node) => node.target.join(" ")).join(", ")}`);
  }
}

async function checkTouchTargetsAndOverflow(page, screenName, viewportName) {
  const issues = await page.evaluate(() => {
    const problems = [];
    if (document.documentElement.scrollWidth > window.innerWidth) {
      problems.push(`Horizontal scroll overflow: scrollWidth=${document.documentElement.scrollWidth} > innerWidth=${window.innerWidth}`);
    }

    const interactive = document.querySelectorAll("main button, main a, main input:not([type=hidden]), main select, header button, header a, header select, nav a, dialog button, summary");
    for (const el of interactive) {
      const rect = el.getBoundingClientRect();
      const style = window.getComputedStyle(el);
      if (rect.width === 0 || rect.height === 0 || style.display === "none" || style.visibility === "hidden") {
        continue;
      }
      if (window.innerWidth <= 450 && (rect.height < 48 || rect.width < 48)) {
        problems.push(`Touch target below 48px: <${el.tagName.toLowerCase()}> "${el.getAttribute("aria-label") ?? el.textContent?.trim().slice(0, 30)}" ${rect.width}×${rect.height}px`);
      }
    }
    return problems;
  });

  for (const issue of issues) failures.push(`${screenName} (${viewportName}): ${issue}`);
}

try {
  await ready(apiOrigin + "/health");
  await ready(webOrigin + "/login");
  seedJeeMainStream(root, python, env);

  browser = await chromium.launch({
    headless: true,
    channel: process.env.BROWSER_CHANNEL || "msedge",
    executablePath: process.env.BROWSER_EXECUTABLE,
  });

  const viewports = [
    { name: "desktop", width: 1440, height: 900 },
    { name: "tablet", width: 1024, height: 768 },
    { name: "mobile", width: 390, height: 844 },
  ];

  console.log("=== STARTING FULL PRODUCTION UX VERIFICATION ===");

  // 1. Setup Student Account & Seed Content
  const context = await browser.newContext();
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(e.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().startsWith("Failed to load resource:")) {
      consoleErrors.push(message.text());
    }
  });

  // Seed demo published content & admin user
  const publicationScript = [
    "import os",
    "from pathlib import Path",
    "from fastapi.testclient import TestClient",
    "from backend.app.main import create_app",
    "from backend.app.config import Settings",
    "from backend.tools.seed_demo_library import seed",
    "from backend.app.db.models import AdminUser",
    "from backend.app.services.auth import password_hash",
    "app=create_app(Settings.from_environment())",
    "with TestClient(app) as c:",
    " with app.state.session_factory() as s:",
    "  s.add(AdminUser(email='admin@test',role='admin',password_hash=password_hash('admin-password'))); s.commit()",
    " with app.state.session_factory() as s:",
    "  seed(s, app.state.storage)",
    " c.headers['Origin']=os.environ['WEB_ORIGIN']",
    " assert c.post('/api/v1/admin/auth/login',json={'email':'admin@test','password':'admin-password'}).status_code==200",
    " row=c.post('/api/v1/admin/content/upload',content=Path('content/sample_biology.json').read_bytes()).json()",
    " base='/api/v1/admin/content/versions/'+str(row['id'])",
    " assert c.post(base+'/validate').status_code==200",
    " assert c.post(base+'/publish').status_code==200",
    " assert c.put(base+'/student-library',json={'enabled':True}).status_code==200",
  ].join("\n");

  const publication = spawnSync(python, ["-c", publicationScript], { cwd: root, env, encoding: "utf8" });
  assert.equal(publication.status, 0, publication.stderr);
  console.log("Published test content.");

  // Register Student Account
  await page.goto(webOrigin + "/register");
  await page.getByLabel("Display name").fill("Alex Student");
  await page.getByLabel("Email", { exact: true }).fill("alex@student.test");
  await page.getByLabel("Password", { exact: true }).fill("student-password-123");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL(webOrigin + "/home");
  console.log("Registered test student.");
  await page.goto(webOrigin + "/profiles");

  // Create Profile 1: Primary 6
  await page.getByLabel("Profile name").fill("Alex");
  await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileId = page.url().split("/").at(-1);
  console.log("Created test study profile.");

  // Pair Assessment Device
  const intentResponse = await fetch(apiOrigin + "/api/v1/pairing/request", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_id: crypto.randomUUID(), device_name: "Alex's Raspberry Pi" }),
  });
  const intent = await intentResponse.json();

  await page.goto(webOrigin + "/account");
  await page.getByLabel("Pairing code").fill(intent.pairing_code);
  await page.getByRole("button", { name: "Connect Raspberry Pi", exact: true }).click();
  const connectionDialog = page.getByRole("dialog", { name: "Confirm device connection" });
  await connectionDialog.waitFor();
  await page.keyboard.press("Escape");
  await connectionDialog.waitFor({ state: "hidden" });
  const connectButton = page.getByRole("button", { name: "Connect Raspberry Pi", exact: true });
  assert.equal(await connectButton.evaluate((button) => button === document.activeElement), true);
  await connectButton.click();
  await connectionDialog.waitFor();
  await page.route("**/api/student/devices/connect", (route) => route.fulfill({
    status: 503,
    json: { detail: "Connection could not be approved. Try again." },
  }), { times: 1 });
  await connectionDialog.getByRole("button", { name: "Connect", exact: true }).click();
  await connectionDialog.getByRole("alert").getByText("Connection could not be approved. Try again.").waitFor();
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await page.getByRole("button", { name: "Disconnect Device", exact: true }).waitFor();
  await page.getByText("Waiting for Raspberry Pi to finish connecting", { exact: true }).waitFor();
  assert.equal(await page.getByText("Offline", { exact: true }).count(), 0);
  await page.getByText("Attempt sync status unavailable", { exact: true }).waitFor();
  await page.goto(webOrigin + "/home");
  await page.getByText("Waiting for Raspberry Pi to finish connecting", { exact: true }).waitFor();
  assert.equal(await page.getByText("Offline", { exact: true }).count(), 0);

  await page.route("**/api/student/profiles", (route) => route.fulfill({
    status: 503,
    json: { detail: "Study profiles are temporarily unavailable." },
  }), { times: 1 });
  await page.reload();
  await page.getByRole("alert").getByText("Study profiles are temporarily unavailable.").waitFor();
  await page.getByRole("button", { name: "Retry loading workspace" }).click();
  await page.getByRole("heading", { name: "Welcome, Alex Student." }).waitFor();

  // Claim pairing from device side
  const claim = await fetch(apiOrigin + "/api/v1/pairing/" + intent.session_id + "/claim", {
    method: "POST",
    headers: { "X-Pairing-Claim": intent.claim_secret },
  });
  const credential = (await claim.json()).credential;

  // Simulate Pi syncing profiles to complete link establishment
  const state = await fetch(apiOrigin + "/api/v1/device-account", {
    headers: { Authorization: "Bearer " + credential },
  });
  const claimedLink = (await state.json()).profiles[0];
  console.log("Linked test Raspberry Pi.");

  // Add Cell Practice pack to Practice
  await page.goto(webOrigin + "/library/" + profileId);
  await page.getByLabel("Search title").fill("Cell");
  await page.getByRole("button", { name: "Filter library", exact: true }).click();
  await page.getByRole("heading", { name: /^Cell Practice 1/ }).waitFor();
  await page.getByRole("button", { name: "Add to Practice", exact: true }).first().click();
  await page.getByText("Added to Practice.", { exact: true }).waitFor();

  // Submit through the same authenticated API used by the web runner.
  async function practiceRequest(method, path, data) {
    const response = await page.request.fetch(webOrigin + "/api/student/" + path, {
      method, data, headers: { Origin: webOrigin },
    });
    assert.ok(response.ok(), await response.text());
    return response.json();
  }
  const draft = await practiceRequest("POST", "profiles/" + profileId + "/practice/start", {
    attempt_id: crypto.randomUUID(), set_id: "biology-cell-practice-01",
  });
  const attemptPath = "practice/" + draft.attempt_id;
  draft.progress.phase = "submit_confirm";
  Object.assign(draft.progress.responses[0], { selected_key: "B", confidence: "sure" });
  const saved = await practiceRequest("PATCH", attemptPath, {
    revision: draft.revision, mutation_id: crypto.randomUUID(), progress: draft.progress,
  });
  await practiceRequest("POST", attemptPath + "/submit", { revision: saved.revision });

  // Test across all 3 viewports and capture screenshots
  const screens = [
    { name: "01-home", url: webOrigin + "/home" },
    { name: "02-profiles", url: webOrigin + "/profiles" },
    { name: "03-library", url: webOrigin + "/library/" + profileId },
    { name: "04-practice", url: webOrigin + "/practice/" + profileId },
    { name: "05-history", url: webOrigin + "/history/profile/" + profileId },
    { name: "06-institutes", url: webOrigin + "/institutes" },
    { name: "07-account", url: webOrigin + "/account" },
    { name: "08-analytics", url: webOrigin + "/analytics/" + profileId },
  ];

  for (const vp of viewports) {
    console.log(`\nTesting Viewport: ${vp.name.toUpperCase()} (${vp.width}x${vp.height})`);
    await page.setViewportSize({ width: vp.width, height: vp.height });

    for (const screen of screens) {
      await page.goto(screen.url);
      await page.waitForLoadState("networkidle");

      // Verify no horizontal overflow
      await checkTouchTargetsAndOverflow(page, screen.name, vp.name);

      // Run Axe accessibility scan
      await runAxeAudit(page, screen.name, vp.name);

      if (screenshotsDir) {
        await page.screenshot({ fullPage: true, path: join(screenshotsDir, `${screen.name}-${vp.width}-${vp.name}.png`) });
      }
      if (screen.name === "08-analytics") {
        const analyticsNavigation = page.getByRole("navigation", { name: "Analytics sections" });
        const range = page.getByLabel("Attempt range");
        await range.selectOption("5");
        for (const tab of ["Knowledge Map", "Recovery", "Retention", "Exam Strategy", "Overview"]) {
          if (tab === "Knowledge Map" && vp.name === "desktop") {
            const request = /\/analytics\/knowledge\?view=map&window=5$/;
            let release;
            const gate = new Promise(resolve => { release = resolve; });
            await page.route(request, async route => {
              await gate;
              await route.fulfill({ status: 503, json: { detail: "Try again." } });
            }, { times: 1 });
            await analyticsNavigation.getByRole("button", { name: tab, exact: true }).click();
            try {
              await page.getByText("Loading confidence results.").first().waitFor();
            } finally {
              release();
            }
            await page.getByRole("alert").getByText("The knowledge map is unavailable.").waitFor();
            await page.getByRole("button", { name: "Try again", exact: true }).click();
          } else {
            await analyticsNavigation.getByRole("button", { name: tab, exact: true }).click();
          }
          await page.getByRole("heading", { level: 1, name: tab === "Overview" ? "Analytics overview" : tab }).waitFor();
          assert.equal(await range.inputValue(), "5");
          await page.waitForLoadState("networkidle");
          assert.equal(await page.getByRole("alert").count(), 0);
          if (tab === "Knowledge Map") {
            await page.getByText("Unassessed", { exact: true }).first().waitFor();
            await page.getByLabel("Subject", { exact: true }).selectOption("biology");
            await page.getByLabel("Chapter", { exact: true }).selectOption("cell: the unit of life");
            const wrong = page.getByRole("button", { name: /Confident but incorrect/ });
            await wrong.press("Enter");
            assert.equal(await wrong.getAttribute("aria-pressed"), "true");
            await page.getByRole("button", { name: /^Cell Theory/ }).press("Enter");
            const review = page.getByRole("link", { name: "Review web answer", exact: true });
            await review.waitFor();
            assert.equal(await review.getAttribute("href"), "/history/" + draft.attempt_id + "/question/bio-cell-q0001");
            await page.getByLabel("Metric", { exact: true }).selectOption("high_confidence_error_rate");
            await page.getByLabel("Time range", { exact: true }).selectOption("all");
            await page.getByLabel("Trend topic", { exact: true }).selectOption("selected");
            await page.getByText("View dated values (1)", { exact: true }).click();
            await page.getByText("100% · 1 Sure answer", { exact: true }).waitFor();
            await page.getByRole("heading", { name: "What should you revise next?" }).waitFor();
            await page.getByRole("link", { name: "Review attempt", exact: true }).waitFor();
            await checkTouchTargetsAndOverflow(page, "Knowledge topic detail", vp.name);
            await runAxeAudit(page, "Knowledge topic detail", vp.name);
            if (screenshotsDir) {
              await page.screenshot({ fullPage: true, path: join(screenshotsDir, `knowledge-${vp.name}.png`) });
            }
            if (vp.name === "desktop") {
              await review.click();
              await page.waitForURL(/\/history\/[^/]+\/question\/bio-cell-q0001$/);
              await page.getByRole("heading", { name: "Question review", exact: true }).waitFor();
              await page.goto(screen.url);
              await range.selectOption("5");
            }
          }
          await checkTouchTargetsAndOverflow(page, "Analytics " + tab, vp.name);
          await runAxeAudit(page, "Analytics " + tab, vp.name);
        }
      }
      if (screen.name === "03-library") {
        await page.getByLabel("Search title").fill("Cell");
        await page.getByRole("button", { name: "Filter library", exact: true }).click();
        await page.getByRole("button", { name: "View details", exact: true }).first().click();
        const details = page.getByRole("dialog", { name: "Pack details", exact: true });
        await details.getByRole("link", { name: "Start browser practice", exact: true }).waitFor();
        assert.equal(await details.getByRole("link", { name: "Start browser practice", exact: true }).count(), 1);
        await runAxeAudit(page, "pack details", vp.name);
        await page.keyboard.press("Escape");
        await details.waitFor({ state: "hidden" });
      }
    }

    const mobile = vp.width === 390;
    await page.goto(webOrigin + "/home");
    const toggle = page.getByRole("button", { name: "Toggle navigation menu" });
    if (mobile) await toggle.press("Enter");
    const nav = page.getByRole("navigation", { name: mobile ? "Student mobile navigation" : "Study workspace" });
    const primary = nav.getByRole("group", { name: "Study", exact: true });
    await primary.getByRole("link", { name: "Home" }).waitFor();
    assert.deepEqual(await primary.getByRole("link").allTextContents(), ["Home", "Library", "Practice", "History"]);
    assert.equal(await primary.getByRole("link", { name: "Home" }).getAttribute("aria-current"), "page");
    const secondary = nav.getByRole("group", { name: "Study tools and settings", exact: true });
    assert.deepEqual(await secondary.getByRole("link").allTextContents(), ["Profiles", "Account & Devices", "Institute", "Analytics"]);
    await page.waitForFunction((href) => document.querySelector(`a[href="${href}"]`), "/institutes/" + profileId);
    assert.equal(await secondary.getByRole("link", { name: "Institute" }).getAttribute("href"), "/institutes/" + profileId);
    if (mobile) {
      await checkTouchTargetsAndOverflow(page, "open navigation", vp.name);
      await runAxeAudit(page, "open navigation", vp.name);
      await primary.getByRole("link", { name: "Home" }).press("Escape");
      assert.equal(await toggle.getAttribute("aria-expanded"), "false");
      assert.equal(await toggle.evaluate((button) => button === document.activeElement), true);
      await toggle.press("Space");
    }
    await primary.getByRole("link", { name: "History" }).press("Enter");
    await page.waitForURL(webOrigin + "/history/profile/" + profileId);
  }

  // 2. Strict Invariant Check: ONE Pack x ONE Linked Pi = ONE AssessmentDeviceStatus Block
  console.log("\nVerifying Single Canonical Device Status Block Invariant...");
  await page.goto(webOrigin + "/practice/" + profileId);
  await page.getByRole("heading", { name: "Practice & Downloads", exact: true }).waitFor();
  await page.getByRole("button", { name: "Send to Pi", exact: true }).waitFor();

  const deviceBoxesCount = await page.locator(".pi-device-status-canonical").count();
  assert.equal(deviceBoxesCount, 1, `Expected exactly 1 canonical AssessmentDeviceStatus box, found ${deviceBoxesCount}`);

  // Send to Pi and verify state machine
  await page.getByRole("button", { name: "Send to Pi", exact: true }).click();
  await page.getByText(/^(Queued|Waiting for device)$/).waitFor();

  // Invariant check: While Queued, impossible to render Send to Pi button
  assert.equal(
    await page.getByRole("button", { name: "Send to Pi" }).count(),
    0,
    "Send to Pi button must not render while Queued"
  );
  console.log("  ✓ Invariant maintained: Queued suppresses Send to Pi");

  // Simulate Pi downloading & installation
  const deviceHeaders = { Authorization: "Bearer " + credential };
  const catalogRes = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/catalog?local_profile_id=" + claimedLink.local_profile_id, {
    headers: deviceHeaders,
  });
  assert.equal(catalogRes.status, 200);
  const pack = (await catalogRes.json()).packs[0];
  assert.ok(pack, "The device catalog must contain the selected pack");
  for (const [status, label] of [["device_seen", "Device received"], ["downloading", "Downloading"], ["downloaded", "Installing"], ["installed", "Ready on Pi"]]) {
    const response = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/status", {
      method: "POST",
      headers: { ...deviceHeaders, "Content-Type": "application/json" },
      body: JSON.stringify({ local_profile_id: claimedLink.local_profile_id, set_id: pack.set_id, version: pack.version, status }),
    });
    assert.equal(response.status, 200);
    await page.locator(".pi-device-status-canonical").getByText(label, { exact: true }).waitFor();
    assert.equal(await page.getByRole("button", { name: "Send to Pi", exact: true }).count(), 0);
  }

  // Reload Practice and verify single canonical block in Installed state
  await page.reload();
  await page.getByText("Ready on Pi", { exact: true }).waitFor();
  const installedDeviceBoxesCount = await page.locator(".pi-device-status-canonical").count();
  assert.equal(installedDeviceBoxesCount, 1, "Exactly 1 canonical box after reload");

  // Invariant check: In installed state, impossible to render Send to Pi button
  assert.equal(
    await page.getByRole("button", { name: "Send to Pi" }).count(),
    0,
    "Send to Pi must NEVER appear when pack is installed"
  );
  console.log("Installed status persists after reload.");

  assert.deepEqual(consoleErrors, [], "Zero unhandled console errors required");
  assert.equal(failures.length, 0, failures.join("\n"));
  console.log("\n=== ALL PRODUCTION UX QUALITY GATES PASSED! ===");
} catch (err) {
  console.error("Verification failed:", err);
  process.exitCode = 1;
} finally {
  await browser?.close();
  backend.kill();
  web.kill();
}
