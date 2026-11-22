import { openSaveOptions, openPiOptions } from "./library-browser-actions.mjs";
// Real Edge + Next proxy + cloud HTTP routes + device reconciliation and SQLite.
import assert from "node:assert/strict";
import { seedJeeMainStream } from "./browser-stream-fixture.mjs";
import { createRequire } from "node:module";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { spawn } from "node:child_process";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const axePath = require.resolve("axe-core/axe.min.js");
const root = resolve("..");
const deviceRoot = resolve(root, "../startup");
const temporary = mkdtempSync(join(tmpdir(), "content-readd-"));
const output = process.env.CONTENT_LIFECYCLE_OUTPUT ? resolve(process.env.CONTENT_LIFECYCLE_OUTPUT) : join(temporary, "screenshots");
mkdirSync(output, { recursive: true });
const webOrigin = "http://localhost:3113", apiOrigin = "http://127.0.0.1:8113";
const env = { ...process.env, ENVIRONMENT: "development", STORAGE_BACKEND: "local",
  DATABASE_URL: "sqlite:///" + join(temporary, "cloud.db").replaceAll("\\", "/"),
  WEB_ORIGIN: webOrigin, CORS_ALLOWED_ORIGINS: webOrigin, API_URL: apiOrigin,
  NEXT_PUBLIC_API_URL: apiOrigin, CONTENT_STORAGE_PATH: join(temporary, "content") };
