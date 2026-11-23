import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";
const require = createRequire(import.meta.url);
const React = require("react");
function compile(file, imports = {}) {
  const code = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const output = { exports: {} };
  new Function("require", "module", "exports", code)(id => imports[id] || require(id), output, output.exports);
  return output.exports;
}
const domain = compile("../lib/practice.ts");
const empty = () => ({
  attempt_id: "attempt", study_profile_id: "p1", status: "in_progress", revision: 0,
  set_id: "cell", version: 1, title: "Cell", subject: "Biology", chapter: "Cells",
  question_order: ["q1", "q2"],
  questions: ["q1", "q2"].map(id => ({ id, question_text: "Question " + id, has_media: false,
    options: ["A", "B", "C", "D"].map(key => ({ key, text: key + " option" })) })),
  progress: { current_index: 0, phase: "question", responses: ["q1", "q2"].map(question_id =>
    ({ question_id, selected_key: null, confidence: null, marked_review: false, response_time_ms: 0 })) },
});
function harness(file, props, api) {
  const state = [], dependencies = [], jobs = [];
  let cursor = 0, effectCursor = 0;
  const destinations = [];
  const router = { push: path => destinations.push(path), replace: path => destinations.push(path) };
  const hooks = { ...React,
    useState(initial) { const i = cursor++; if (!(i in state)) state[i] = initial;
      return [state[i], value => { state[i] = typeof value === "function" ? value(state[i]) : value; }]; },
    useRef(initial) { const i = cursor++; if (!(i in state)) state[i] = { current: initial }; return state[i]; },
    useEffect(fn, deps) { const i = effectCursor++, key = JSON.stringify(deps);
      if (deps === undefined || !(i in dependencies) || dependencies[i] !== key) { dependencies[i] = key; jobs.push(fn); } },
  };
  const Component = compile(file, { react: hooks, "next/image": { __esModule: true, default: "img" }, "next/link": { __esModule: true, default: "a" },
    "next/navigation": { useRouter: () => router }, "@/lib/student-api": { studentApi: api },
    "@/lib/api": { ApiError: class extends Error {} }, "@/lib/practice": { ...domain, practiceClock: () => 1000 },
    "@/components/jee-rich-text": { __esModule: true, default: "jee-rich-text" },
    "@/components/practice-setup": { __esModule: true, default: "practice-setup" },
  }).default;
  function render() {
    cursor = effectCursor = 0;
    const tree = Component(props);
    return typeof tree?.type === "function" ? tree.type(tree.props) : tree;
  }
  function nodes(tree) {
    if (tree == null || typeof tree === "boolean") return [];
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    if (typeof tree !== "object") return [tree];
    return [tree, ...nodes(tree.props?.children)];
  }
  function text(tree) { return nodes(tree).filter(n => typeof n === "string" || typeof n === "number").join("").replace(/\s+/g, " "); }
  return { nodes, text, destinations, render, async flush() {
    let tree;
    for (let i = 0; i < 4; i++) {
      tree = render();
      const original = globalThis.setInterval;
      globalThis.setInterval = () => 0;
      try { while (jobs.length) jobs.shift()(); } finally { globalThis.setInterval = original; }
      await new Promise(r => setTimeout(r, 0));
    }
    return render();
  }};
}
function button(h, tree, label) { return h.nodes(tree).find(n => n?.type === "button" && h.text(n) === label); }
test("practice counts use answer and review semantics", () => {
  const state = empty().progress;
  state.responses[0].selected_key = "A"; state.responses[1].marked_review = true;
  assert.deepEqual(domain.progressCounts(state), { answered: 1, unanswered: 1, marked: 1 });
  assert.equal(domain.displayDuration(65000), "1m 5s");
});
test("JEE browser practice autosaves Not Sure confidence to the existing attempt", async () => {
  let draft = empty();
  draft.set_id = "jee-main-pi-" + "a".repeat(24);
  const calls = [];
  const h = harness("../components/browser-practice.tsx", { route: ["attempt"] }, async (path, method, body) => {
    calls.push({ path, method, body });
    if (method === "PATCH") draft = { ...draft, revision: draft.revision + 1, progress: body.progress };
    return structuredClone(draft);
  });
  let tree = await h.flush();
  button(h, tree, "A. A option").props.onClick();
  tree = await h.flush();
  assert.equal(calls.at(-1).body.progress.phase, "confidence");
  assert.equal(calls.at(-1).body.progress.responses[0].confidence, "unrated");
  button(h, tree, "Not Sure").props.onClick();
  tree = await h.flush();
  assert.equal(draft.progress.responses[0].confidence, "not_sure");
  assert.equal(calls.at(-1).body.progress.responses[0].confidence, "not_sure");
  assert.ok(h.text(tree).includes("Progress saved"));
  button(h, tree, "Mark for review").props.onClick();
  tree = await h.flush();
  assert.equal(draft.progress.responses[0].marked_review, true);
  button(h, tree, "Next").props.onClick();
  await h.flush();
  assert.equal(draft.progress.current_index, 1);
});
test("failed autosave exposes retry and reuses identical mutation body", async () => {
  const requests = []; let fail = true;
  const h = harness("../components/browser-practice.tsx", { route: ["attempt"] }, async (path, method, body) => {
    if (method !== "PATCH") return empty();
    requests.push(structuredClone(body));
    if (fail) { fail = false; throw new Error("network down"); }
    return { ...empty(), revision: 1, progress: body.progress };
  });
  let tree = await h.flush();
  button(h, tree, "A. A option").props.onClick();
  tree = await h.flush();
  assert.ok(h.text(tree).includes("Connection interrupted"));
  assert.ok(!h.text(tree).includes("Progress saved"));
  button(h, tree, "Retry save").props.onClick();
  await h.flush();
  assert.deepEqual(requests[0], requests[1]);
});
test("confirmation has explicit continue/submit and uses saved revision", async () => {
  const draft = empty(); draft.revision = 7; draft.progress.phase = "submit_confirm";
  const calls = [];
  const h = harness("../components/browser-practice.tsx", { route: ["attempt"] }, async (path, method, body) => {
    calls.push({ path, method, body }); return draft;
  });
  const tree = await h.flush();
  assert.ok(button(h, tree, "Continue Practice"));
  button(h, tree, "Submit Assessment").props.onClick();
  await h.flush();
  assert.deepEqual(calls.at(-1), { path: "practice/attempt/submit", method: "POST", body: { revision: 7 } });
  assert.deepEqual(h.destinations, ["/history/attempt"]);
});
test("unified history shows distinct web and Raspberry Pi entries", async () => {
  const result = { score: 4, maximum_score: 8, correct: 1, wrong: 0, skipped: 1, accuracy: 1,
    duration_ms: 2000, confidence: {}, scoring: "server" };
  const items = ["web", "device"].map((source, i) => ({ attempt_id: "id" + i, study_profile_id: "p1",
    source, title: "Cell", version: 1, completed_at: new Date().toISOString(), result }));
  const h = harness("../components/student-history.tsx", { route: ["profile", "p1"] }, async path =>
    path === "profiles" ? [{ id: "p1", name: "NEET" }] : { items, next_offset: null });
  const tree = await h.flush(), text = h.text(tree);
  assert.ok(text.includes("Web / Completed") && text.includes("Raspberry Pi / Synced"));
  assert.equal(h.nodes(tree).filter(n => n?.props?.href === "/history/id0").length, 1);
  assert.equal(h.nodes(tree).filter(n => n?.props?.href === "/history/id1").length, 1);
});
test("foreign result errors do not render another student's review", async () => {
  const h = harness("../components/student-history.tsx", { route: ["foreign"] }, async () => { throw new Error("Attempt not found"); });
  const tree = await h.flush();
  assert.ok(h.text(tree).includes("Attempt not found"));
  assert.equal(button(h, tree, "Review All"), undefined);
});
