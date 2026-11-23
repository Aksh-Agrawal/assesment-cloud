// Real local Next.js -> FastAPI -> disposable SQLite journey, without API fixtures.
// PostgreSQL/RLS acceptance is a separate required backend CI job.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createWriteStream, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright";
import { BrowserEvidence } from "./browser-evidence.mjs";
const require = createRequire(import.meta.url);
const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "questraa-phase6-"));
const output = resolve("../artifacts/phase6/browser/live");
const evidence = new BrowserEvidence(output);
const origin = "http://localhost:3116", api = "http://127.0.0.1:8116";
const python = process.env.PLATFORM_TEST_PYTHON || join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith("SUPABASE_") && !key.startsWith("PG") && !["DATABASE_URL", "TEST_DATABASE_URL", "WORKFLOW_TEST_ADMIN_URL", "ADMIN_AUTH_SECRET"].includes(key)));
Object.assign(env, { ENVIRONMENT: "development", STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "live.db").replaceAll("\\", "/"),
  CONTENT_STORAGE_PATH: join(temporary, "objects"), WEB_ORIGIN: origin, CORS_ALLOWED_ORIGINS: origin,
  PUBLIC_FRONTEND_URL: origin, API_URL: api, NEXT_PUBLIC_API_URL: api });
const seed = spawnSync(python, ["-c", [
  "import json",
  "from datetime import UTC, datetime",
  "from pathlib import Path",
  "from backend.app.main import app",
  "from backend.app.db.models import Base, StudentLibraryPublication",
  "from backend.app.api.routes.uploads import save_pack",
  "from backend.app.services.library import JEE_MAIN_INDEX_KEY",
  "Base.metadata.create_all(app.state.engine)",
  "app.state.storage.put(JEE_MAIN_INDEX_KEY,b'{\"total\":1,\"chapters\":[{\"id\":\"aaaaaaaaaaaaaaaaaaaaaaaa\",\"title\":\"General Organic Chemistry\",\"subject\":\"Chemistry\",\"count\":1,\"years\":[2026]}]}')",
  "data=json.loads(Path('content/sample_biology.json').read_bytes())",
  "data['set'].update(id='jee-main-phase6-live',title='Phase 6 synthetic practice',subject='JEE Main Chemistry',chapter='General Organic Chemistry')",
  "data['questions']=[dict(data['questions'][0],question_text='Which option is labelled A?',correct_key='A',explanation='A is the labelled answer in this synthetic fixture.')]",
  "now=datetime.now(UTC)",
  "with app.state.session_factory() as session:",
  " pack=save_pack(session,app.state.storage,data,now)",
  " session.add(StudentLibraryPublication(pack_id=pack.id,enabled=True,updated_at=now)); session.commit()",
  "app.state.engine.dispose()",
].join("\n")], { cwd: root, env, encoding: "utf8", timeout: 30_000, windowsHide: true });
assert.equal(seed.status, 0, seed.stderr || seed.error?.message);
const servers = [];
function server(command, args, cwd, log) {
  const stream = createWriteStream(join(output, log));
  const child = spawn(command, args, { cwd, env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
  child.stdout.pipe(stream); child.stderr.pipe(stream);
  child.on("error", error => stream.write(error.message));
  servers.push(child);
}
async function ready(url) {
  for (let attempt = 0; attempt < 100; attempt++) {
    try { if ((await fetch(url, { signal: AbortSignal.timeout(1000) })).ok) return; } catch { /* bounded startup */ }
    if (servers.some(child => child.exitCode !== null)) throw Error("Local acceptance server exited");
    await new Promise(done => setTimeout(done, 200));
  }
  throw Error("Local acceptance server unavailable: " + url);
}
async function json(page, path) {
  const response = await page.request.get(origin + "/api/student/" + path);
  assert.equal(response.status(), 200, path);
  return response.json();
}
let browser;
try {
  server(python, ["-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8116", "--no-access-log"], root, "backend.log");
  server(process.execPath, ["node_modules/next/dist/bin/next", "start", "--hostname", "localhost", "--port", "3116"], process.cwd(), "web.log");
  await Promise.all([ready(api + "/health"), ready(origin + "/register")]);
  browser = await chromium.launch({ channel: "msedge", executablePath: process.env.BROWSER_EXECUTABLE, headless: true });
  for (const width of [1440, 1024, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 1000 } });
    await evidence.watch(page, `student-${width}`);
    // The journey intentionally visits registration and login without a session.
    evidence.expectFailure(origin + "/api/student/me");
    await page.goto(origin + "/register");
    const email = `phase6-${width}@example.test`, password = "synthetic-browser-password";
    await page.getByLabel("Display name").fill("Synthetic learner");
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Create account", exact: true }).click();
    await page.waitForURL(origin + "/home");
    await page.goto(origin + "/account");
    await page.getByRole("button", { name: "Log out", exact: true }).click();
    await page.waitForURL("**/login");
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Log in", exact: true }).click();
    await page.waitForURL(origin + "/home");
    await page.goto(origin + "/profiles");
    await page.getByLabel("Profile name").fill("Practice learner");
    await page.getByLabel("Study stream").selectOption("JEE Main");
    await page.getByRole("button", { name: "Create profile", exact: true }).click();
    await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
    const profile = page.url().split("/").at(-1);
    await page.goto(origin + "/home");
    await page.goto(origin + "/library/" + profile);
    await page.getByRole("button", { name: "Open Chemistry folder", exact: true }).click();
    await page.getByRole("button", { name: "Open General Organic Chemistry folder", exact: true }).click();
    await page.getByRole("heading", { name: "Phase 6 synthetic practice", exact: true }).waitFor();
    await page.getByText("Save options", { exact: true }).click();
    await page.getByRole("button", { name: "Save to My Library", exact: true }).click();
    await page.getByText("Saved to My Library for your account.", { exact: true }).waitFor();
    await page.getByRole("button", { name: "My Library", exact: true }).click();
    await page.getByRole("button", { name: "Open Chemistry folder", exact: true }).click();
    await page.getByRole("button", { name: "Open General Organic Chemistry folder", exact: true }).click();
    await page.getByRole("button", { name: "Add to Practice", exact: true }).click();
    await page.getByRole("link", { name: "Open Practice", exact: true }).first().click();
    await page.getByRole("button", { name: "Open Chemistry folder", exact: true }).click();
    await page.getByRole("button", { name: "Open General Organic Chemistry folder", exact: true }).click();
    await page.getByRole("link", { name: "Practice on Web", exact: true }).click();
    await page.getByRole("button", { name: "Start practice", exact: true }).click();
    await page.waitForURL(/\/web-practice\/[a-f0-9-]+$/);
    const attemptId = page.url().split("/").at(-1);
    await page.getByRole("group", { name: "Choose one answer", exact: true }).getByRole("button").first().click();
    await page.getByRole("button", { name: "Sure", exact: true }).click();
    await page.getByRole("button", { name: "Review and submit", exact: true }).click();
    await page.getByRole("button", { name: "Submit Assessment", exact: true }).click();
    await page.waitForURL("**/history/" + attemptId);
    const detail = await json(page, "history/" + attemptId);
    assert.equal(detail.result.correct, 1); assert.equal(detail.result.wrong, 0);
    assert.equal(detail.result.score, 4); assert.equal(detail.review[0].confidence, "sure");
    assert.equal((await json(page, `profiles/${profile}/history`)).items.length, 1);
    await page.goto(origin + "/analytics/" + profile);
    await page.getByRole("button", { name: "Knowledge Map", exact: true }).click();
    const knowledge = await json(page, `profiles/${profile}/analytics/knowledge?window=20`);
    assert.equal(knowledge.overall.graded, 1);
    assert.equal(knowledge.overall.quadrants.confident_correct, 1);
    await page.goto(origin + "/practice/" + profile);
    await page.getByRole("button", { name: "Open Chemistry folder", exact: true }).click();
    await page.getByRole("button", { name: "Open General Organic Chemistry folder", exact: true }).click();
    await page.getByText("Raspberry Pi and practice options", { exact: true }).click();
    await page.getByRole("button", { name: "Remove from Practice", exact: true }).click();
    await page.goto(origin + "/library/" + profile);
    await page.getByRole("button", { name: "My Library", exact: true }).click();
    await page.getByRole("button", { name: "Open Chemistry folder", exact: true }).click();
    await page.getByRole("button", { name: "Open General Organic Chemistry folder", exact: true }).click();
    await page.getByRole("heading", { name: "Phase 6 synthetic practice", exact: true }).waitFor();
    assert.equal((await json(page, `library?profile_id=${profile}&collection=true`)).items[0].saved, true);
    assert.equal((await json(page, `profiles/${profile}/history`)).items.length, 1);
    await page.addScriptTag({ content: readFileSync(require.resolve("axe-core/axe.min.js"), "utf8") });
    const violations = await page.evaluate(async () => (await window.axe.run(document.querySelector("main"), {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"] },
    })).violations.map(item => item.id));
    assert.deepEqual(violations, []);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    evidence.assertClean(page);
    await evidence.finish(page); await page.close();
  }
  console.log("PASS: real registration/login/profile/Library/save/Practice/scoring/History/Analytics at three widths");
} finally {
  try { await evidence.finishAll(); } finally {
    await browser?.close(); for (const child of servers) child.kill();
  }
}
