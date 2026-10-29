// Optional real browser/API smoke. Requires Playwright and a production web build.
import { createRequire } from "node:module";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { spawn, spawnSync } from "node:child_process";
import assert from "node:assert/strict";
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const root = resolve("..");
const temporary = mkdtempSync(join(tmpdir(), "student-identity-"));
const webOrigin = "http://localhost:3107";
const apiOrigin = "http://127.0.0.1:8107";
const env = { ...process.env, ENVIRONMENT: "development", STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "smoke.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin, CORS_ALLOWED_ORIGINS: webOrigin,
  API_URL: apiOrigin, NEXT_PUBLIC_API_URL: apiOrigin, CONTENT_STORAGE_PATH: join(temporary, "content"),
};
const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const backend = spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8107", "--no-access-log"], { cwd: root, env, stdio: "ignore" });
const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3107"], { cwd: process.cwd(), env, stdio: "ignore" });
let browser;
async function ready(url) {
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(url)).ok) return; } catch { /* server starting */ }
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error("Server did not become ready: " + url);
}
try {
  await ready(apiOrigin + "/health"); await ready(webOrigin + "/login");
  browser = await chromium.launch({ headless: true, channel: process.env.BROWSER_CHANNEL || "msedge" });
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(webOrigin + "/");
  await page.waitForURL("**/login");
  await page.getByRole("link", { name: "Create a student account", exact: true }).click();
  await page.getByLabel("Display name").fill("Smoke Student");
  await page.getByLabel("Email", { exact: true }).fill("student-a@example.test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL("**/profiles");
  await page.getByLabel("Profile name").fill("NEET");
  await page.getByLabel("Exam context").fill("NEET");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileUrl = page.url();
  const provision = spawnSync(python, ["-c",
    "from backend.app.main import create_app; from backend.app.config import Settings; from backend.tests.conftest import issue_test_credential; app=create_app(Settings.from_environment()); issue_test_credential(app)"],
    { cwd: root, env, encoding: "utf8" });
  assert.equal(provision.status, 0);
  await page.getByRole("button", { name: "Link Raspberry Pi", exact: true }).click();
  await page.locator(".link-code").waitFor();
  await page.screenshot({ path: join(temporary, "link-code.png"), fullPage: true });
  await page.getByRole("button", { name: "Cancel link code", exact: true }).click();
  await page.getByText("Link cancelled", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Link Raspberry Pi", exact: true }).click();
  await page.locator(".link-code").waitFor();
  const linkCode = (await page.locator(".link-code").innerText()).replaceAll(" ", "");
  const claim = await fetch(apiOrigin + "/api/v1/profile-links/claim", {
    method: "POST", headers: { "Content-Type": "application/json",
      Authorization: "Bearer device_testid.test-secret-never-logged" },
    body: JSON.stringify({ code: linkCode, local_profile_id: "browser-local-profile" }),
  });
  assert.equal(claim.status, 200);
  const claimedLink = await claim.json();
  await page.getByText("Linked successfully", { exact: true }).waitFor();
  await page.getByRole("heading", { name: "Test device", exact: true }).waitFor();
  await page.screenshot({ path: join(temporary, "linked-device.png"), fullPage: true });
  const publicationScript = [
    "import os",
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
    " row=c.post('/api/v1/admin/content/upload',content=Path('content/sample_biology.json').read_bytes()).json()",
    " base='/api/v1/admin/content/versions/'+str(row['id'])",
    " assert c.post(base+'/validate').status_code==200",
    " assert c.post(base+'/publish').status_code==200",
    " assert c.put(base+'/student-library',json={'enabled':True}).status_code==200",
  ].join("\n");
  const publication = spawnSync(python, ["-c", publicationScript], { cwd: root, env, encoding: "utf8" });
  assert.equal(publication.status, 0, publication.stderr);
  await page.getByRole("link", { name: "Library", exact: true }).click();
  await page.getByRole("heading", { name: "General Library", exact: true }).waitFor();
  await page.getByLabel("Search title").fill("Cell");
  await page.getByRole("button", { name: "Filter library", exact: true }).click();
  await page.getByRole("button", { name: "View details", exact: true }).click();
  await page.getByRole("region", { name: "Pack details", exact: true }).waitFor();
  await page.getByRole("button", { name: "Close details", exact: true }).click();
  await page.getByRole("button", { name: "Add to My Library", exact: true }).click();
  await page.getByText("Added to My Library.", { exact: true }).waitFor();
  await page.getByRole("link", { name: "View My Library", exact: true }).click();
  await page.getByRole("heading", { name: "My Library", exact: true }).waitFor();
  await page.getByRole("button", { name: "Send to Pi", exact: true }).click();
  await page.getByText("Queued", { exact: true }).waitFor();
  const deviceHeaders = { Authorization: "Bearer device_testid.test-secret-never-logged" };
  const catalogResponse = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/catalog?local_profile_id=browser-local-profile", { headers: deviceHeaders });
  assert.equal(catalogResponse.status, 200);
  const deliveredPack = (await catalogResponse.json()).packs[0];
  const bytes = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/packs/" + deliveredPack.set_id + "/" + deliveredPack.version + "?local_profile_id=browser-local-profile", { headers: deviceHeaders });
  assert.equal(bytes.status, 200);
  assert.equal((await bytes.arrayBuffer()).byteLength, deliveredPack.size_bytes);
  const acknowledgement = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/status", {
    method: "POST", headers: { ...deviceHeaders, "Content-Type": "application/json" },
    body: JSON.stringify({ local_profile_id: "browser-local-profile", set_id: deliveredPack.set_id, version: deliveredPack.version, status: "downloaded" }),
  });
  assert.equal(acknowledgement.status, 200);
  await page.getByRole("button", { name: "Refresh delivery status", exact: true }).click();
  await page.getByText("Downloaded", { exact: true }).waitFor();
  await page.screenshot({ path: join(temporary, "my-library.png"), fullPage: true });
  await page.getByRole("button", { name: "Remove from My Library", exact: true }).click();
  await page.getByText("No available packs in your personal library.", { exact: true }).waitFor();
  await page.goto(profileUrl);
  await page.getByRole("button", { name: "Unlink", exact: true }).waitFor();
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Unlink", exact: true }).click();
  await page.getByText(/Status: revoked/).waitFor();

  await page.getByLabel("Profile name").fill("NEET preparation");
  await page.getByRole("button", { name: "Save profile", exact: true }).click();
  await page.getByRole("heading", { name: "NEET preparation", exact: true }).waitFor();
  await page.getByRole("link", { name: "Profiles", exact: true }).click();
  await page.getByRole("heading", { name: "NEET preparation", exact: true }).waitFor();
  await page.getByRole("link", { name: "Open", exact: true }).click();
  await page.getByRole("heading", { name: "NEET preparation", exact: true }).waitFor();
  await page.getByRole("link", { name: "Analytics", exact: true }).click();
  await page.getByText("Your performance analytics will appear here.", { exact: true }).waitFor();
  await page.getByText(/Selected Study Profile: NEET preparation/).waitFor();
  const neetId=profileUrl.split("/").at(-1);
  const jeeResponse=await context.request.post(webOrigin+"/api/student/profiles",{headers:{Origin:webOrigin},data:{name:"JEE",exam_context:"JEE"}});
  assert.equal(jeeResponse.status(),201);const jee=await jeeResponse.json();
  await page.reload();await page.getByLabel(/Study Profile/).selectOption(jee.id);
  await page.getByText("Selected Study Profile: JEE / JEE",{exact:true}).waitFor();
  assert.equal(await page.getByRole("link",{name:"View History",exact:true}).getAttribute("href"),"/history/profile/"+jee.id);
  await page.getByLabel(/Study Profile/).selectOption(neetId);
  await page.getByRole("link",{name:"View History",exact:true}).click();
  await page.getByRole("heading",{name:"History",exact:true}).waitFor();
  await page.goto(webOrigin+"/analytics/"+neetId);
  await page.getByText(/Selected Study Profile: NEET preparation/).waitFor();
  await page.screenshot({ path: join(temporary, "analytics.png"), fullPage: true });
  await page.getByRole("link", { name: "Account / Devices", exact: true }).click();
  await page.getByRole("button", { name: "Log out", exact: true }).click();
  await page.waitForURL("**/login");
  await page.getByLabel("Email", { exact: true }).fill("student-a@example.test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Log in", exact: true }).click();
  await page.waitForURL("**/profiles");
  await page.goto(profileUrl);
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Archive profile", exact: true }).click();
  await page.getByText("NEET / archived", { exact: true }).waitFor();
  await page.screenshot({ path: join(temporary, "profile.png"), fullPage: true });
  const b = await browser.newContext();
  const other = await b.newPage();
  await other.goto(webOrigin + "/register");
  await other.getByLabel("Display name").fill("Other Student");
  await other.getByLabel("Email", { exact: true }).fill("student-b@example.test");
  await other.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await other.getByRole("button", { name: "Create account", exact: true }).click();
  await other.waitForURL("**/profiles");
  await other.goto(webOrigin+"/analytics/"+neetId);
  await other.getByRole("alert").getByText("Profile not found",{exact:true}).waitFor();
  assert.equal(await other.getByRole("link",{name:"View History",exact:true}).count(),0);
  await other.goto(profileUrl);
  await other.getByRole("alert").getByText("Profile not found", { exact: true }).waitFor();
  assert.equal(await other.getByRole("button", { name: "Save profile" }).count(), 0);
  await other.goto(webOrigin + "/practice/" + profileUrl.split("/").at(-1));
  await other.getByRole("alert").getByText("Profile not found", { exact: true }).waitFor();
  assert.equal(await other.getByRole("button", { name: "Send to Pi", exact: true }).count(), 0);
  await page.goto(webOrigin + "/staff/login");
  await page.getByRole("button", { name: /sign in|log in/i }).waitFor();
  assert.deepEqual(errors, []);
  console.log("PASS: real browser registration, login/logout, profile create/list/select/edit/archive, analytics, link code generation/cancel/claim/list/unlink, library browse/filter/details/select/send/remove, cross-account errors and staff login.");
  console.log("Screenshots: " + temporary);
} finally {
  await browser?.close();
  backend.kill(); web.kill();
}
