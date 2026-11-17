// Browser coverage for the first study session. Run from web after npm run build.
import { mkdtempSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { spawn, spawnSync } from "node:child_process";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { seedJeeMainStream } from "./browser-stream-fixture.mjs";

const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "student-home-"));
const webOrigin = "http://localhost:3112";
const apiOrigin = "http://127.0.0.1:8112";
const env = {
  ...process.env,
  ENVIRONMENT: "development",
  STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "smoke.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin,
  CORS_ALLOWED_ORIGINS: webOrigin,
  API_URL: apiOrigin,
  NEXT_PUBLIC_API_URL: apiOrigin,
  CONTENT_STORAGE_PATH: join(temporary, "content"),
};
const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const seed = spawnSync(python, ["-c", [
  "from datetime import datetime, UTC",
  "import json",
  "from pathlib import Path",
  "from fastapi.testclient import TestClient",
  "from backend.app.api.routes.uploads import save_pack",
  "from backend.app.db.models import StudentLibraryPublication",
  "from backend.app.main import app",
  "content = json.loads(Path('content/sample_biology.json').read_bytes())",
  "content['set']['title'] = 'IAT Biology · Cell theory'",
  "now = datetime.now(UTC)",
  "with TestClient(app), app.state.session_factory() as session:",
  " pack = save_pack(session, app.state.storage, content, now)",
  " session.add(StudentLibraryPublication(pack_id=pack.id, enabled=True, updated_at=now))",
  " for subject, chapter in [('Biology', 'Genetics'), ('Biology', 'Evolution'), ('Chemistry', 'Atomic Structure'), ('Physics', 'Kinematics')]:",
  "  content['set'].update(id='iat-test-' + chapter.lower().replace(' ', '-'), title=f'IAT {subject} · {chapter}', subject=subject, chapter=chapter)",
  "  pack = save_pack(session, app.state.storage, content, now)",
  "  session.add(StudentLibraryPublication(pack_id=pack.id, enabled=True, updated_at=now))",
  " session.commit()",
].join("\n")], { cwd: root, env, encoding: "utf8" });
assert.equal(seed.status, 0, seed.stderr);
const servers = [
  spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8112", "--no-access-log"], { cwd: root, env, stdio: "ignore" }),
  spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3112"], { env, stdio: "ignore" }),
];

