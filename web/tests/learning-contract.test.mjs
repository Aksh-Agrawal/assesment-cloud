import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, isAbsolute, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import ts from "typescript";

const require = createRequire(import.meta.url);
const loadConfig = require("next/dist/server/config").default;
const { PHASE_PRODUCTION_BUILD } = require("next/constants");
const web = fileURLToPath(new URL("..", import.meta.url));

test("shared learning contract is inside Next's production bundling and tracing roots", async () => {
  const entry = resolve(web, "lib/learning.ts");
  const source = ts.createSourceFile(entry, readFileSync(entry, "utf8"), ts.ScriptTarget.Latest, true);
  const dependency = source.statements.find(node => ts.isImportDeclaration(node)
    && node.moduleSpecifier.text.endsWith(".json"));
  assert.ok(dependency, "Learning labels must come from the canonical shared JSON");
  const contract = resolve(dirname(entry), dependency.moduleSpecifier.text);
  assert.ok(JSON.parse(readFileSync(contract, "utf8")).assignment_types.file_submission);
  const config = await loadConfig(PHASE_PRODUCTION_BUILD, web, { silent: true });
  for (const [name, root] of [["Turbopack", config.turbopack?.root || web],
    ["output tracing", config.outputFileTracingRoot || web]]) {
    const path = relative(root, contract);
    assert.ok(!path.startsWith("..") && !isAbsolute(path), `${name} excludes the shared learning contract`);
  }
});