const python = join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const backend = spawn(python, ["-m", "uvicorn", "backend.app.main:app", "--port", "8113", "--no-access-log"], { cwd: root, env, stdio: "ignore" });
const web = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--port", "3113"], { env, stdio: "ignore" });
let browser;
async function runPython(code) {
  await new Promise((done, reject) => {
    const child = spawn(python, ["-c", code], { cwd: root, env, stdio: ["ignore", "pipe", "pipe"] });
    let error = "";
    child.stderr.on("data", data => { error += data; });
    child.on("error", reject);
    child.on("exit", status => status === 0 ? done() : reject(new Error(error)));
  });
}
async function ready(url) {
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(url)).ok) return; } catch { /* startup */ }
    await new Promise(done => setTimeout(done, 200));
  }
  throw new Error("Server unavailable: " + url);
}
const piConfig = `
import sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(deviceRoot)})
from app.config import AppConfig
from app.sync.service import run_cycle
config=AppConfig(api_base_url=${JSON.stringify(apiOrigin)}, database_path=Path(${JSON.stringify(join(temporary, "pi.db"))}), credential_path=Path(${JSON.stringify(join(temporary, "credential.json"))}), content_download_directory=Path(${JSON.stringify(join(temporary, "downloads"))}))
`;
const syncPi = () => runPython(piConfig + "\nresult=run_cycle(config,refresh=True)\nassert not (result.stage_failures or result.authentication_failures or result.permanent_failures), result\n");
try {
  await ready(apiOrigin + "/health"); await ready(webOrigin + "/register");
  seedJeeMainStream(root, python, env);
  browser = await chromium.launch({ channel: "msedge", headless: true, executablePath: process.env.BROWSER_EXECUTABLE });
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(webOrigin + "/register");
  await page.getByLabel("Display name").fill("Collection Student");
  await page.getByLabel("Email", { exact: true }).fill("collection-browser@example.test");
  await page.getByLabel("Password", { exact: true }).fill("collection-browser-password");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.waitForURL(webOrigin + "/home");
  await page.goto(webOrigin + "/profiles");
  await page.getByLabel("Profile name").fill("NEET");
  await page.getByLabel("Study stream").selectOption("JEE Main");
  await page.getByRole("button", { name: "Create profile", exact: true }).click();
  await page.waitForURL(/\/profiles\/[a-f0-9-]+$/);
  const profileId = page.url().split("/").at(-1);
  await runPython(`
from pathlib import Path
from uuid import uuid4
from sqlalchemy import select
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.config import Settings
from backend.app.db.models import AdminUser, AccountDeviceLink, StudentAccount, Device
from backend.app.services.auth import password_hash
from backend.tests.conftest import issue_test_credential, DEVICE_UUID, TOKEN
app=create_app(Settings.from_environment())
with TestClient(app) as c:
 issue_test_credential(app)
 with app.state.session_factory() as s:
  account=s.scalar(select(StudentAccount).where(StudentAccount.email=='collection-browser@example.test'))
  device=s.scalar(select(Device).where(Device.device_id==DEVICE_UUID))
  s.add(AccountDeviceLink(id=uuid4(),account_id=account.id,device_id=device.id,status='active',created_at=app.state.clock()))
  s.add(AdminUser(email='collection-staff@test',role='admin',password_hash=password_hash('collection-staff-password')))
  s.commit()
 c.headers['Origin']=${JSON.stringify(webOrigin)}
 assert c.post('/api/v1/admin/auth/login',json={'email':'collection-staff@test','password':'collection-staff-password'}).status_code==200
 row=c.post('/api/v1/admin/content/upload',content=Path('content/sample_biology.json').read_bytes()).json()
 base='/api/v1/admin/content/versions/'+str(row['id'])
 assert c.post(base+'/validate').status_code==200
 assert c.post(base+'/publish').status_code==200
 assert c.put(base+'/student-library',json={'enabled':True}).status_code==200
${piConfig}
from app.auth.credentials import CredentialStore, DeviceCredential
from app.data.repo import Repository
CredentialStore(config.credential_path).save(DeviceCredential(str(DEVICE_UUID),TOKEN))
with Repository(config.database_path,device_id=str(DEVICE_UUID)): pass
run_cycle(config,refresh=True)
`);
  const library = webOrigin + "/library/" + profileId;
  const practice = webOrigin + "/practice/" + profileId;
  await page.goto(library);
  const main = page.getByRole("main");
  await openSaveOptions(main);
  await main.getByRole("button", { name: "Save to My Library", exact: true }).click();
  await main.getByRole("button", { name: "Unsave", exact: true }).waitFor();
  await main.getByRole("button", { name: "My Library", exact: true }).click();
  await openSaveOptions(main);
  await main.getByRole("button", { name: "Unsave", exact: true }).click();
  await main.getByRole("button", { name: "Unsave", exact: true }).waitFor({ state: "detached" });
  await main.getByRole("button", { name: "Explore", exact: true }).click();
  await openSaveOptions(main);
  await main.getByRole("button", { name: "Save to My Library", exact: true }).click();
  await main.getByRole("button", { name: "Unsave", exact: true }).waitFor();
  await main.getByRole("button", { name: "Add to Practice", exact: true }).click();
  await main.getByRole("link", { name: "Open Practice", exact: true }).first().click();
  await page.waitForURL(practice);
  await openPiOptions(main);
  await main.getByRole("button", { name: "Send to Pi", exact: true }).click();
  await syncPi();
  await main.getByText("Ready on Pi", { exact: true }).waitFor();
  for (const complete of [false, true, false]) {
    await main.getByRole("button", { name: "Remove from Practice", exact: true }).click();
    if (complete) {
      await syncPi();
      await main.getByRole("button", { name: "Add to Practice", exact: true }).waitFor({ state: "detached" });
      await page.goto(library);
      await main.getByRole("button", { name: "Add to Practice", exact: true }).click();
      await main.getByRole("link", { name: "Open Practice", exact: true }).first().click();
    } else {
      await main.getByRole("button", { name: "Add to Practice", exact: true }).click();
    }
    await syncPi();
    await openPiOptions(main);
    await main.getByText("Ready on Pi", { exact: true }).waitFor();
    assert.equal(await main.locator(".pi-device-status-canonical").count(), 1);
    assert.equal(await main.getByText(/Removing|Removed from Pi|Content will become unavailable/).count(), 0);
  }
  const audits = [];
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const [name, url] of [["practice", practice], ["library", library]]) {
      await page.goto(url);
      await main.getByRole("heading", { name: "Assessment Device", exact: true }).count();
      await page.waitForFunction(() => !document.querySelector(".loading-status"));
      if (name === "library") {
        await main.getByRole("button", { name: "My Library", exact: true }).click();
        await openSaveOptions(main);
        await main.getByRole("button", { name: "Unsave", exact: true }).waitFor();
      } else { await openPiOptions(main); await main.getByText("Ready on Pi", { exact: true }).waitFor(); }
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      await page.addScriptTag({ path: axePath });
      const violations = await page.evaluate(async () => (await window.axe.run({ runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"] } })).violations);
      audits.push({ name, width, violations });
      writeFileSync(join(output, "verification.json"), JSON.stringify({ audits, errors }, null, 2));
      assert.deepEqual(violations.map(v => ({ id: v.id, impact: v.impact })), []);
      await page.screenshot({ path: join(output, `${name}-${width}.png`), fullPage: true });
    }
  }
  assert.deepEqual(errors, []);
  writeFileSync(join(output, "verification.json"), JSON.stringify({ browser: "msedge", audits, errors, status: "PASS" }, null, 2));
  console.log("PASS: saved collection, completed/immediate/repeated re-add, live Pi HTTP reconciliation, six responsive axe audits, no page errors or overflow");
} catch (error) {
  if (browser) {
    const pages = browser.contexts().flatMap(context => context.pages());
    for (let i = 0; i < pages.length; i++) {
      writeFileSync(join(output, `failure-${i}.txt`), await pages[i].locator("body").innerText());
      await pages[i].screenshot({ path: join(output, `failure-${i}.png`), fullPage: true });
    }
  }
  throw error;
} finally {
  if (browser) await browser.close();
  web.kill(); backend.kill();
}
