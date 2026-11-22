// Evidence is emitted only by a rendered run. All fixtures use disposable local data.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

export class BrowserEvidence {
  constructor(output) {
    this.output = resolve(output);
    this.pages = new Map();
    this.expected = new Set();
    mkdirSync(this.output, { recursive: true });
  }
  expectFailure(url) { this.expected.add(url); }
  async watch(page, label) {
    const record = { label, console: [], errors: [], failedRequests: [], httpFailures: [] };
    this.pages.set(page, record);
    await page.context().tracing.start({ screenshots: true, snapshots: true, sources: true });
    page.on("pageerror", error => record.errors.push(error.message));
    page.on("console", message => {
      if (message.type() === "error") record.console.push({ text: message.text(), url: message.location().url });
    });
    page.on("requestfailed", request => record.failedRequests.push({ url: request.url(), error: request.failure()?.errorText }));
    page.on("response", response => {
      if (response.status() >= 400) record.httpFailures.push({ url: response.url(), status: response.status() });
    });
  }
  assertClean(page) {
    const record = this.pages.get(page);
    assert.deepEqual(record.errors, [], "Unhandled browser exceptions");
    assert.deepEqual(record.console.filter(item => !this.expected.has(item.url)), [], "Unexpected console errors");
    assert.deepEqual(record.httpFailures.filter(item => !this.expected.has(item.url)), [], "Unexpected HTTP failures");
    assert.deepEqual(record.failedRequests.filter(item => !this.expected.has(item.url)
      && !/ERR_ABORTED|NS_BINDING_ABORTED/.test(item.error || "")), [], "Unexpected network failures");
  }
  async finish(page) {
    const record = this.pages.get(page);
    if (!record) return;
    this.pages.delete(page);
    writeFileSync(resolve(this.output, `${record.label}.json`), JSON.stringify(record, null, 2));
    try {
      if (!page.isClosed()) await page.screenshot({ path: resolve(this.output, `${record.label}.png`), fullPage: true });
    } finally {
      await page.context().tracing.stop({ path: resolve(this.output, `${record.label}.zip`) });
    }
  }
  async finishAll() {
    for (const page of this.pages.keys()) await this.finish(page);
  }
}
