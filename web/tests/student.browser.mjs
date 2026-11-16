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
async function assertPageUsable(page) {
  const failures = await page.evaluate(() => {
    const visible = el => !!el.getClientRects().length;
    const problems = [];
    for (const el of document.querySelectorAll('main input, main select, main textarea')) {
      if (visible(el) && el.type !== 'hidden' && !el.labels?.length && !el.getAttribute('aria-label')) problems.push('Unlabelled form control');
    }
    for (const el of document.querySelectorAll('main button')) {
      if (!visible(el)) continue;
      if (!(el.textContent.trim() || el.getAttribute('aria-label'))) problems.push('Unlabelled button');
      if (el.getBoundingClientRect().height < 48) problems.push('Button below 48px');
    }
    if (document.documentElement.scrollWidth > window.innerWidth) problems.push('Page overflows viewport');
    return problems;
  });
  assert.deepEqual(failures, [], page.url());
}
try {
  await ready(apiOrigin + "/health"); await ready(webOrigin + "/login");
  seedJeeMainStream(root, python, env);
  browser = await chromium.launch({ headless: true, channel: process.env.BROWSER_CHANNEL || "msedge", executablePath: process.env.BROWSER_EXECUTABLE });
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
  await page.waitForURL(webOrigin + "/home");
  await page.goto(webOrigin + "/profiles");
  await page.getByLabel("Profile name").fill("NEET");
  await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileUrl = page.url();
  await assertPageUsable(page);
  const intentResponse = await fetch(apiOrigin + "/api/v1/pairing/request", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({device_id:crypto.randomUUID(),device_name:"Assessment Pi"})});
  assert.equal(intentResponse.status,201);
  const intent=await intentResponse.json();
  await page.goto(webOrigin+"/account");
  await page.getByLabel("Pairing code").fill(intent.pairing_code);
  await page.getByRole("button",{name:"Connect Raspberry Pi",exact:true}).click();
  await page.getByRole("dialog",{name:"Confirm device connection"}).waitFor();
  await page.getByRole("button",{name:"Connect",exact:true}).click();
  await page.getByRole("button",{name:"Disconnect Device",exact:true}).waitFor();
  await assertPageUsable(page);
  const claim=await fetch(apiOrigin+"/api/v1/pairing/"+intent.session_id+"/claim",{method:"POST",headers:{"X-Pairing-Claim":intent.claim_secret}});
  assert.equal(claim.status,200);
  const credential=(await claim.json()).credential;
  const state=await fetch(apiOrigin+"/api/v1/device-account",{headers:{Authorization:"Bearer "+credential}});
  const claimedLink=(await state.json()).profiles[0];
  await page.goto(profileUrl);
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
    "  s.add(AdminUser(email='browser-staff@test',role='admin',password_hash=password_hash('browser-staff-password'))); s.commit()",
    " with app.state.session_factory() as s:",
    "  seed(s, app.state.storage)",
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
  await page.getByRole("heading", { name: "Library", exact: true }).waitFor();
  await assertPageUsable(page);
  await page.getByRole("button", {name: "Sample Content", exact: true}).click();
  for (let n = 1; n <= 4; n++) await page.getByRole("heading", {name: `Sample Set ${n} - Sample / Demo Content`, exact: true}).waitFor();
  await page.getByLabel("Search title").fill("Cell");
  await page.getByRole("button", { name: "Filter library", exact: true }).click();
  await page.getByRole("heading", { name: /^Cell Practice 1/ }).waitFor();
  await page.getByRole("button", { name: "View details", exact: true }).click();
  await page.getByRole("dialog", { name: "Pack details", exact: true }).waitFor();
  await page.getByRole("button", { name: "Close details", exact: true }).click();
  await page.getByRole("button", { name: "Add to Practice", exact: true }).click();
  await page.getByText("Added to Practice.", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Open Practice & Downloads", exact: true }).first().click();
  await page.getByRole("heading", { name: "Practice & Downloads", exact: true }).waitFor();
  await assertPageUsable(page);
  await page.getByRole("button", { name: "Send to Pi", exact: true }).click();
  await page.getByText(/^(Queued|Waiting for device)$/).waitFor();
  const deviceHeaders = { Authorization: "Bearer " + credential };
  const catalogResponse = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/catalog?local_profile_id=cloud-" + profileUrl.split("/").at(-1) + "", { headers: deviceHeaders });
  assert.equal(catalogResponse.status, 200);
  const deliveredPack = (await catalogResponse.json()).packs[0];
  const bytes = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/packs/" + deliveredPack.set_id + "/" + deliveredPack.version + "?local_profile_id=cloud-" + profileUrl.split("/").at(-1) + "", { headers: deviceHeaders });
  assert.equal(bytes.status, 200);
  assert.equal((await bytes.arrayBuffer()).byteLength, deliveredPack.size_bytes);
  for (const [status, label] of [["device_seen", "Device received"], ["downloading", "Downloading"], ["downloaded", "Installing"], ["installed", "Ready on Pi"]]) {
    const acknowledgement = await fetch(apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id + "/status", {
      method: "POST", headers: { ...deviceHeaders, "Content-Type": "application/json" },
      body: JSON.stringify({ local_profile_id: claimedLink.local_profile_id, set_id: deliveredPack.set_id, version: deliveredPack.version, status }),
    });
    assert.equal(acknowledgement.status, 200);
    // No manual refresh: the product must observe device progress itself.
    await page.getByText(label, { exact: true }).waitFor();
  }
  await page.screenshot({ path: join(temporary, "my-library.png"), fullPage: true });
  await page.getByRole("button", { name: "Remove from Practice", exact: true }).click();
  const removingStatus = page.locator(".pi-device-status-canonical").getByText(/^(Removing from device…|Waiting for device)$/);
  await removingStatus.waitFor();
  // Browser refresh must retain the persistent request while the device is offline.
  await page.reload();
  await removingStatus.waitFor();
  const operationBase = apiOrigin + "/api/v1/profile-content/" + claimedLink.link_id;
  const pending = await fetch(operationBase + "/operations?local_profile_id=" + claimedLink.local_profile_id,
    { headers: deviceHeaders });
  assert.equal(pending.status, 200);
  const operation = (await pending.json()).removals[0];
  for (const [status, step] of [["device_seen", 2], ["removing", 3]]) {
    const ack = await fetch(operationBase + "/operations/" + operation.id + "/status", {
      method: "POST", headers: { ...deviceHeaders, "Content-Type": "application/json" },
      body: JSON.stringify({ local_profile_id: claimedLink.local_profile_id, revision: operation.revision, status }),
    });
    assert.equal(ack.status, 200);
    await page.locator(`.pi-device-status-canonical progress[value="${step}"]`).waitFor();
  }
  const removed = await fetch(operationBase + "/operations/" + operation.id + "/status", {
    method: "POST", headers: { ...deviceHeaders, "Content-Type": "application/json" },
    body: JSON.stringify({ local_profile_id: claimedLink.local_profile_id, revision: operation.revision, status: "removed" }),
  });
  assert.equal(removed.status, 200);
  await page.locator(".pi-device-status-canonical").waitFor({ state: "detached" });
  await page.goto(webOrigin+"/library/"+profileUrl.split("/").at(-1));
  await page.getByRole("button",{name:"My Uploads",exact:true}).click();
  await page.getByRole("button",{name:"Create Question Set",exact:true}).click();
  await page.getByRole("button", {name: "Add Question", exact: true}).click();
  await page.getByRole("button", {name: "Remove Question", exact: true}).last().click();
  await page.getByLabel("title",{exact:true}).fill("My Manual Revision");
  await page.getByLabel("chapter",{exact:true}).fill("Cells");
  await page.getByLabel("Question text",{exact:true}).fill("Which option is A?");
  for(const key of ["A","B","C","D"]) await page.getByLabel(key,{exact:true}).fill("Option "+key);
  await page.getByLabel("Explanation",{exact:true}).fill("A is the first option.");
  await assertPageUsable(page);
  await page.getByRole("button",{name:"Preview",exact:true}).click();
  await page.getByRole("button",{name:"Save private question set",exact:true}).click();
  await page.getByText("Private question set saved.",{exact:true}).waitFor();
  await page.getByRole("heading",{name:"My Manual Revision",exact:true}).waitFor();
  await page.getByLabel(/Upload Question Set.*JSON/).setInputFiles(join(root,"content","sample_set_2.json"));
  await page.getByRole("button",{name:"Save private question set",exact:true}).click();
  await page.getByRole("heading",{name:"Sample Set 2 - Sample / Demo Content",exact:true}).waitFor();
  await page.screenshot({path:join(temporary,"private-uploads.png"),fullPage:true});
  await page.goto(profileUrl);
  await page.getByLabel("Profile name").fill("NEET preparation");
  await page.getByRole("button", { name: "Save profile", exact: true }).click();
  await page.getByRole("heading", { name: "NEET preparation", exact: true }).waitFor();
  await page.getByRole("link", { name: "Profiles", exact: true }).click();
  await page.getByRole("heading", { name: "NEET preparation", exact: true }).waitFor();
  await page.getByRole("link", { name: "Open", exact: true }).click();
  await page.getByRole("heading", { name: "NEET preparation", exact: true }).waitFor();
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: "Analytics", exact: true }).click();
  await page.getByText("Your performance analytics will appear here.", { exact: true }).waitFor();
  assert.match(await page.getByLabel("Study Profile", { exact: true }).locator("option:checked").innerText(), /NEET preparation/);
  const neetId=profileUrl.split("/").at(-1);
  const jeeResponse=await context.request.post(webOrigin+"/api/student/profiles",{headers:{Origin:webOrigin},data:{name:"JEE",exam_context:"JEE Main"}});
  assert.equal(jeeResponse.status(),201);const jee=await jeeResponse.json();
  const third=await context.request.post(webOrigin+"/api/student/profiles",{headers:{Origin:webOrigin},data:{name:"UPSC",exam_context:"JEE Main"}});
  assert.equal(third.status(),201);
  const fourth=await context.request.post(webOrigin+"/api/student/profiles",{headers:{Origin:webOrigin},data:{name:"Fourth",exam_context:"JEE Main"}});
  assert.equal(fourth.status(),409);
  await page.goto(webOrigin + "/");
  await page.getByRole("combobox").selectOption(jee.id);
  await page.getByRole("main").getByText("JEE · JEE Main", { exact: true }).waitFor();
  assert.equal(await page.getByRole("link", {name:"Library",exact:true}).first().getAttribute("href"), "/library/" + jee.id);
  await page.goto(webOrigin + "/analytics/" + neetId);
  await page.reload();await page.getByLabel(/Study Profile/).selectOption(jee.id);
  await page.waitForURL(webOrigin + "/analytics/" + jee.id);
  await page.getByRole("link",{name:"View History",exact:true}).waitFor();
  assert.equal(await page.getByLabel("Study Profile", { exact: true }).inputValue(), jee.id);
  assert.equal(await page.getByRole("link",{name:"View History",exact:true}).getAttribute("href"),"/history/profile/"+jee.id);
  await page.getByLabel(/Study Profile/).selectOption(neetId);
  await page.waitForURL(webOrigin + "/analytics/" + neetId);
  await page.getByRole("link",{name:"View History",exact:true}).click();
  await page.getByRole("heading",{name:"History",exact:true}).waitFor();
  await page.goto(webOrigin+"/analytics/"+neetId);
  await page.getByRole("link",{name:"View History",exact:true}).waitFor();
  assert.equal(await page.getByLabel("Study Profile", { exact: true }).inputValue(), neetId);
  await page.screenshot({ path: join(temporary, "analytics.png"), fullPage: true });
  await page.getByRole("link", { name: "Account & Devices", exact: true }).click();
  await page.getByRole("button", { name: "Log out", exact: true }).click();
  await page.waitForURL("**/login");
  await page.getByLabel("Email", { exact: true }).fill("student-a@example.test");
  await page.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await page.getByRole("button", { name: "Log in", exact: true }).click();
  await page.waitForURL(webOrigin + "/home");
  await page.goto(profileUrl);
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Archive profile", exact: true }).click();
  await page.getByText("JEE Main / archived", { exact: true }).waitFor();
  await page.getByRole("button", {name: "Restore profile", exact: true}).click();
  await page.getByRole("button", {name: "Archive profile", exact: true}).waitFor();
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", {name: "Archive profile", exact: true}).click();
  await page.getByRole("button", {name: "Restore profile", exact: true}).waitFor();
  await page.getByRole("link", {name: "Profiles", exact: true}).click();
  await page.getByLabel("Profile name").fill("Replacement");
  await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button", {name: "Create profile", exact: true}).click();
  await page.getByRole("heading", {name: "Replacement", exact: true}).waitFor();
  await page.setViewportSize({width: 390, height: 844});
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
  await assertPageUsable(page);
  await page.screenshot({ path: join(temporary, "profile-mobile.png"), fullPage: true });
  await page.setViewportSize({width: 1280, height: 800});
  const b = await browser.newContext();
  const other = await b.newPage();
  await other.goto(webOrigin + "/register");
  await other.getByLabel("Display name").fill("Other Student");
  await other.getByLabel("Email", { exact: true }).fill("student-b@example.test");
  await other.getByLabel("Password", { exact: true }).fill("browser-test-password");
  await other.getByRole("button", { name: "Create account", exact: true }).click();
  await other.waitForURL(webOrigin + "/home");
  await other.goto(webOrigin+"/analytics/"+neetId);
  await other.getByRole("alert").getByText("Profile not found",{exact:true}).waitFor();
  assert.equal(await other.getByRole("link",{name:"View History",exact:true}).count(),0);
  await other.goto(profileUrl);
  await other.getByRole("alert").getByText("Profile not found", { exact: true }).waitFor();
  assert.equal(await other.getByRole("button", { name: "Save profile" }).count(), 0);
  await other.goto(webOrigin + "/practice/" + profileUrl.split("/").at(-1));
  await other.getByText("This study profile is unavailable. Choose an active profile to continue.").waitFor();
  await other.getByRole("link", { name: "Open Profiles", exact: true }).waitFor();
  assert.equal(await other.getByRole("button", { name: "Send to Pi", exact: true }).count(), 0);
  await page.goto(webOrigin + "/staff/login");
  await page.getByRole("button", { name: /sign in|log in/i }).waitFor();
  assert.deepEqual(errors, []);
  console.log("PASS: real browser registration, login/logout, profile create/list/select/edit/archive, analytics, self-service account pairing, private JSON upload/manual builder, three-profile limit, library browse/filter/details/select/send/remove, cross-account errors and staff login.");
  console.log("Screenshots: " + temporary);
} finally {
  await browser?.close();
  backend.kill(); web.kill();
}
