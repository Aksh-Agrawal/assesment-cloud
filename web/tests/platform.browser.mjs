// Run every required suite, retain each exit status, and fail on any incomplete run.
import { spawnSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
const output = resolve("../artifacts/phase6/browser");
mkdirSync(output, { recursive: true });
const results = [];
for (const script of ["library-phase2", "universal-import", "assignment-resources", "knowledge-phase5", "platform-live", "password-recovery"]) {
  const result = spawnSync(process.execPath, [`tests/${script}.browser.mjs`], {
    env: process.env, encoding: "utf8", timeout: 300_000, maxBuffer: 8 * 1024 * 1024,
  });
  writeFileSync(resolve(output, `${script}.log`), (result.stdout || "") + (result.stderr || ""));
  results.push({ suite: script, status: result.status === 0 ? "PASSED" : "FAILED",
    exitCode: result.status, signal: result.signal, error: result.error?.code });
  console.log(`${script}: ${results.at(-1).status}`);
}
writeFileSync(resolve(output, "summary.json"), JSON.stringify(results, null, 2));
if (results.some(result => result.status !== "PASSED")) process.exitCode = 1;
