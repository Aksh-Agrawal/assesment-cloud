import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync, copyFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { spawn } from "node:child_process";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "chemistry-release-"));
const content = join(temporary, "content");
mkdirSync(content);
const source = join(root, "backend/runtime/content");
const original = JSON.parse(readFileSync(join(source, "jee-main-index.json")));
const excluded = new Set(Object.values(JSON.parse(readFileSync(join(root, "schemas/jee-excluded-questions.json"))).chapters).flat());
const titles = ["Laws of Motion", "General Organic Chemistry", "Thermodynamics (C)", "Coordination Compounds"];
const chapters = original.chapters.filter(ch => titles.includes(ch.title));
let firstQuestion, secondQuestion;
const tags = JSON.parse(readFileSync(join(source, "jee-main-annotations.json"))).questions;
for (const chapter of chapters) {
  let rows = JSON.parse(readFileSync(join(source, `jee-main-${chapter.id}.json`)));
  rows = rows.filter(row => !excluded.has(row.id) && row.year >= 2018 && row.kind === "choice" && !row.prompt.includes("<img") && !row.options.some(opt => opt.text.includes("<img")));
  if (chapter.title === "General Organic Chemistry") {
    firstQuestion = rows[0];
    secondQuestion = rows.find(row => row.id !== firstQuestion.id && tags[row.id]?.subtopic === tags[firstQuestion.id]?.subtopic);
    assert.ok(secondQuestion, "Need a fresh same-subtopic question for the learning flow");
    rows = [firstQuestion, secondQuestion];
  } else rows = rows.slice(0, 2);
  chapter.count = rows.length;
  chapter.years = [...new Set(rows.map(row => row.year))];
  writeFileSync(join(content, `jee-main-${chapter.id}.json`), JSON.stringify(rows));
}
writeFileSync(join(content, "jee-main-index.json"), JSON.stringify({chapters, total: chapters.reduce((sum, chapter) => sum + chapter.count, 0)}));
copyFileSync(join(source, "jee-main-annotations.json"), join(content, "jee-main-annotations.json"));
const webOrigin = "http://127.0.0.1:3138";
const apiOrigin = "http://127.0.0.1:8138";
const env = {...process.env, ENVIRONMENT: "development", STORAGE_BACKEND: "local",
  DATABASE_URL: `sqlite:///${temporary}/test.db`, CONTENT_STORAGE_PATH: content,
  WEB_ORIGIN: webOrigin, CORS_ALLOWED_ORIGINS: webOrigin, API_URL: apiOrigin,
  NEXT_PUBLIC_API_URL: apiOrigin, NEXT_TELEMETRY_DISABLED: "1"};
