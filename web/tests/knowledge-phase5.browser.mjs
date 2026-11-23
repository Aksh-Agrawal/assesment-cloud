// Local fixture UI acceptance. Requires a running local web build; no production API.
import assert from "node:assert/strict";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright";
const require = createRequire(import.meta.url);
const origin = process.env.KNOWLEDGE_TEST_URL || "http://127.0.0.1:3105";
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const output = resolve(process.env.KNOWLEDGE_TEST_OUTPUT || "../artifacts/knowledge-phase5");
mkdirSync(output, { recursive: true });
const browser = await chromium.launch({ channel: "msedge", executablePath: process.env.BROWSER_EXECUTABLE, headless: true });
const date = "2026-11-22T08:00:00Z";
const profiles = ["p1", "p2"].map(id => ({ id, name: id === "p1" ? "Pilot learner" : "Other profile", exam_context: "JEE Main", status: "active" }));
const quadrants = { confident_correct: 1, confident_wrong: 2, uncertain_correct: 1, uncertain_wrong: 1 };
const counts = { quadrants, percentages: Object.fromEntries(Object.entries(quadrants).map(([key, count]) => [key, count / 5])),
  accuracy: .4, graded: 5, rated: 5, unrated: 0, skipped: 0, ungraded: 0, missing_confidence: 0, explicit_unrated: 0, gap: "repeated" };
const concept = { ...counts, id: "canonical", namespace: "Pilot curriculum", subject: "Biology", chapter: "Cells", name: "Ribosomes",
  attempt_count: 3, last_practiced_at: date, related_topics: ["legacy"], comparison: { status: "Limited Evidence", previous_graded: 2, recent_graded: 3,
    previous_accuracy: null, recent_accuracy: null, rule: "Requires comparable samples" }, prerequisites: [{ id: "prior", name: "Cell structure" }],
  evidence: [{ attempt_id: "old", question_id: "q1", selected_key: "B", confidence: null, outcome: "wrong", source: "device", completed_at: date }] };
const recommendation = { id: "legacy", subject: "Biology", chapter: "Cells", topic: "Ribosomes", status: "ready", stage: "a".repeat(64),
  can_start: true, draft_id: null, can_send_to_pi: false, verified_attempt_id: null, mistake_attempt_id: "old", last_check_attempt_id: null, due_at: date,
  confidence_history: [], recommendation: { id: "recommendation", reason: "repeated_confident_mistakes", priority: 20, observations: 5, available_questions: 2 } };
