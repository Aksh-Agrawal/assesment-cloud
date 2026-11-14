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
const temporary = mkdtempSync(join(tmpdir(), "institute-work-"));
const webOrigin = "http://localhost:3109";
const apiOrigin = "http://127.0.0.1:8109";
const env = { ...process.env, ENVIRONMENT: "development", STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "smoke.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin, CORS_ALLOWED_ORIGINS: webOrigin,
  API_URL: apiOrigin, NEXT_PUBLIC_API_URL: apiOrigin, CONTENT_STORAGE_PATH: join(temporary, "content"),
};
const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const backend = spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8109", "--no-access-log"], { cwd: root, env, stdio: "ignore" });
const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3109"], { cwd: process.cwd(), env, stdio: "ignore" });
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
  const context = await browser.newContext(); const page = await context.newPage();
  const errors=[],consoleErrors=[];page.on("pageerror",e=>errors.push(e.message));
  const watchConsole=message=>{
    if(message.type()==="error"&&!/^Failed to load resource:.*401/.test(message.text()))consoleErrors.push(message.text());
  };
  page.on("console",watchConsole);
  await page.goto(webOrigin+"/register");
  await page.getByLabel("Display name").fill("Institute Student");
  await page.getByLabel("Email",{exact:true}).fill("student-a@example.test");
  await page.getByLabel("Password",{exact:true}).fill("browser-test-password");
  await page.getByRole("button",{name:"Create account",exact:true}).click();await page.waitForURL(webOrigin + "/home");
  await page.goto(webOrigin + "/profiles");
  await page.getByLabel("Profile name").fill("NEET");await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button",{name:"Create profile",exact:true}).click();await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileId=page.url().split("/").at(-1);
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
    "  s.add(AdminUser(email='teacher@test',role='teacher',password_hash=password_hash('teacher-password'))); s.commit()",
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

  const staffContext=await browser.newContext();const teacher=await staffContext.newPage();
  const teacherErrors=[];teacher.on("pageerror",e=>teacherErrors.push(e.message));
  teacher.on("console",watchConsole);
  async function staffLogin(email,password) {
    await teacher.goto(webOrigin+"/teaching");
    await teacher.getByLabel("Staff email",{exact:true}).fill(email);
    await teacher.getByLabel("Staff password",{exact:true}).fill(password);
    await teacher.getByRole("button",{name:"Staff sign in",exact:true}).click();
    await teacher.getByRole("button",{name:"Settings",exact:true}).waitFor();
  }
  await staffLogin("browser-staff@test","browser-staff-password");
  await teacher.getByRole("button",{name:"Settings",exact:true}).click();
  await teacher.getByLabel("New institute name").fill("ABC Academy");
  await teacher.getByRole("button",{name:"Create institute",exact:true}).click();
  await teacher.getByLabel("Staff account email").fill("teacher@test");
  await teacher.getByRole("button",{name:"Add staff membership",exact:true}).click();
  await teacher.getByText("Staff membership saved.",{exact:true}).waitFor();
  await teacher.getByRole("button",{name:"Sign out",exact:true}).click();
  await teacher.getByLabel("Staff email",{exact:true}).waitFor();
  await staffLogin("teacher@test","teacher-password");
  await teacher.getByRole("button",{name:"Analytics",exact:true}).click();
  await teacher.getByRole("heading",{name:"Institute Analytics",exact:true}).waitFor();
  await teacher.getByText("No active assignments to summarize yet.",{exact:true}).waitFor();
  await teacher.screenshot({path:join(temporary,"institute-analytics.png"),fullPage:true});
  const deniedAnalytics=await staffContext.request.get(webOrigin+"/api/admin/institutes/11111111-1111-4111-8111-111111111111/analytics");
  assert.equal(deniedAnalytics.status(),404);
  await teacher.getByRole("button",{name:"Results",exact:true}).click();
  await teacher.getByRole("heading",{name:"Assignment Results",exact:true}).waitFor();

  await teacher.getByRole("button",{name:"Students",exact:true}).click();
  await teacher.getByLabel("Student email").fill("student-a@example.test");
  await teacher.getByLabel("Target profile name").fill("NEET");
  await teacher.getByRole("button",{name:"Create invitation",exact:true}).click();
  const code=await teacher.locator('[role="status"] strong').innerText();
  assert.match(code,/^ENR-/);
  await page.goto(webOrigin+"/institute");
  await page.getByLabel("Enrollment code").fill(code);
  await page.getByRole("button",{name:"Review invitation",exact:true}).click();
  await page.getByText("Profile: NEET",{exact:true}).waitFor();
  await page.getByRole("button",{name:"Cancel",exact:true}).click();
  assert.equal(await page.getByRole("button",{name:"Accept membership",exact:true}).count(),0);
  await page.getByLabel("Enrollment code").fill(code);
  await page.getByRole("button",{name:"Review invitation",exact:true}).click();
  await page.getByRole("button",{name:"Accept membership",exact:true}).click();
  await page.getByRole("button",{name:"Leave institute",exact:true}).waitFor();
  await teacher.reload();await teacher.getByRole("button",{name:"Groups",exact:true}).click();
  await teacher.getByLabel("Group name",{exact:true}).fill("NEET Batch A");
  await teacher.getByRole("button",{name:"Create group",exact:true}).click();
  await teacher.getByLabel("Group",{exact:true}).selectOption({label:"NEET Batch A"});
  await teacher.locator('select[name="member"]').selectOption({label:"NEET"});
  await teacher.getByRole("button",{name:"Add to group",exact:true}).click();
  await teacher.getByText("NEET Batch A / 1 members",{exact:true}).waitFor();
  await teacher.getByRole("button",{name:"Assignments",exact:true}).click();
  await teacher.getByLabel("Assignment title").fill("Biology Mock Test 03");
  await teacher.getByLabel("Instructions",{exact:true}).fill("Complete the assigned assessment.");
  await teacher.getByLabel("NEET Batch A",{exact:true}).check();
  await teacher.getByRole("button",{name:"Create assignment",exact:true}).click();
  await teacher.getByText("Biology Mock Test 03 / active",{exact:true}).waitFor();
  await page.reload();await page.getByRole("heading",{name:"Biology Mock Test 03",exact:true}).waitFor();
  await page.screenshot({path:join(temporary,"student-institute-work.png"),fullPage:true});
  await page.getByRole("link",{name:"Start assignment",exact:true}).click();
  await page.getByRole("button",{name:"Start assignment",exact:true}).click();
  await page.waitForURL(/\/web-practice\/[a-f0-9-]+$/);
  const attemptId=page.url().split("/").at(-1);
  await page.locator("fieldset").first().getByRole("button").first().click();
  await page.getByRole("button",{name:"Sure",exact:true}).click();
  await page.getByRole("button",{name:"Review and submit",exact:true}).click();
  await page.getByRole("button",{name:"Submit Assessment",exact:true}).click();
  await page.waitForURL("**/history/"+attemptId);
  await page.getByText(/Institute Assignment \/ ABC Academy \/ Biology Mock Test 03/).waitFor();
  await teacher.getByRole("button",{name:"Results",exact:true}).click();
  await teacher.getByLabel("Assignment",{exact:true}).selectOption({label:"Biology Mock Test 03"});
  await teacher.getByRole("button",{name:"Load assignment results",exact:true}).click();
  await teacher.getByText("completed",{exact:true}).waitFor();
  await teacher.getByRole("button",{name:"View assigned result",exact:true}).click();
  await teacher.getByRole("article",{name:"Assigned result"}).waitFor();
  await teacher.screenshot({path:join(temporary,"teacher-assignment-results.png"),fullPage:true});
  await teacher.getByRole("button",{name:"Analytics",exact:true}).click();
  await teacher.getByRole("heading",{name:"Institute Analytics",exact:true}).waitFor();
  await teacher.getByText("Overall accuracy",{exact:true}).waitFor();
  await teacher.getByText("Assignment progress",{exact:true}).waitFor();
  await teacher.getByText("Raspberry Pi 0",{exact:false}).waitFor();
  await teacher.screenshot({path:join(temporary,"teacher-institute-analytics.png"),fullPage:true});
  for(const viewport of [{width:1440,height:900},{width:1024,height:768},{width:390,height:844}]) {
    await teacher.setViewportSize(viewport);
    assert.equal(await teacher.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),true,
      `Institute Analytics overflows at ${viewport.width}px`);
  }
  await teacher.getByRole("button",{name:"View assignment results",exact:true}).click();
  await teacher.getByRole("heading",{name:"Assignment Results",exact:true}).waitFor();
  assert.notEqual(await teacher.getByLabel("Assignment",{exact:true}).inputValue(),"");
  const denial=await staffContext.request.get(webOrigin+"/api/admin/results");assert.equal(denial.status(),403);
  await page.goto(webOrigin+"/institute");
  page.once("dialog",dialog=>dialog.accept());
  await page.getByRole("button",{name:"Leave institute",exact:true}).click();
  await page.getByText("No available institute assignments for this profile.",{exact:true}).waitFor();
  await page.goto(webOrigin+"/history/profile/"+profileId);
  await page.getByText("Web / Completed",{exact:true}).waitFor();
  await teacher.getByRole("button",{name:"Load assignment results",exact:true}).click();
  await teacher.getByRole("button",{name:"View assigned result",exact:true}).waitFor({state:"detached"});
  assert.deepEqual(errors,[]);assert.deepEqual(teacherErrors,[]);assert.deepEqual(consoleErrors,[]);
  console.log("PASS: institute teacher login/scope, Analytics at desktop/tablet/mobile widths, invitation, student preview/cancel/consent, group assignment, shared web runner, result/history, leave and teacher-access removal.");
  console.log("Screenshots: "+temporary);
} catch(error) {
  console.log("Screenshots: "+temporary);
  for(const c of browser?.contexts() || []) for(const p of c.pages()) { console.log(p.url(),await p.locator("body").innerText()); }
  throw error;
} finally {
  if(browser) await browser.close();backend.kill();web.kill();
}
