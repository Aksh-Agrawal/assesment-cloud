// Rendered UI acceptance with synthetic API fixtures. Real FastAPI/session
// acceptance lives in test_password_recovery_http.py and is independently required.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createRequire } from "node:module";
import { BrowserEvidence } from "./browser-evidence.mjs";
const require = createRequire(import.meta.url);
const origin = process.env.LEARNING_TEST_URL || "http://127.0.0.1:3105";
assert.ok(["127.0.0.1", "localhost"].includes(new URL(origin).hostname), "Disposable local server required");
const evidence = new BrowserEvidence("../artifacts/phase6/browser/password-recovery");
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  for (const width of [1440, 1024, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    let enabled = false, requests = 0, resets = 0;
    await evidence.watch(page, "recovery-" + width);
    evidence.expectFailure(origin + "/api/student/me");
    await page.route("**/api/student/**", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith("/me")) return route.fulfill({ status: 401, json: { detail: "Student login required" } });
      if (path.endsWith("/auth/recovery")) return route.fulfill({ json: { available: enabled } });
      if (path.endsWith("/forgot-password")) {
        requests++;
        assert.deepEqual(route.request().postDataJSON(), { email: "synthetic@example.test" });
        return route.fulfill({ status: 202, json: { message: "If this address can receive account recovery email, a reset link will arrive shortly." } });
      }
      if (path.endsWith("/reset-password")) {
        resets++;
        const body = route.request().postDataJSON();
        assert.deepEqual(Object.keys(body).sort(), ["confirmation", "password", "token"]);
        assert.equal(body.password, body.confirmation);
        return route.fulfill({ json: { message: "Password updated. Log in with your new password." } });
      }
      throw Error("Unexpected student endpoint: " + path);
    });
    await page.goto(origin + "/login");
    await page.getByRole("link", { name: "Forgot password?", exact: true }).click();
    await page.getByText("Email recovery is not available yet.", { exact: false }).waitFor();
    assert.equal(await page.getByRole("button", { name: "Request reset link" }).count(), 0);
    enabled = true;
    await page.reload();
    await page.getByLabel("Email", { exact: true }).fill("synthetic@example.test");
    await page.getByRole("button", { name: "Request reset link", exact: true }).click();
    await page.getByRole("status").filter({ hasText: "If this address" }).waitFor();
    assert.equal(requests, 1);
    await page.goto(origin + "/reset-password");
    await page.getByRole("alert").filter({ hasText: "invalid" }).waitFor();
    await page.goto(origin + "/reset-password#token=" + "a".repeat(43));
    await page.getByLabel("New password", { exact: true }).fill("synthetic-new-password");
    assert.equal(new URL(page.url()).hash, "");
    await page.getByLabel("Confirm new password", { exact: true }).fill("synthetic-mismatch-password");
    await page.getByRole("button", { name: "Reset password", exact: true }).click();
    await page.getByRole("alert").filter({ hasText: "do not match" }).waitFor();
    assert.equal(resets, 0);
    await page.getByLabel("Confirm new password", { exact: true }).fill("synthetic-new-password");
    await page.getByRole("button", { name: "Reset password", exact: true }).click();
    await page.getByRole("status").filter({ hasText: "Password updated" }).waitFor();
    assert.equal(resets, 1);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.addScriptTag({ path: require.resolve("axe-core/axe.min.js") });
    const violations = await page.evaluate(async () => (await window.axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag22aa"] },
    })).violations.map(item => ({ id: item.id, impact: item.impact })));
    assert.deepEqual(violations, []);
    await page.screenshot({ path: `${evidence.output}/recovery-success-${width}.png`, fullPage: true });
    await page.getByRole("link", { name: "Return to login", exact: true }).focus();
    await page.keyboard.press("Enter");
    await page.waitForURL(origin + "/login");
    evidence.assertClean(page);
    await evidence.finish(page);
    await context.close();
  }
} finally {
  await evidence.finishAll();
  await browser.close();
}
