import { createRequire } from "node:module";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { spawn } from "node:child_process";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "qa-verify-"));
const screenshotsDir = resolve(root, "output", "audit-screenshots");
mkdirSync(screenshotsDir, { recursive: true });

const webOrigin = "http://localhost:3112";
const apiOrigin = "http://127.0.0.1:8112";

const env = {
  ...process.env,
  ENVIRONMENT: "development",
  STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "verify_qa.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin,
  CORS_ALLOWED_ORIGINS: webOrigin,
  API_URL: apiOrigin,
  NEXT_PUBLIC_API_URL: apiOrigin,
  CONTENT_STORAGE_PATH: join(temporary, "content"),
};

const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const backend = spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8112", "--no-access-log"], {
  cwd: root,
  env,
  stdio: "ignore",
});

const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3112"], {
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

try {
  console.log("Waiting for backend & frontend servers...");
  await ready(apiOrigin + "/health");
  await ready(webOrigin + "/login");
  console.log("Servers ready!");

  browser = await chromium.launch({
    headless: true,
    channel: process.env.BROWSER_CHANNEL || "msedge",
  });

  const mobileContext = await browser.newContext({
    viewport: { width: 390, height: 844 }, // iPhone 14
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });

  const page = await mobileContext.newPage();
  const consoleErrors = [];
  page.on("pageerror", (err) => consoleErrors.push(err.message));
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  // 1. Verify Fallback Short-code Page: /quick-add
  console.log("Testing /quick-add fallback page...");
  await page.goto(webOrigin + "/quick-add", { waitUntil: "networkidle" });

  const titleText = await page.locator("h1").textContent();
  assert.ok(titleText.includes("Quick Add Questions"), "Heading should match");

  const codeInput = page.locator("#device-code");
  await assert.doesNotReject(codeInput.waitFor({ state: "visible" }));

  // Check no horizontal overflow on mobile
  const hasOverflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth > window.innerWidth;
  });
  assert.equal(hasOverflow, false, "Mobile viewport must not have horizontal scroll");

  await page.screenshot({ path: join(screenshotsDir, "quick-add-code-entry.png") });
  console.log("Code entry page verified without errors.");

  // 2. Verify Session Page: /quick-add/[token]
  console.log("Testing /quick-add/[token] active mobile session...");
  await page.route("**/api/mobile-upload/demo-mobile-token", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "PHONE_CONNECTED",
        student_name: "Aksh",
        profile_name: "Aksh · NEET",
        exam_context: "NEET 2026",
        expires_at: new Date(Date.now() + 600000).toISOString(),
        candidate_questions: [],
        metadata_suggestion: {
          title: "NEET Practice Biology",
          subject: "Biology",
          chapter: "Cell Physiology",
        },
      }),
    });
  });

  await page.goto(webOrigin + "/quick-add/demo-mobile-token", { waitUntil: "networkidle" });

  // Verify header context
  const sessionHeading = await page.locator("h1").textContent();
  assert.ok(sessionHeading.includes("Add questions from your phone"), "Heading should indicate Add questions");

  const studentBadge = await page.locator("text=Aksh").first();
  await assert.doesNotReject(studentBadge.waitFor({ state: "visible" }));

  // Switch to Manual Question Input
  const typeBtn = page.locator('button:has-text("Type Questions Manually")');
  await typeBtn.click();

  // Fill question form
  await page.fill('textarea[id="q-text-0"]', "Which cellular organelle synthesizes ATP?");
  await page.fill('input[placeholder="Option A text"]', "Ribosome");
  await page.fill('input[placeholder="Option B text"]', "Mitochondria");
  await page.fill('input[placeholder="Option C text"]', "Endoplasmic Reticulum");
  await page.fill('input[placeholder="Option D text"]', "Peroxisome");

  // Select Option B as correct answer
  const optRadios = page.locator('input[name="correct-key-0"]');
  await optRadios.nth(1).check();

  // Verify question card exists
  await page.locator("#question-card-0").waitFor({ state: "visible" });

  // Check horizontal overflow
  const sessionOverflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth > window.innerWidth;
  });
  assert.equal(sessionOverflow, false, "Mobile session must not horizontally overflow");

  // Take screenshot
  await page.screenshot({ path: join(screenshotsDir, "quick-add-mobile-active.png") });
  console.log("Mobile Quick Add session screen verified with zero overflow.");

  // Check console errors
  const criticalErrors = consoleErrors.filter(
    (e) => !e.includes("Failed to load resource") && !e.includes("404")
  );
  assert.equal(criticalErrors.length, 0, "Zero unhandled client console errors: " + criticalErrors.join(", "));

  console.log("ALL BROWSER VERIFICATION CHECKS PASSED!");
} finally {
  if (browser) await browser.close();
  backend.kill();
  web.kill();
}