const servers = [
  spawn(join(root, ".venv/bin/python"), ["-m", "uvicorn", "backend.app.main:app", "--port", "8138"], {cwd: root, env, stdio: "ignore"}),
  spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3138"], {env, stdio: "ignore"}),
];
async function ready(url) {
  for (let attempt = 0; attempt < 120; attempt++) {
    try { if ((await fetch(url)).ok) return; } catch {}
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  throw new Error("Server not ready: " + url);
}
let browser;
try {
  await Promise.all([ready(apiOrigin + "/health"), ready(webOrigin + "/login")]);
  browser = await chromium.launch({channel: "msedge", executablePath: process.env.BROWSER_EXECUTABLE});
  const context = await browser.newContext();
  const result = await context.request.post(webOrigin + "/api/student/auth/register", {
    data: {email: "chemistry-scope@example.test", display_name: "Chemistry learner", password: "isolated-test-password"},
    headers: {Origin: webOrigin},
  });
  assert.equal(result.status(), 201, await result.text());
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", msg => { if (msg.type() === "error") errors.push(msg.text()); });
  for (const width of [1440, 1024, 390]) {
    const created = await context.request.post(webOrigin + "/api/student/profiles", {
      headers: {Origin: webOrigin}, data: {name: "JEE " + width, exam_context: "JEE Main"},
    });
    assert.equal(created.status(), 201, await created.text());
    const profile = await created.json();
    await page.setViewportSize({width, height: 960});
    await page.goto(webOrigin + "/jee-main");
    await page.getByRole("heading", {name: "Question 1 of 2"}).waitFor();
    assert.equal(await page.getByLabel("Subject").inputValue(), "Chemistry");
    assert.equal(await page.getByLabel("Chapter").inputValue(), chapters.find(c => c.title === "General Organic Chemistry").id);
    for (const title of ["Laws of Motion", "Thermodynamics (C)"]) {
      // Physics is disabled at the subject level; physical chemistry at chapter level.
      if (title.startsWith("Thermo")) assert.equal(await page.getByRole("option", {name: title + " · Coming later", exact: true}).evaluate(element => element.disabled), true);
    }
    assert.equal(await page.getByRole("option", {name: "Physics · Coming later", exact: true}).evaluate(element => element.disabled), true);
    await page.getByLabel("Study profile", {exact: true}).selectOption(profile.id);
    await page.getByText(/^Difficulty:/).waitFor();
    await page.getByText(/Suggested topic/).waitFor();
    await page.locator(`#jee-option-${firstQuestion.options.find(option => option.key !== firstQuestion.answer).key}`).check();
    await page.getByLabel("Answer confidence").selectOption("sure");
    await page.getByRole("button", {name: "Check answer", exact: true}).click();
    await page.getByText("Incorrect", {exact: true}).waitFor();
    await page.getByRole("link", {name: "View in History"}).waitFor();
    const state = await (await context.request.get(webOrigin + `/api/student/profiles/${profile.id}/analytics`)).json();
    assert.equal(state.recovery.length, 1);
    assert.equal(state.recovery[0].topic, tags[firstQuestion.id].subtopic);
    assert.equal(state.recovery[0].can_start, true);
    await page.getByRole("button", {name: "Next question", exact: true}).click();
    await page.getByRole("heading", {name: "Question 2 of 2"}).waitFor();
    await page.locator(`#jee-option-${secondQuestion.answer}`).check();
    await page.getByLabel("Answer confidence").selectOption("sure");
    await page.getByRole("button", {name: "Check answer", exact: true}).click();
    await page.getByText("Correct", {exact: true}).waitFor();
    const nextState = await (await context.request.get(webOrigin + `/api/student/profiles/${profile.id}/analytics`)).json();
    assert.equal(nextState.retention[0].day, 3);
    assert.equal(nextState.recovery[0].status, "recovered");
    const historyHref = await page.getByRole("link", {name: "View in History"}).getAttribute("href");
    const history = await (await context.request.get(webOrigin + "/api/student" + historyHref)).json();
    assert.equal(history.review[0].topic, tags[secondQuestion.id].subtopic);
    assert.equal(history.review[0].is_correct, true);
    assert.equal(history.rich_text, true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.waitForFunction(() => document.querySelectorAll(".toast-message").length === 0);
    await page.addScriptTag({path: require.resolve("axe-core/axe.min.js")});
    const audit = await page.evaluate(async () => window.axe.run({runOnly: {type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]}}));
    assert.deepEqual(audit.violations.map(v => ({id: v.id, targets: v.nodes.map(n => n.target)})), []);
    await page.screenshot({path: join(temporary, `jee-${width}.png`), fullPage: true});
    await page.goto(webOrigin + "/library");
    await page.getByRole("heading", {name: "JEE Main chemistry", exact: true}).waitFor();
    assert.equal(await page.getByRole("link", {name: "JEE Main question bank", exact: true}).getAttribute("href"), "/jee-main");
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.screenshot({path: join(temporary, `library-${width}.png`), fullPage: true});
  }
  // Exercise the existing recovery runner and its rich History review as well.
  const recoveryContext = await browser.newContext({viewport: {width: 390, height: 960}});
  const registered = await recoveryContext.request.post(webOrigin + "/api/student/auth/register", {
    headers: {Origin: webOrigin}, data: {email: "recovery-render@example.test", display_name: "Recovery learner", password: "isolated-test-password"},
  });
  assert.equal(registered.status(), 201, await registered.text());
  const created = await recoveryContext.request.post(webOrigin + "/api/student/profiles", {
    headers: {Origin: webOrigin}, data: {name: "JEE recovery", exam_context: "JEE Main"},
  });
  assert.equal(created.status(), 201, await created.text());
  const profile = await created.json();
  const chapter = chapters.find(item => item.title === "General Organic Chemistry");
  const saved = await recoveryContext.request.post(webOrigin + `/api/student/jee-main/chapters/${chapter.id}/check`, {
    headers: {Origin: webOrigin}, data: {profile_id: profile.id, attempt_id: crypto.randomUUID(), question_id: firstQuestion.id,
      answer: firstQuestion.options.find(option => option.key !== firstQuestion.answer).key, confidence: "sure", response_time_ms: 1000},
  });
  assert.equal(saved.status(), 200, await saved.text());
  const state = await (await recoveryContext.request.get(webOrigin + `/api/student/profiles/${profile.id}/analytics`)).json();
  const concept = state.recovery[0];
  const started = await recoveryContext.request.post(webOrigin + `/api/student/profiles/${profile.id}/analytics/recovery/${concept.id}/start`, {
    headers: {Origin: webOrigin}, data: {attempt_id: crypto.randomUUID(), stage: concept.stage},
  });
  assert.equal(started.status(), 201, await started.text());
  const recovery = await started.json();
  assert.equal(recovery.rich_text, true);
  const runner = await recoveryContext.newPage();
  runner.on("pageerror", error => errors.push(error.message));
  await runner.goto(webOrigin + "/web-practice/" + recovery.attempt_id);
  await runner.locator(".practice-runner .jee-rich-text").first().waitFor();
  await runner.getByRole("button", {name: new RegExp("^" + secondQuestion.answer + "\\.")}).click();
  await runner.getByRole("button", {name: "Sure", exact: true}).click();
  await runner.getByRole("button", {name: "Review and submit", exact: true}).click();
  await runner.getByRole("button", {name: "Submit Assessment", exact: true}).click();
  await runner.getByRole("heading", {name: "Verified recovery", exact: true}).waitFor();
  await runner.getByRole("button", {name: "Review All", exact: true}).click();
  await runner.locator(".practice-result .jee-rich-text").first().waitFor();
  assert.equal(await runner.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
  await runner.screenshot({path: join(temporary, "recovery-history-390.png"), fullPage: true});
  await runner.addScriptTag({path: require.resolve("axe-core/axe.min.js")});
  const audit = await runner.evaluate(async () => window.axe.run({runOnly: {type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]}}));
  assert.deepEqual(audit.violations.map(v => ({id: v.id, targets: v.nodes.map(n => n.target)})), []);
  await recoveryContext.close();
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({passed: true, browser: "msedge", viewports: [1440, 1024, 390], screenshots: temporary}));
} finally {
  await browser?.close();
  servers.forEach(server => server.kill());
}
