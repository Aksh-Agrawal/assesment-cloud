// Optional real browser/API smoke. Requires Playwright and a production web build.
import { createRequire } from "node:module";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { spawn, spawnSync } from "node:child_process";
import assert from "node:assert/strict";
import { seedJeeMainStream } from "./browser-stream-fixture.mjs";
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const axePath = require.resolve("axe-core/axe.min.js");
const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "practice-history-"));
const webOrigin = "http://localhost:3108";
const apiOrigin = "http://127.0.0.1:8108";
const env = { ...process.env, ENVIRONMENT: "development", STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "smoke.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin, CORS_ALLOWED_ORIGINS: webOrigin,
  API_URL: apiOrigin, NEXT_PUBLIC_API_URL: apiOrigin, CONTENT_STORAGE_PATH: join(temporary, "content"),
};
const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const backend = spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8108", "--no-access-log"], { cwd: root, env, stdio: "ignore" });
const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3108"], { cwd: process.cwd(), env, stdio: "ignore" });
let browser;
async function ready(url) {
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(url)).ok) return; } catch { /* server starting */ }
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error("Server did not become ready: " + url);
}
try {
  await ready(apiOrigin + "/health"); await ready(webOrigin + "/register");
  seedJeeMainStream(root, python, env);
  browser = await chromium.launch({ headless: true, channel: process.env.BROWSER_CHANNEL || "msedge", executablePath: process.env.BROWSER_EXECUTABLE });
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const consoleErrors = [];
  const recordConsoleError = message => {
    if (message.type() === "error") consoleErrors.push({ text: message.text(), url: message.location().url });
  };
  await page.goto(webOrigin + "/register");
  await page.getByLabel("Display name").fill("Practice Student");
  await page.getByLabel("Email", { exact: true }).fill("student-a@example.test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL(webOrigin + "/home");
  await page.goto(webOrigin + "/profiles");
  await page.getByLabel("Profile name").fill("NEET");
  await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileId = page.url().split("/").at(-1);
  const publicationScript = [
    "import json, os",
    "from pathlib import Path",
    "from fastapi.testclient import TestClient",
    "from backend.app.main import create_app",
    "from backend.app.config import Settings",
    "from backend.app.db.models import AdminUser",
    "from backend.app.services.auth import password_hash",
    "app=create_app(Settings.from_environment())",
    "with TestClient(app) as c:",
    " with app.state.session_factory() as s:",
    "  s.add(AdminUser(email='browser-staff@test',role='admin',password_hash=password_hash('browser-staff-password'))); s.commit()",
    " c.headers['Origin']=os.environ['WEB_ORIGIN']",
    " assert c.post('/api/v1/admin/auth/login',json={'email':'browser-staff@test','password':'browser-staff-password'}).status_code==200",
    " pack=json.loads(Path('content/sample_biology.json').read_text())",
    " for question in pack['questions'][:4]: question['difficulty']=4",
    " row=c.post('/api/v1/admin/content/upload',content=json.dumps(pack).encode()).json()",
    " base='/api/v1/admin/content/versions/'+str(row['id'])",
    " assert c.post(base+'/validate').status_code==200",
    " assert c.post(base+'/publish').status_code==200",
    " assert c.put(base+'/student-library',json={'enabled':True}).status_code==200",
  ].join("\n");
  const publication = spawnSync(python, ["-c", publicationScript], { cwd: root, env, encoding: "utf8" });
  assert.equal(publication.status, 0, publication.stderr);
  await page.goto(webOrigin + "/library/" + profileId);
  await page.getByRole("button", { name: "Add to Practice", exact: true }).click();
  await page.getByText("Added to Practice for this study profile.", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Open Practice", exact: true }).first().click();
  page.on("console", recordConsoleError);
  await page.getByRole("link", { name: "Practice on Web", exact: true }).click();
  await page.getByRole("heading", { name: "Set up your practice", exact: true }).waitFor();
  await page.getByRole("radio", { name: "Challenge 4 questions" }).check();
  const startButton = page.getByRole("button", { name: "Start practice", exact: true });
  assert.equal(await startButton.isDisabled(), true);
  await page.getByRole("button", { name: "Use 4 questions" }).click();
  assert.equal(await page.getByRole("spinbutton", { name: "Custom question count" }).inputValue(), "4");
  await page.getByRole("spinbutton", { name: "Custom question count" }).fill("3");
  await page.getByText("More options", { exact: true }).click();
  await page.getByLabel("Question order").selectOption("shuffle");
  await page.addScriptTag({ path: axePath });
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 });
    assert.equal(await page.evaluate(() => {
      const setup = document.querySelector("section[aria-labelledby='practice-setup-heading']");
      return document.documentElement.scrollWidth <= innerWidth &&
        [...setup.querySelectorAll("button, input, select, label, summary")].every(element => {
          const { left, right } = element.getBoundingClientRect();
          return left >= 0 && right <= innerWidth;
        });
    }), true);
    const violations = await page.evaluate(async () => (await window.axe.run("section[aria-labelledby='practice-setup-heading']")).violations);
    assert.deepEqual(violations.map(({ id, nodes }) => [id, nodes.map(node => node.target)]), []);
    await page.screenshot({ path: join(temporary, "practice-setup-" + width + ".png"), fullPage: true });
  }
  assert.deepEqual(consoleErrors, []);
  page.off("console", recordConsoleError);
  await page.setViewportSize({ width: 1280, height: 900 });
  let lostStart = false;
  const startRoute = "**/api/student/profiles/" + profileId + "/practice/start";
  await context.route(startRoute, async route => {
    if (!lostStart) { lostStart = true; await route.fetch(); await route.abort("failed"); }
    else await route.continue();
  });
  await startButton.click();
  await page.getByRole("alert").getByText(/couldn’t confirm/).waitFor();
  await context.unroute(startRoute);
  await startButton.click();
  await page.waitForURL(/\/web-practice\/[a-f0-9-]+$/);
  const attemptUrl = page.url(), webAttemptId = page.url().split("/").at(-1);
  const drafts = await page.request.get(webOrigin + "/api/student/profiles/" + profileId + "/practice");
  assert.deepEqual((await drafts.json()).map(draft => draft.question_count), [3]);
  await page.locator("fieldset").first().getByRole("button").first().click();
  await page.getByRole("button", { name: "Sure", exact: true }).click();
  await page.getByRole("button", { name: "Mark for review", exact: true }).click();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await page.getByText("Question 2 of 3 / 1 answered", { exact: true }).waitFor();
  await page.reload();
  await page.getByText("Question 2 of 3 / 1 answered", { exact: true }).waitFor();
  assert.equal(page.url(), attemptUrl);
  assert.match(await page.getByRole("button", { name: "Question 1", exact: true }).innerText(), /\*/);
  let interrupted = false;
  const saveRoute = "**/api/student/practice/" + webAttemptId;
  await context.route(saveRoute, async route => {
    if (route.request().method() === "PATCH" && !interrupted) {
      interrupted = true; await route.abort("failed");
    } else await route.continue();
  });
  await page.locator("fieldset").first().getByRole("button").nth(1).click();
  await page.getByRole("alert").getByText(/Connection interrupted/).waitFor();
  await context.unroute(saveRoute);
  await page.getByRole("button", { name: "Retry save", exact: true }).click();
  await page.getByRole("button", { name: "Guessing", exact: true }).click();
  await page.getByRole("button", { name: "Review and submit", exact: true }).click();
  await page.getByRole("heading", { name: "Submit confirmation", exact: true }).waitFor();
  await page.getByText("Answered: 2", { exact: true }).waitFor();
  await page.getByText("Marked for Review: 1", { exact: true }).waitFor();
  await page.screenshot({ path: join(temporary, "submit-confirmation.png"), fullPage: true });
  let lost = false;
  const submitRoute = "**/api/student/practice/" + webAttemptId + "/submit";
  await context.route(submitRoute, async route => {
    if (!lost) { lost = true; await route.fetch(); await route.abort("failed"); }
    else await route.continue();
  });
  await page.getByRole("button", { name: "Submit Assessment", exact: true }).click();
  await page.getByRole("alert").getByText(/Connection interrupted/).waitFor();
  await context.unroute(submitRoute);
  await page.getByRole("button", { name: "Retry submission", exact: true }).click();
  await page.waitForURL("**/history/" + webAttemptId);
  await page.getByRole("heading", { name: "Attempt Result", exact: true }).waitFor();
  const webResult = await page.request.get(webOrigin + "/api/student/history/" + webAttemptId);
  assert.equal((await webResult.json()).result.maximum_score, 12);
  await page.getByRole("button", { name: "Review All", exact: true }).click();
  await page.getByRole("region", { name: "Answer review", exact: true }).waitFor();
  await page.screenshot({ path: join(temporary, "web-result.png"), fullPage: true });
  await page.getByRole("button", { name: "Review Wrong", exact: true }).click();
  await page.getByRole("link", { name: "Done / History", exact: true }).click();
  await page.getByText("Web / Completed", { exact: true }).waitFor();
  const deviceScript = [
    "import sys, os",
    "from pathlib import Path",
    "from datetime import UTC, datetime",
    "sys.path.insert(0, os.environ['DEVICE_REPO_PATH'])",
    "import httpx",
    "from app.auth.credentials import CredentialStore",
    "from app.auth.pairing import PairingClient",
    "from app.auth.profile_links import ProfileLinkClient",
    "from app.content.client import ContentApiClient",
    "from app.content.profile_library import refresh_library, download_for_profile",
    "from app.core.models import Profile",
    "from app.data.repo import Repository",
    "from app.sync.client import SyncApiClient",
    "from app.sync.payloads import build_upload_payload",
    "from backend.app.main import create_app",
    "from backend.app.config import Settings",
    "from backend.app.services.pairing import approve_pairing",
    "from backend.tests.test_end_to_end import PROFILE_ID, complete_offline_assessment",
    "app=create_app(Settings.from_environment())",
    "path=Path(os.environ['TEST_WORKSPACE'])/'pi.db'; store=CredentialStore(path.with_suffix('.credential.json'))",
    "api=os.environ['TEST_API_ORIGIN']; profile=os.environ['TEST_PROFILE_ID']",
    "with Repository(path) as repo:",
    " repo.create_profile(Profile(PROFILE_ID, 'Browser acceptance Pi')); device=repo.get_or_create_device_id()",
    "with PairingClient(api) as pairing:",
    " intent=pairing.request(device, 'Browser acceptance Pi')",
    " with app.state.session_factory() as s: approve_pairing(s,intent.code,now=datetime.now(UTC))",
    " pairing.claim(intent,store,device)",
    "with httpx.Client(base_url=api,headers={'Origin':os.environ['WEB_ORIGIN']}) as web:",
    " assert web.post('/api/v1/student/auth/login',json={'email':'student-a@example.test','password':'browser-test-password'}).status_code==200",
    " code=web.post('/api/v1/student/profiles/'+profile+'/link-sessions').json()['code']",
    " with ProfileLinkClient(api,auth_token=store.load_safe().token) as client: link=client.claim(code,PROFILE_ID)",
    " selection=web.get('/api/v1/student/profiles/'+profile+'/library').json()[0]",
    " assert web.post('/api/v1/student/profiles/'+profile+'/library/'+selection['id']+'/deliveries',json={'link_id':link['link_id']}).status_code==201",
    " with Repository(path) as repo, ContentApiClient(api,auth_token=store.load_safe().token,local_profile_id=PROFILE_ID,link_id=link['link_id']) as content:",
    "  repo.apply_profile_link(PROFILE_ID,link); packs=refresh_library(repo,content,PROFILE_ID,link['link_id'])",
    "  assert download_for_profile(repo,content,PROFILE_ID,link['link_id'],packs[0],temp_directory=path.parent,max_pack_bytes=1000000).status.value=='INSTALLED'",
    "  attempt=complete_offline_assessment(repo); payload=build_upload_payload(repo,attempt)",
    "  with SyncApiClient(api,auth_token=store.load_safe().token) as sync:",
    "   sync.upload_attempt(payload,attempt); sync.upload_attempt(payload,attempt)",
    " web.delete('/api/v1/student/profiles/'+profile+'/links/'+link['link_id'])",
    " print(attempt)",
  ].join("\n");
  const device = spawnSync(python, ["-c", deviceScript], { cwd: root, env: { ...env,
    DEVICE_REPO_PATH: resolve(root, "..", "startup"), TEST_WORKSPACE: temporary,
    TEST_API_ORIGIN: apiOrigin, TEST_PROFILE_ID: profileId }, encoding: "utf8" });
  assert.equal(device.status, 0, device.stderr);
  await page.getByRole("button", { name: "Refresh History", exact: true }).click();
  await page.getByText("Raspberry Pi / Synced", { exact: true }).waitFor();
  await page.getByText("Web / Completed", { exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "View result", exact: true }).count(), 2);
  await page.screenshot({ path: join(temporary, "unified-history.png"), fullPage: true });
  const all = await page.request.get(webOrigin + "/api/student/profiles/" + profileId + "/history");
  const history = (await all.json()).items;
  assert.equal(history.length, 2);
  assert.equal(new Set(history.map(h => h.attempt_id)).size, 2);
  assert.deepEqual(new Set(history.map(h => h.source)), new Set(["web", "device"]));
  assert.ok(history.every(h => h.device_id === undefined && h.authenticated_device_id === undefined));
  const newProfile = await page.request.post(webOrigin + "/api/student/profiles", { headers: { Origin: webOrigin },
    data: { name: "JEE", exam_context:"JEE Main" } });
  assert.equal(newProfile.status(), 201);
  const otherProfile = await newProfile.json();
  await page.goto(webOrigin + "/history/profile/" + otherProfile.id);
  await page.getByText("No completed attempts for this profile.", { exact: true }).waitFor();
  await page.getByLabel("History study profile").selectOption(profileId);
  await page.getByText("Web / Completed", { exact: true }).waitFor();
  const otherContext = await browser.newContext();
  const other = await otherContext.newPage();
  await other.goto(webOrigin + "/register");
  await other.getByLabel("Display name").fill("Other Student");
  await other.getByLabel("Email", { exact: true }).fill("student-b@example.test");
  await other.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await other.getByRole("button", { name: "Create account", exact: true }).click();
  await other.waitForURL(webOrigin + "/home");
  for (const item of history) {
    await other.goto(webOrigin + "/history/" + item.attempt_id);
    await other.getByRole("alert").getByText("Attempt not found", { exact: true }).waitFor();
  }
  assert.deepEqual(errors, []);
  console.log("PASS: browser practice/autosave/confidence/review/refresh-resume; failed-save retry; lost-submit-response retry; server result; real Pi sync; unified history/source/profile/account isolation.");
  console.log("Screenshots: " + temporary);
} finally {
  await browser?.close();
  backend.kill(); web.kill();
}
