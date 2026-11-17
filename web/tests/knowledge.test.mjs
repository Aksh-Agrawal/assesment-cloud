import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import ts from "typescript";

const require = createRequire(import.meta.url);
const quadrants = { confident_correct: 0, confident_wrong: 1, uncertain_correct: 0, uncertain_wrong: 0 };
const cellTheory = {
  id: "cell-theory", subject: "Biology", chapter: "Cells", topic: "Cell Theory",
  subject_key: "biology", chapter_key: "cells", quadrants, graded: 1, attempt_count: 1, accuracy: 0,
};
const organelles = {
  ...cellTheory, id: "organelles", topic: "Organelles", graded: 0, attempt_count: 0, accuracy: null,
};
const overall = {
  quadrants, percentages: quadrants, graded: 1, rated: 1, skipped: 0, unrated: 0, ungraded: 0,
};
const map = {
  overall, minimum_graded: 3, attempt_count: 1, topics: [cellTheory, organelles],
  topic_count: 2, next_offset: null, subjects: [{ key: "biology", label: "Biology", chapters: [] }],
};

function harness(studentApi) {
  const states = [];
  const effects = [];
  const pending = [];
  let cursor = 0;
  let effectCursor = 0;
  const hooks = {
    useState(initial) {
      const index = cursor++;
      if (!(index in states)) states[index] = initial;
      return [states[index], value => {
        states[index] = typeof value === "function" ? value(states[index]) : value;
      }];
    },
    useEffect(effect, dependencies) {
      const index = effectCursor++;
      const previous = effects[index];
      if (previous && dependencies.every((value, i) => value === previous.dependencies[i])) return;
      pending.push(() => {
        previous?.cleanup?.();
        effects[index] = { cleanup: effect(), dependencies };
      });
    },
  };
  const source = readFileSync(new URL("../components/student-knowledge.tsx", import.meta.url), "utf8");
  const code = ts.transpileModule(source, { compilerOptions: {
    target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true,
  } }).outputText;
  const compiled = { exports: {} };
  const imports = {
    react: hooks, "next/link": "a", "@/lib/student-api": { studentApi },
    "./recovery-actions": {}, "./student-recovery": { recoveryReasonLabels: {} },
    "./student-analytics.module.css": {}, "./student-knowledge.module.css": {},
  };
  new Function("require", "module", "exports", code)(
    id => imports[id] || require(id), compiled, compiled.exports,
  );
  function render() {
    cursor = 0;
    effectCursor = 0;
    return compiled.exports.default({ profileId: "profile-a", windowSize: 5, recovery: [], retention: [] });
  }
  async function effectsFlushed() {
    for (const effect of pending.splice(0)) effect();
    await new Promise(resolve => setImmediate(resolve));
    return render();
  }
  return { render, effectsFlushed };
}

function nodes(tree) {
  if (tree === null || tree === undefined || typeof tree === "boolean") return [];
  if (Array.isArray(tree)) return tree.flatMap(nodes);
  return typeof tree === "object" ? [tree, ...nodes(tree.props.children)] : [tree];
}

test("knowledge map retries, distinguishes unassessed topics and filters before opening a detail", async () => {
  const requests = [];
  const app = harness(async path => {
    requests.push(path);
    if (requests.length === 1) throw new Error("Temporary failure");
    return path.includes("quadrant=confident_wrong") ? { ...map, topics: [cellTheory], topic_count: 1 } : map;
  });
  assert.ok(nodes(app.render()).includes("Loading confidence results."));
  let tree = await app.effectsFlushed();
  const retry = nodes(tree).find(node => node.props?.children === "The knowledge map is unavailable.");
  retry.props.onRetry();
  assert.ok(nodes(app.render()).includes("Loading confidence results."));
  tree = await app.effectsFlushed();
  assert.ok(nodes(tree).includes("Unassessed"));
  assert.ok(nodes(tree).includes("0% accuracy"));
  const wrong = nodes(tree).find(node => node.props?.["data-tone"] === "confident_wrong");
  wrong.props.onClick();
  tree = app.render();
  assert.equal(nodes(tree).find(node => node.props?.["data-tone"] === "confident_wrong").props["aria-pressed"], true);
  tree = await app.effectsFlushed();
  assert.match(requests.at(-1), /profiles\/profile-a\/analytics\/knowledge.*quadrant=confident_wrong/);
  assert.ok(!nodes(tree).includes("Unassessed"));
  assert.ok(requests.every(path => !path.includes("topic_id=")));
  const topic = nodes(tree).find(node => node.type === "button" && node.props?.["aria-expanded"] === false);
  topic.props.onClick();
  assert.ok(nodes(app.render()).some(node => node.props?.topic?.id === "cell-theory"));
});
