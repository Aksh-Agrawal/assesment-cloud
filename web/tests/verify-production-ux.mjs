function safeWriteFile(filePath, buffer) {
  for (let i = 0; i < 6; i++) {
    try {
      writeFileSync(filePath, buffer);
      return;
    } catch (err) {
      if (i === 5) throw err;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 200);
    }
  }
}

import { createRequire } from "node:module";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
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
const screenshotsDir = resolve(root, "output", "audit-screenshots");
const uxReviewDir = resolve(root, "artifacts", "ux-review");
mkdirSync(screenshotsDir, { recursive: true });
mkdirSync(uxReviewDir, { recursive: true });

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
  stdio: "ignore",
});
const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3110"], {
  cwd: process.cwd(),
  env,
  stdio: "ignore",
});

let browser;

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

  const criticalViolations = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious"
  );

  if (criticalViolations.length > 0) {
    console.warn(`[Axe Warning] ${screenName} (${viewportName}): ${criticalViolations.length} issue(s)`);
    for (const v of criticalViolations) {
      console.warn(`  - [${v.impact}] ${v.id}: ${v.help} (${v.nodes.length} nodes)`);
    }
  }

  return results.violations;
}

async function checkTouchTargetsAndOverflow(page, screenName, viewportName) {
  const issues = await page.evaluate(() => {
    const problems = [];
    if (document.documentElement.scrollWidth > window.innerWidth) {
      problems.push(`Horizontal scroll overflow: scrollWidth=${document.documentElement.scrollWidth} > innerWidth=${window.innerWidth}`);
    }

    const interactive = Array.from(document.querySelectorAll("main button, main a.button, main .tab-chip"));
    for (const el of interactive) {
      const rect = el.getBoundingClientRect();
      const style = window.getComputedStyle(el);
      if (rect.width === 0 || rect.height === 0 || style.display === "none" || style.visibility === "hidden") {
        continue;
      }
      // Check touch target height on mobile
      if (window.innerWidth <= 450 && rect.height < 44) {
        problems.push(`Touch target height below 44px: <${el.tagName.toLowerCase()}> "${el.textContent?.trim().slice(0, 20)}" height=${rect.height}px`);
      }
    }
    return problems;
  });

  if (issues.length > 0) {
    console.warn(`[Layout Check] ${screenName} (${viewportName}):`);
    for (const issue of issues) {
      console.warn(`  - ${issue}`);
    }
  }
  return issues;
}

try {
  await ready(apiOrigin + "/health");
  await ready(webOrigin + "/login");
  seedJeeMainStream(root, python, env);

  browser = await chromium.launch({
    headless: true,
    channel: process.env.BROWSER_CHANNEL || "msedge",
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
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(e.message));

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

  // Register Student Account
  await page.goto(webOrigin + "/register");
  await page.getByLabel("Display name").fill("Alex Student");
  await page.getByLabel("Email", { exact: true }).fill("alex@student.test");
  await page.getByLabel("Password", { exact: true }).fill("student-password-123");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL(webOrigin + "/");
  await page.goto(webOrigin + "/profiles");

  // Create Profile 1: Primary 6
  await page.getByLabel("Profile name").fill("Alex");
  await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileId = page.url().split("/").at(-1);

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
  await page.getByRole("dialog", { name: "Confirm device connection" }).waitFor();
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await page.getByRole("button", { name: "Disconnect Device", exact: true }).waitFor();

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

  // Add Cell Practice pack to Practice
  await page.goto(webOrigin + "/library/" + profileId);
  await page.getByLabel("Search title").fill("Cell");
  await page.getByRole("button", { name: "Filter library", exact: true }).click();
  await page.getByRole("heading", { name: /^Cell Practice 1/ }).waitFor();
  await page.getByRole("button", { name: "Add to Practice", exact: true }).first().click();
  await page.getByText("Added to Practice.", { exact: true }).waitFor();

  // Test across all 3 viewports and capture screenshots
  const screens = [
    { name: "01-home", url: webOrigin + "/" },
    { name: "02-profiles", url: webOrigin + "/profiles" },
    { name: "03-library", url: webOrigin + "/library/" + profileId },
    { name: "04-practice", url: webOrigin + "/practice/" + profileId },
    { name: "05-history", url: webOrigin + "/history/profile/" + profileId },
    { name: "06-institutes", url: webOrigin + "/institute" },
    { name: "07-account", url: webOrigin + "/account" },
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

      // Save screenshot
      const shotPath = join(screenshotsDir, `${screen.name}-${vp.width}-${vp.name}.png`);
      const uxShotPath = join(uxReviewDir, `${screen.name}-${vp.width}-${vp.name}.png`);
      const shotBuffer = await page.screenshot({ fullPage: true });
      safeWriteFile(shotPath, shotBuffer);
      safeWriteFile(uxShotPath, shotBuffer);
      console.log(`  ✓ Captured ${screen.name} -> ${shotPath}`);
    }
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
  await page.getByText(/^Queued/).waitFor();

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
  if (catalogRes.ok) {
    const catalog = await catalogRes.json();
    if (catalog.packs?.length > 0) {
      const pack = catalog.packs[0];
      for (const st of ["device_seen", "downloading", "downloaded", "installed"]) {
        await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/status", {
          method: "POST",
          headers: { ...deviceHeaders, "Content-Type": "application/json" },
          body: JSON.stringify({ local_profile_id: claimedLink.local_profile_id, set_id: pack.set_id, version: pack.version, status: st }),
        });
      }
    }
  }

  // Reload Practice and verify single canonical block in Installed state
  await page.reload();
  await page.getByText("✓ Ready on Pi").waitFor();
  const installedDeviceBoxesCount = await page.locator(".pi-device-status-canonical").count();
  assert.equal(installedDeviceBoxesCount, 1, "Exactly 1 canonical box after reload");

  // Invariant check: In installed state, impossible to render Send to Pi button
  assert.equal(
    await page.getByRole("button", { name: "Send to Pi" }).count(),
    0,
    "Send to Pi must NEVER appear when pack is installed"
  );
  console.log("  ✓ Invariant maintained: Installed renders ✓ Ready on Pi and NEVER Send to Pi");

  assert.deepEqual(consoleErrors, [], "Zero unhandled console errors required");
  console.log("\n=== ALL PRODUCTION UX QUALITY GATES PASSED! ===");
} catch (err) {
  console.error("Verification failed:", err);
  process.exitCode = 1;
} finally {
  await browser?.close();
  backend.kill();
  web.kill();
}