async function ready(url) {
  for (let i = 0; i < 80; i++) {
    try { if ((await fetch(url)).ok) return; } catch {}
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("Server unavailable at " + url);
}

let browser;
try {
  await Promise.all([ready(apiOrigin + "/health"), ready(webOrigin + "/register")]);
  browser = await chromium.launch({ channel: "msedge", executablePath: process.env.BROWSER_EXECUTABLE });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));

  async function verifyLayout(stage) {
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({ width, height: 900 });
      const problems = await page.evaluate(() => {
        const controls = Array.from(document.querySelectorAll("main input, main select, main button, main a"))
          .filter((element) => element.getClientRects().length);
        return {
          overflow: document.documentElement.scrollWidth > innerWidth,
          smallTargets: controls.filter((element) => element.getBoundingClientRect().height < 48)
            .map((element) => element.textContent || element.getAttribute("name")),
        };
      });
      assert.deepEqual(problems, { overflow: false, smallTargets: [] }, stage + " at " + width);
      if (process.env.AXE_PATH) {
        await page.addScriptTag({ path: process.env.AXE_PATH });
        const violations = await page.evaluate(async () => (await window.axe.run("main", {
          runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
        })).violations.map((item) => ({ id: item.id, targets: item.nodes.map((node) => ({ target: node.target, summary: node.failureSummary, html: node.html })) })));
        assert.deepEqual(violations, [], stage + " at " + width);
      }
      if (process.env.DASHBOARD_SCREENSHOTS) {
        mkdirSync(process.env.DASHBOARD_SCREENSHOTS, { recursive: true });
        await page.screenshot({ path: join(process.env.DASHBOARD_SCREENSHOTS, stage + "-" + width + ".png"), fullPage: true });
      }
    }
    await page.setViewportSize({ width: 1440, height: 900 });
  }

  await page.goto(webOrigin + "/login");
  await verifyLayout("login");
  await page.getByLabel("Email", { exact: true }).fill("unknown@example.test");
  const password = page.getByLabel("Password", { exact: true });
  await password.fill("test-password");
  await page.getByRole("button", { name: "Show password" }).click();
  assert.equal(await password.getAttribute("type"), "text");
  await page.getByRole("button", { name: "Hide password" }).click();
  assert.equal(await password.getAttribute("type"), "password");
  await page.getByRole("button", { name: "Log in", exact: true }).click();
  await page.getByRole("alert").getByText("Invalid email or password").waitFor();
  await page.getByRole("link", { name: "Create a student account" }).click();
  await verifyLayout("signup");
  await page.getByLabel("Display name").fill("Mira");
  await page.getByLabel("Email", { exact: true }).fill("mira@example.test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL(webOrigin + "/home");
  await page.getByRole("heading", { name: "Create your study profile" }).waitFor();
  const streams = page.getByLabel("Study stream");
  await streams.getByRole("option", { name: "IAT", exact: true }).waitFor({ state: "attached" });
  assert.equal(await streams.getByRole("option", { name: "NEET · UPCOMING" })
    .evaluate((option) => option.disabled), true);
  await verifyLayout("onboarding");
  const unavailable = await page.request.post(webOrigin + "/api/student/profiles?published_stream=false", {
    headers: { Origin: webOrigin },
    data: { name: "Unavailable stream", exam_context: "NEET" },
  });
  assert.equal(unavailable.status(), 422);

  await page.getByLabel("Profile name").fill("IISER prep");
  assert.deepEqual(await streams.locator("option:not([disabled])").allTextContents(), ["IAT"]);
  await streams.selectOption("IAT");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.getByRole("heading", { name: "Try your first practice set" }).waitFor();
  await page.getByText("IAT Biology · Cell theory", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.activeElement?.tagName), "H1");
  await verifyLayout("first-practice");
  seedJeeMainStream(root, python, env);
  const iatProfile = await page.getByLabel("Active profile selector").inputValue();
  await page.goto(webOrigin + "/library/" + iatProfile);
  const iatTab = page.getByRole("button", { name: "IAT", exact: true });
  const cellPack = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "IAT Biology · Cell theory" }) });
  const iatBank = page.getByRole("region", { name: "IAT previous-year questions" });
  const jeeBank = page.getByRole("heading", { name: "JEE Main previous-year questions" });
  const cellChapter = iatBank.getByRole("button", { name: /Cell: The Unit of Life/ });
  await cellChapter.waitFor();
  assert.equal(await iatTab.getAttribute("aria-pressed"), "true");
  assert.equal(await jeeBank.count(), 0);
  assert.deepEqual(await iatBank.getByRole("heading", { level: 3 }).allTextContents(), ["Biology", "Chemistry", "Physics"]);
  assert.equal(await iatBank.getByRole("listitem").count(), 4);
  await iatBank.getByRole("button", { name: "Show all 5 chapters" }).click();
  assert.equal(await iatBank.getByRole("listitem").count(), 5);
  await iatBank.getByRole("button", { name: "Show fewer chapters" }).click();
  await verifyLayout("iat-library");
  await cellChapter.press("Enter");
  const chapterDialog = page.getByRole("dialog", { name: "Pack details" });
  await chapterDialog.getByRole("link", { name: "Start browser practice" }).waitFor();
  await verifyLayout("iat-chapter-details");
  await page.keyboard.press("Escape");
  await chapterDialog.waitFor({ state: "hidden" });
  assert.equal(await cellChapter.evaluate((element) => element === document.activeElement), true);
  await page.getByLabel("Subject", { exact: true }).selectOption("Physics");
  await page.getByRole("button", { name: "Filter library" }).click();
  await iatBank.getByRole("button", { name: /Kinematics/ }).waitFor();
  assert.equal(await cellChapter.count(), 0);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await cellChapter.click();
  await chapterDialog.getByRole("button", { name: "Add to My Library" }).click();
  await chapterDialog.getByRole("button", { name: "Remove from My Library" }).waitFor();
  await chapterDialog.getByRole("button", { name: "Close details" }).click();
  await page.getByRole("button", { name: "My Library", exact: true }).click();
  await cellPack.waitFor();
  const neetTab = page.getByRole("button", { name: "NEET · UPCOMING", exact: true });
  await neetTab.press("Enter");
  const neetPreview = page.getByRole("region", { name: "NEET sample preview" });
  await neetPreview.getByText("Which statement is part of classical cell theory?").waitFor();
  assert.equal(await neetPreview.getByRole("listitem").count(), 5);
  assert.equal(await neetPreview.getByRole("button", { name: "Add to Practice" }).count(), 0);
  await verifyLayout("neet-preview");
  await page.getByRole("button", { name: "General", exact: true }).click();
  await jeeBank.waitFor();
  await cellChapter.waitFor();
  assert.equal(await cellPack.count(), 0);
  await verifyLayout("general-exam-banks");
  await iatBank.getByRole("button", { name: "IAT question bank", exact: true }).click();
  await cellChapter.waitFor();
  assert.equal(await jeeBank.count(), 0);
  await page.goto(webOrigin + "/");
  await page.getByRole("button", { name: "Start practice", exact: true }).click();
  await page.waitForURL(/\/web-practice\/setup\//);
  await page.getByRole("button", { name: "Start practice", exact: true }).waitFor();
  await verifyLayout("practice-setup");
  await page.getByRole("button", { name: "Start practice", exact: true }).click();
  await page.getByRole("group", { name: "Choose one answer" }).waitFor();
  await verifyLayout("practice-runner");
  const practiceControls = page.getByRole("group", { name: "Practice controls" });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    const controls = await practiceControls.getByRole("button").evaluateAll(buttons =>
      buttons.map(button => ({
        top: Math.round(button.getBoundingClientRect().top),
        labelVisible: getComputedStyle(button.querySelector(".paging-label")).display !== "none",
        hasIcon: getComputedStyle(button, "::before").maskImage !== "none",
      })),
    );
    assert.equal(controls.length, 3);
    assert.equal(new Set(controls.map(control => control.top)).size, 1);
    assert.ok(controls.every(control => control.labelVisible === (width > 560) && control.hasIcon === (width <= 560)));
  }
  await practiceControls.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByText(/^Question 2 of /).waitFor();
  await practiceControls.getByRole("button", { name: "Previous", exact: true }).click();
  await page.getByText(/^Question 1 of /).waitFor();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("group", { name: "Choose one answer" }).getByRole("button", { name: /Every cell contains a cell wall/ }).click();
  const rated = page.waitForResponse((response) =>
    response.request().method() === "PATCH" && response.url().includes("/api/student/practice/") && response.ok());
  await page.getByRole("button", { name: "Sure", exact: true }).click();
  await rated;

  await page.getByRole("link", { name: "Home", exact: true }).click();
  await page.getByRole("link", { name: "Resume practice", exact: true }).click();
  await page.getByRole("button", { name: "Review and submit", exact: true }).click();
  await page.getByRole("button", { name: "Submit Assessment", exact: true }).click();
  await page.getByRole("heading", { name: "Attempt Result" }).waitFor();
  await page.getByText("Confidence breakdown", { exact: true }).waitFor();
  await verifyLayout("attempt-result");
  await page.getByRole("link", { name: "See what to practise next" }).click();
  await page.getByRole("heading", { name: "Review your Cell Theory mistake" }).waitFor();
  await page.getByRole("heading", { name: "Answer breakdown" }).waitFor();
  await page.getByRole("link", { name: "Review IAT Biology · Cell theory" }).waitFor();
  await verifyLayout("returning");
  const currentProfile = await page.getByLabel("Active profile selector").inputValue();
  const historyUrl = webOrigin + "/api/student/profiles/" + currentProfile + "/history";
  const firstAttempt = (await (await page.request.get(historyUrl)).json()).items[0];
  const mutationHeaders = { Origin: webOrigin };
  const second = await page.request.post(webOrigin + "/api/student/profiles/" + currentProfile + "/practice/start", {
    headers: mutationHeaders,
    data: { attempt_id: crypto.randomUUID(), set_id: firstAttempt.set_id },
  });
  assert.equal(second.status(), 201);
  const draft = await second.json();
  draft.progress.phase = "submit_confirm";
  const draftUrl = webOrigin + "/api/student/practice/" + draft.attempt_id;
  const saved = await page.request.patch(draftUrl, {
    headers: mutationHeaders,
    data: { revision: draft.revision, mutation_id: crypto.randomUUID(), progress: draft.progress },
  });
  assert.equal(saved.status(), 200);
  const submitted = await page.request.post(draftUrl + "/submit", {
    headers: mutationHeaders, data: { revision: (await saved.json()).revision },
  });
  assert.equal(submitted.status(), 200);

  await page.goto(webOrigin + "/home");
  const breakdown = page.getByRole("region", { name: "Answer breakdown" });
  const recentRange = breakdown.getByRole("button", { name: "Last 2 attempts" });
  await recentRange.press("Space");
  assert.equal(await recentRange.getAttribute("aria-pressed"), "true");
  const savedAttempts = (await (await page.request.get(historyUrl)).json()).items;
  const expectedCorrect = savedAttempts.reduce((total, attempt) => total + attempt.result.correct, 0);
  assert.equal(await breakdown.locator('[data-outcome="correct"] dd').textContent(), String(expectedCorrect));

  const recentPractice = page.getByRole("region", { name: "Recent practice" });
  await recentPractice.getByRole("button", { name: "Personal bests" }).click();
  const best = [...savedAttempts].sort((a, b) => b.result.accuracy - a.result.accuracy)[0];
  assert.equal(await recentPractice.getByRole("link", { name: /^Review / }).first().getAttribute("href"),
    "/history/" + best.attempt_id);
  const latestRange = breakdown.getByRole("button", { name: "Latest attempt" });
  assert.notEqual(await recentRange.evaluate(button => getComputedStyle(button).backgroundColor),
    await latestRange.evaluate(button => getComputedStyle(button).backgroundColor));
  await verifyLayout("home-personal-bests");
  await latestRange.click();
  assert.equal(await breakdown.locator('[data-outcome="correct"] dd').textContent(), String(savedAttempts[0].result.correct));
  await recentPractice.getByRole("button", { name: "Latest", exact: true }).click();
  assert.equal(await recentPractice.getByRole("link", { name: /^Review / }).first().getAttribute("href"),
    "/history/" + draft.attempt_id);

  const analyticsErrors = [];
  const captureAnalyticsErrors = message => { if (message.type() === "error") analyticsErrors.push(message.text()); };
  page.on("console", captureAnalyticsErrors);
  await page.goto(webOrigin + "/analytics/" + currentProfile);
  await page.getByRole("heading", { name: "Accuracy trend" }).waitFor();
  await page.getByRole("heading", { name: "Confidence vs. results" }).waitFor();
  await page.getByRole("heading", { name: "Average answer time" }).waitFor();
  const dashboardNav = page.getByRole("navigation", { name: "Study workspace" });
  assert.equal(await dashboardNav.getByRole("link", { name: "Analytics" }).getAttribute("aria-current"), "page");
  const search = page.getByRole("searchbox", { name: "Search attempts" });
  const attempts = page.getByRole("region", { name: "Recent attempts" });
  await search.fill("no matching practice set");
  await attempts.getByText("No recent attempts match your search.").waitFor();
  await search.fill(firstAttempt.title);
  await attempts.getByRole("link", { name: "Review " + firstAttempt.title }).first().waitFor();
  await search.clear();
  await search.blur();
  await page.getByLabel("Attempt range").selectOption("5");
  const inspect = page.getByText("Inspect an attempt", { exact: true });
  await inspect.click();
  const inspector = page.getByLabel("Attempt", { exact: true });
  assert.equal(await inspector.inputValue(), draft.attempt_id);
  await inspector.selectOption(firstAttempt.attempt_id);
  assert.equal(await page.getByRole("link", { name: "View result", exact: true }).getAttribute("href"), "/history/" + firstAttempt.attempt_id);
  await inspect.click();
  await verifyLayout("analytics");
  page.off("console", captureAnalyticsErrors);
  assert.deepEqual(analyticsErrors, []);

  const another = await page.request.post(webOrigin + "/api/student/profiles", {
    headers: { Origin: webOrigin },
    data: { name: "Second goal", exam_context: "IAT" },
  });
  assert.equal(another.status(), 201);
  const otherProfile = (await another.json()).id;
  await page.reload();
  await page.getByLabel("Study Profile", { exact: true }).selectOption(otherProfile);
  await page.getByText("Your performance analytics will appear here.", { exact: true }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Accuracy trend" }).count(), 0);
  await page.goto(webOrigin + "/");
  await page.getByLabel("Active profile selector").selectOption(otherProfile);
  await page.getByRole("heading", { name: "Try your first practice set" }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Answer breakdown" }).count(), 0);
  await page.getByLabel("Active profile selector").selectOption(currentProfile);
  await page.getByRole("heading", { name: "Answer breakdown" }).waitFor();

  const sidebar = page.getByRole("navigation", { name: "Study workspace" }).locator("..");
  assert.equal((await sidebar.boundingBox()).x, 0);
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  assert.equal(await sidebar.evaluate(element =>
    Math.abs(element.getBoundingClientRect().top - document.querySelector(".student-header").getBoundingClientRect().bottom) < 1
  ), true);

  await page.locator(".student-more summary").press("Enter");
  await page.getByRole("link", { name: "Teaching", exact: true }).waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("link", { name: "Teaching", exact: true }).count(), 0);
  await page.setViewportSize({ width: 390, height: 900 });
  assert.equal(await sidebar.isVisible(), false);
  const toggle = page.getByRole("button", { name: "Toggle navigation menu" });
  await toggle.click();
  assert.equal(await toggle.getAttribute("aria-expanded"), "true");
  const drawer = page.getByRole("dialog", { name: "Study navigation" });
  const closeDrawer = drawer.getByRole("button", { name: "Close navigation menu" });
  assert.equal(await closeDrawer.evaluate(button => button === document.activeElement), true);
  await drawer.getByRole("link", { name: "Home", exact: true }).press("Escape");
  await drawer.waitFor({ state: "hidden" });
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  assert.equal(await toggle.evaluate(button => button === document.activeElement), true);
  await toggle.click();
  await page.mouse.click(370, 100);
  await drawer.waitFor({ state: "hidden" });
  await toggle.click();
  await page.setViewportSize({ width: 1024, height: 768 });
  await drawer.waitFor({ state: "hidden" });
  await page.setViewportSize({ width: 390, height: 900 });
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  const cookie = (await page.context().cookies(webOrigin)).map((item) => item.name + "=" + item.value).join("; ");
  const legacy = await page.request.post(apiOrigin + "/api/v1/student/profiles", {
    headers: { Cookie: cookie, Origin: webOrigin },
    data: { name: "Earlier profile", exam_context: "NEET" },
  });
  assert.equal(legacy.status(), 201);
  const legacyId = (await legacy.json()).id;
  await page.goto(webOrigin + "/profiles/" + legacyId);
  const legacyStreams = page.getByLabel("Study stream");
  await legacyStreams.locator('option[value="IAT"]').waitFor({ state: "attached" });
  assert.deepEqual(await legacyStreams.locator("option:not([disabled])").allTextContents(), ["IAT", "JEE Main"]);
  assert.equal(await legacyStreams.inputValue(), "NEET");
  await page.getByLabel("Profile name").fill("Renamed earlier profile");
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.getByRole("heading", { name: "Renamed earlier profile" }).waitFor();
  assert.equal(await legacyStreams.inputValue(), "NEET");
  await page.goto(webOrigin + "/practice/" + currentProfile);
  await page.getByRole("link", { name: "Practice on Web", exact: true }).waitFor();
  await verifyLayout("practice-downloads");
  await page.goto(webOrigin + "/history/profile/" + currentProfile);
  await page.getByRole("link", { name: "View result" }).first().waitFor();
  await verifyLayout("history");
  await page.goto(webOrigin + "/institute/" + currentProfile);
  await page.getByRole("heading", { name: "Institute Work" }).waitFor();
  await verifyLayout("institute");
  await page.goto(webOrigin + "/profiles");
  await page.getByRole("heading", { name: "Your Study Profiles" }).waitFor();
  await verifyLayout("profiles");
  await page.goto(webOrigin + "/account");
  await page.getByRole("button", { name: "Log out", exact: true }).waitFor();
  await verifyLayout("account");
  await page.getByRole("button", { name: "Log out", exact: true }).click();
  await page.waitForURL(webOrigin + "/login");
  await page.getByLabel("Email", { exact: true }).fill("mira@example.test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Log in", exact: true }).click();
  await page.waitForURL(webOrigin + "/home");
  await page.getByRole("heading", { name: "Welcome, Mira." }).waitFor();

  const fresh = spawnSync(python, ["-c", [
    "from datetime import datetime, UTC",
    "import json",
    "from pathlib import Path",
    "from fastapi.testclient import TestClient",
    "from backend.app.api.routes.uploads import save_pack",
    "from backend.app.db.models import StudentLibraryPublication",
    "from backend.app.main import app",
    "content = json.loads(Path('content/sample_biology.json').read_bytes())",
    "content['set'].update(id='iat-fresh-cell-theory', title='IAT Cell Theory follow-up')",
    "content['questions'] = [dict(content['questions'][0], id='iat-fresh-question', question_text='Which cell theory principle applies to all living organisms?')]",
    "now = datetime.now(UTC)",
    "with TestClient(app), app.state.session_factory() as session:",
    " pack = save_pack(session, app.state.storage, content, now)",
    " session.add(StudentLibraryPublication(pack_id=pack.id, enabled=True, updated_at=now))",
    " session.commit()",
  ].join("\n")], { cwd: root, env, encoding: "utf8" });
  assert.equal(fresh.status, 0, fresh.stderr);
  await page.goto(webOrigin + "/home/" + currentProfile);
  const nextAction = page.getByRole("region", { name: "Revisit Cell Theory" });
  await nextAction.getByText(/You marked 1 answer Sure/).waitFor();
  await verifyLayout("home-follow-up");
  await nextAction.getByRole("button", { name: "Start recovery check" }).click();
  await page.getByText("Which cell theory principle applies to all living organisms?").waitFor();
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await nextAction.getByRole("link", { name: "Resume check" }).click();
  await page.getByRole("group", { name: "Choose one answer" }).getByRole("button").first().click();
  await page.getByRole("button", { name: "Sure", exact: true }).click();
  await page.getByRole("button", { name: "Review and submit", exact: true }).click();
  await page.getByRole("button", { name: "Submit Assessment", exact: true }).click();
  await page.getByRole("heading", { name: "Verified recovery" }).waitFor();
  assert.deepEqual(errors, []);
  console.log("PASS: student onboarding, profile editing, practice, Home recovery checks, and responsive browser checks.");
} finally {
  await browser?.close();
  for (const server of servers) server.kill();
}