async function audit(page) {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
  await page.addScriptTag({ content: readFileSync(require.resolve("axe-core/axe.min.js"), "utf8") });
  const violations = await page.evaluate(async () => (await window.axe.run(document.querySelector("main"), {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"] },
  })).violations.map(item => ({id: item.id, targets: item.nodes.map(node => node.target)})));
  assert.deepEqual(violations, []);
  const short = await page.locator("main button, main select, main summary").evaluateAll(elements => elements
    .filter(element => element.getClientRects().length && !element.disabled)
    .filter(element => element.getBoundingClientRect().height < 48).map(element => element.textContent));
  assert.deepEqual(short, []);
}
try {
  for (const width of [1440, 1024, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 1000 } });
    await context.tracing.start({ screenshots: true, snapshots: true, sources: true });
    const page = await context.newPage();
    const errors = [], calls = [], networkFailures = [], httpFailures = [], expectedFailures = new Set();
    try {
    let fail = true;
    page.on("pageerror", error => errors.push(error.message));
    page.on("requestfailed", request => networkFailures.push({ url: request.url(), error: request.failure()?.errorText }));
    page.on("response", response => { if (response.status() >= 400) httpFailures.push({ url: response.url(), status: response.status() }); });
    page.on("console", message => {
      if (message.type() !== "error") return;
      if (message.text().includes("503") && expectedFailures.has(message.location().url)) return;
      errors.push(message.text());
    });
    await page.route("**/api/student/**", async route => {
      const url = new URL(route.request().url()), path = url.pathname.replace("/api/student/", "");
      calls.push(path + url.search);
      const send = (json, status = 200) => route.fulfill({ status, json });
      if (path === "me") return send({ id: "account", display_name: "Learner", email: "learner@example.test" });
      if (path === "profiles") return send(profiles);
      if (/profiles\/p[12]\/history$/.test(path)) return send({ items: [], next_offset: null });
      if (/profiles\/p[12]\/analytics$/.test(path)) return send({ recovery: [recommendation], retention: [] });
      if (path.endsWith("/analytics/knowledge/trend")) return send({ points: [], unit: "day", years_per_point: 1 });
      if (path.endsWith("/analytics/knowledge")) {
        if (url.searchParams.get("view") === "concepts") {
          if (fail) {
            fail = false;
            expectedFailures.add(route.request().url());
            return send({ detail: "Unavailable" }, 503);
          }
          return send({ items: path.includes("/p2/") ? [] : [concept], mapped_responses: 5, unmapped_responses: 3,
            facets: [concept], concept_count: 1, next_offset: null });
        }
        return send({ overall: counts, topics: [], minimum_graded: 3, attempt_count: 3, topic_count: 0, subjects: [], next_offset: null });
      }
      if (path.endsWith("/analytics/exam-strategy")) return send({ available_attempts: [] });
      throw Error("Unexpected fixture request: " + path);
    });
    await page.goto(origin + "/analytics/p1");
    await page.getByRole("button", { name: "Knowledge Map", exact: true }).click();
    await page.getByLabel("Knowledge view", { exact: true }).selectOption("concepts");
    await page.getByRole("button", { name: "Retry concept results" }).click();
    await page.getByRole("heading", { name: "Ribosomes", exact: true }).waitFor();
    await page.getByLabel("Exam or curriculum").selectOption("Pilot curriculum");
    await page.getByRole("heading", { name: "Ribosomes", exact: true }).waitFor();
    await page.getByLabel("Concept subject").selectOption("Biology");
    await page.getByRole("heading", { name: "Ribosomes", exact: true }).waitFor();
    await page.getByLabel("Concept chapter").selectOption("Cells");
    await page.getByRole("heading", { name: "Ribosomes", exact: true }).waitFor();
    const evidence = page.getByText("Review concept evidence", { exact: true });
    await evidence.focus();
    await evidence.press("Enter");
    assert.ok(await page.getByText(/Confidence not recorded/).isVisible());
    assert.equal(await page.getByRole("link", { name: "Review Pi answer" }).getAttribute("href"), "/history/old/question/q1");
    assert.ok(await page.getByRole("button", { name: "Start recovery check", exact: true }).isVisible());
    await audit(page);
    await page.screenshot({ path: resolve(output, `concepts-${width}.png`), fullPage: true });
    await page.getByRole("button", { name: "Recovery", exact: true }).click();
    await page.getByRole("heading", { name: "Needs attention" }).waitFor();
    await audit(page);
    await page.screenshot({ path: resolve(output, `recovery-${width}.png`), fullPage: true });
    await page.getByRole("button", { name: "Retention", exact: true }).click();
    await page.getByLabel("Completed review history").selectOption("all");
    await audit(page);
    await page.screenshot({ path: resolve(output, `retention-${width}.png`), fullPage: true });
    await page.getByRole("button", { name: "Exam Strategy", exact: true }).click();
    await page.getByText("Complete an assessment to use its marking scheme and recorded answers.").waitFor();
    await page.getByLabel("Study Profile", { exact: true }).selectOption("p2");
    await page.getByRole("button", { name: "Knowledge Map", exact: true }).click();
    await page.getByLabel("Knowledge view", { exact: true }).selectOption("concepts");
    await page.getByRole("button", { name: "View recorded topics", exact: true }).waitFor();
    assert.ok(calls.some(path => path.includes("namespace=Pilot+curriculum")));
    assert.deepEqual(errors, []);
    assert.deepEqual(httpFailures.filter(item => !expectedFailures.has(item.url)), []);
    assert.deepEqual(networkFailures.filter(item => !/ERR_ABORTED|NS_BINDING_ABORTED/.test(item.error || "")), []);
    } catch (error) {
      await page.screenshot({ path: resolve(output, `failure-${width}.png`), fullPage: true }).catch(() => {});
      throw error;
    } finally {
      writeFileSync(resolve(output, `diagnostics-${width}.json`), JSON.stringify({ width, errors, calls, networkFailures, httpFailures }, null, 2));
      try { await context.tracing.stop({ path: resolve(output, `trace-${width}.zip`) }); }
      finally { await context.close(); }
    }
  }
  console.log("PASS: Edge responsive concepts, filters, error recovery, profile switching, Recovery/Retention, axe, touch targets, console and overflow.");
} finally { await browser.close(); }
