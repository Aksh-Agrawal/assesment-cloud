import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import ts from "typescript";
const require = createRequire(import.meta.url);

function harness(api, filename = "student-concepts", props = {}) {
  const states = [], effects = [], queued = [];
  let cursor = 0, effectCursor = 0;
  const hooks = {
    useState(initial) {
      const id = cursor++;
      if (!(id in states)) states[id] = initial;
      return [states[id], value => { states[id] = typeof value === "function" ? value(states[id]) : value; }];
    },
    useEffect(effect, dependencies) {
      const id = effectCursor++, previous = effects[id];
      if (previous && dependencies.every((value, index) => value === previous.dependencies[index])) return;
      queued.push(() => { previous?.cleanup?.(); effects[id] = { dependencies, cleanup: effect() }; });
    },
  };
  const code = ts.transpileModule(readFileSync(new URL(`../components/${filename}.tsx`, import.meta.url), "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const compiled = { exports: {} }, imports = {
    react: hooks, "next/link": "a", "@/lib/student-api": { studentApi: api },
    "./recovery-actions": { RecoveryActions: "check-actions" },
    "./student-analytics.module.css": {}, "./student-knowledge.module.css": {},
  };
  new Function("require", "module", "exports", code)(id => imports[id] || require(id), compiled, compiled.exports);
  let currentProps = { profileId: "p1", windowSize: 20, recovery: [], onRefresh() {}, onTopics() {}, ...props };
  const render = values => { currentProps = { ...currentProps, ...values }; cursor = effectCursor = 0; return compiled.exports.default(currentProps); };
  const flush = async () => { queued.splice(0).forEach(effect => effect()); await new Promise(resolve => setImmediate(resolve)); return render(); };
  return { render, flush };
}
function nodes(tree) {
  if (tree === null || tree === undefined || typeof tree === "boolean") return [];
  if (Array.isArray(tree)) return tree.flatMap(nodes);
  return typeof tree === "object" ? [tree, ...nodes(tree.props.children)] : [tree];
}
const facet = { namespace: "Pilot curriculum", subject: "Biology", chapter: "Cells" };
const concept = {
  ...facet, id: "concept-one", name: "Ribosomes", graded: 3, rated: 2, attempt_count: 2,
  skipped: 1, ungraded: 1, missing_confidence: 1, explicit_unrated: 1,
  accuracy: 1 / 3, gap: "repeated", last_practiced_at: "2026-11-22T00:00:00Z",
  quadrants: { confident_correct: 0, confident_wrong: 2, uncertain_correct: 0, uncertain_wrong: 0 },
  comparison: { status: "Limited Evidence", previous_graded: 1, recent_graded: 2, previous_accuracy: null, recent_accuracy: null, rule: "Requires comparable samples" },
  prerequisites: [{ id: "prior", name: "Cell structure" }], related_topics: ["legacy-topic"],
  evidence: [{ attempt_id: "attempt-one", question_id: "question/one", source: "device", completed_at: "2026-11-22T00:00:00Z", outcome: "wrong", selected_key: "B", confidence: null }],
};
const data = { items: [concept], mapped_responses: 3, unmapped_responses: 4, concept_count: 1, next_offset: null, facets: [facet] };

test("reviewed concepts retry safely and preserve exact question review and missing-confidence labels", async () => {
  let calls = 0;
  const app = harness(async () => { if (++calls === 1) throw Error("offline"); return data; });
  assert.ok(nodes(app.render()).includes("Loading reviewed concepts."));
  let tree = await app.flush();
  nodes(tree).find(node => node.type === "button" && node.props.children === "Retry concept results").props.onClick();
  app.render(); tree = await app.flush();
  assert.ok(nodes(tree).includes("Ribosomes"));
  assert.ok(nodes(tree).includes("Confidence not recorded"));
  assert.equal(nodes(tree).find(node => node.type === "a" && node.props.href.includes("/question/")).props.href,
    "/history/attempt-one/question/question%2Fone");
  assert.ok(nodes(tree).some(node => typeof node === "string" && node.includes("Cell structure")));
});

test("concept filters and profile switching request isolated evidence and clear stale results", async () => {
  const paths = [], app = harness(async path => { paths.push(path); return data; });
  app.render(); let tree = await app.flush();
  const exam = nodes(tree).find(node => node.type === "select" && nodes(node).includes("All curricula"));
  exam.props.onChange({ target: { value: "Pilot curriculum" } });
  app.render(); await app.flush();
  assert.match(paths.at(-1), /namespace=Pilot\+curriculum/);
  assert.ok(!nodes(app.render({ profileId: "p2" })).includes("Ribosomes"));
  await app.flush(); assert.match(paths.at(-1), /^profiles\/p2\//);
});

test("unmapped questions show the recorded-topic workflow without invented concept rows", async () => {
  let opened = false;
  const app = harness(async () => ({ ...data, items: [], mapped_responses: 0, concept_count: 0 }), "student-concepts", { onTopics() { opened = true; } });
  app.render(); const tree = await app.flush();
  assert.ok(!nodes(tree).includes("Ribosomes"));
  nodes(tree).find(node => node.type === "button" && node.props.children === "View recorded topics").props.onClick();
  assert.equal(opened, true);
});

test("retention preserves old review history outside the recent attempt window", () => {
  const topics = [{ id: "topic", topic: "Cells", subject: "Biology", chapter: "Cells", status: "retained", due_at: null,
    history: [{ id: "old-stage", day: 21, attempt_id: "old-attempt", question_id: "old-q", passed: true, completed_at: "2026-10-01T00:00:00Z" }] }];
  const app = harness(async () => ({}), "student-retention", { topics, recentIds: new Set() });
  let tree = app.render();
  assert.ok(!nodes(tree).some(node => node.type === "a" && node.props.href.includes("old-attempt")));
  nodes(tree).find(node => node.type === "select").props.onChange({ target: { value: "all" } });
  tree = app.render();
  assert.ok(nodes(tree).some(node => node.type === "a" && node.props.href.includes("old-attempt")));
});
