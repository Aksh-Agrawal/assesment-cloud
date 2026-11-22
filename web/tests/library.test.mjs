import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";
const require = createRequire(import.meta.url);
const React = require("react");
const originalSetInterval = globalThis.setInterval;
globalThis.setInterval = (...args) => { const timer = originalSetInterval(...args); timer.unref(); return timer; };
globalThis.localStorage = { getItem() { return null; }, setItem() {} };
const profile = { id: "p1", name: "NEET", status: "active" };
const pack = { set_id: "cell", title: "Cell", subject: "Biology", chapter: "Cells", version: 1, question_count: 20, size_bytes: 2000 };

function harness(personal, api) {
  const values = [], dependencies = [], jobs = [];
  let cursor = 0, effectCursor = 0;
  const hooks = { ...React,
    useState(initial) {
      const i = cursor++;
      if (!(i in values)) values[i] = initial;
      return [values[i], v => { values[i] = typeof v === "function" ? v(values[i]) : v; }];
    },
    useEffect(fn, deps) {
      const i = effectCursor++, key = JSON.stringify(deps);
      if (dependencies[i] !== key) { dependencies[i] = key; jobs.push(fn); }
    },
  };

  const statusSource = readFileSync(new URL("../components/assessment-device-status.tsx", import.meta.url), "utf8");
  const statusCode = ts.transpileModule(statusSource, { compilerOptions: { module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
  const statusModule = { exports: {} };
  new Function("require", "module", "exports", statusCode)(id => ({ react: hooks })[id] || require(id), statusModule, statusModule.exports);

  const source = readFileSync(new URL("../components/student-library.tsx", import.meta.url), "utf8");
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
  const compiledModule = { exports: {} };
  new Function("require", "module", "exports", code)(id => ({
    react: hooks,
    "next/navigation": { useRouter: () => ({ push() {} }) },
    "@/components/student-history": { ContinuePractice: "continue-practice" },
    "@/components/student-uploads": { __esModule: true, default: "student-uploads" },
    "@/components/library-resources": { __esModule: true, default: "library-resources" },
    "@/components/neet-preview": { __esModule: true, default: "neet-preview" },
    "@/components/assessment-device-status": statusModule.exports,
    "./assessment-device-status": statusModule.exports,
    "next/link": { __esModule: true, default: "a" },
    "@/lib/student-api": { studentApi: api },
    "@/components/toast": { useToast: () => ({ showToast: () => {} }), ToastProvider: ({ children }) => children },
  })[id] || require(id), compiledModule, compiledModule.exports);

  function render() { cursor = effectCursor = 0; return compiledModule.exports.default({ personal }); }
  function nodes(tree) {
    if (tree == null) return [];
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    if (typeof tree !== "object") return [tree];
    if (typeof tree.type === "function") {
      try {
        return [tree, ...nodes(tree.type(tree.props))];
      } catch {
        return [tree];
      }
    }
    return [tree, ...nodes(tree.props?.children)];
  }
  return { nodes, render,
    text: tree => nodes(tree).filter(n => typeof n === "string").join(" "),
    async flush() {
      let tree;
      for (let i = 0; i < 5; i++) {
        tree = render();
        while (jobs.length) jobs.shift()();
        await new Promise(r => setTimeout(r, 0));
      }
      return render();
    },
  };
}

function mock() {
  const calls = [];
  let chosen = false, queued = false, saved = false;
  return { calls, api: async (path, method, body) => {
    calls.push({ path, method, body });
    if (path === "profiles") return [profile];
    if (path.startsWith("library/facets")) return { items: [{ exam: "JEE Main", subject: "Physics", chapter: "Mechanics", source: "Published question bank", questions: 20, sets: 1 }], next_offset: null };
    if (path.startsWith("library/cell") && !path.endsWith("/versions")) return { ...pack, saved, selection_id: chosen ? "s1" : null, topics: { Cells: 20 }, difficulties: { 1: 20 }, web_practice: "available", pi_compatible: true };
    if (path === "jee-main") return { total: 0, chapters: [] };
    if (path.startsWith("library?")) {
      const empty = path.includes("collection=true") && !saved;
      return { items: empty ? [] : [{ ...pack, saved, selection_id: chosen ? "s1" : null }], next_offset: null };
    }
    if (path.startsWith("collection/")) { saved = method === "PUT"; return { saved }; }
    if (path.endsWith("/versions")) return [pack];
    if (path.endsWith("/links")) return [{ link_id: "l1", status: "linked", device_name: "Pi", local_profile_id: "local" }];
    if (method === "DELETE") { chosen = false; return {}; }
    if (method === "POST" && path.endsWith("/deliveries")) { queued = true; return {}; }
    if (method === "POST") { chosen = true; return { id: "s1" }; }
    return chosen ? [{ id: "s1", status: "active", set_id: "cell", pack, deliveries: queued ? [{ id: "d1", link_id: "l1", status: "queued" }] : [] }] : [];
  }};
}

function button(h, tree, name) {
  return h.nodes(tree).find(n => n?.type === "button" && (n.props?.children === name || n.props?.["aria-label"] === name));
}

test("Explore adds to the active profile with mutually exclusive practice actions", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  assert.match(h.text(tree), /Explore/);
  assert.doesNotMatch(h.text(tree), /Official|UPCOMING|General/);
  button(h, tree, "Add to Practice").props.onClick();
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path === "profiles/p1/library" && c.method === "POST" && c.body.set_id === "cell"));
  assert.match(h.text(tree), /In Practice/);
  assert.equal(button(h, tree, "Add to Practice"), undefined);
  assert.ok(h.nodes(tree).some(n => n?.props?.href === "/practice/p1"));
});

test("details load one set on demand and do not fetch versions until expanded", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  assert.ok(!m.calls.some(c => c.path.includes("/versions")));
  button(h, tree, "View details").props.onClick();
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path === "library/cell?profile_id=p1"));
  assert.match(h.text(tree), /Topics/);
  assert.match(h.text(tree), /Compatible/);
  assert.ok(!m.calls.some(c => c.path.includes("/versions")));
});

test("Practice retains explicit Pi targeting and removal", async () => {
  const m = mock(); await m.api("profiles/p1/library", "POST", { set_id: "cell" });
  const h = harness(true, m.api);
  let tree = await h.flush();
  button(h, tree, "Send to Pi").props.onClick();
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path === "profiles/p1/library/s1/deliveries" && c.body.link_id === "l1"));
  assert.match(h.text(tree), /Waiting for device/);
  button(h, tree, "Remove from Practice").props.onClick();
  tree = await h.flush();
  assert.match(h.text(tree), /No available packs/);
});

test("save and unsave remain independent of profile selection", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  button(h, tree, "Save to My Library").props.onClick();
  tree = await h.flush();
  button(h, tree, "My Library").props.onClick();
  tree = await h.flush();
  assert.match(h.text(tree), /Cell/);
  button(h, tree, "Unsave").props.onClick();
  tree = await h.flush();
  assert.equal(button(h, tree, "View details"), undefined);
  assert.ok(!m.calls.some(c => c.path.startsWith("profiles/") && ["POST", "DELETE"].includes(c.method)));
});

test("filters call the server and assignments reuse the institute route", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  const exam = h.nodes(tree).find(n => n?.props?.["aria-label"] === "Exam");
  exam.props.onChange({ target: { value: "JEE Main" } });
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path.includes("exam=JEE+Main")));
  assert.ok(h.nodes(tree).some(n => n?.props?.href === "/institutes/p1"));
  assert.match(h.text(tree), /Mechanics/);
});

test("errors clear actions and offer recovery", async () => {
  const h = harness(false, async path => {
    if (path === "profiles") return [profile];
    if (path.startsWith("library/facets")) return { items: [], next_offset: null };
    throw new Error("Reconnect to load your library");
  });
  const tree = await h.flush();
  assert.match(h.text(tree), /Reconnect/);
  assert.ok(button(h, tree, "Retry"));
  assert.equal(button(h, tree, "Add to Practice"), undefined);
});

test("unavailable practice never offers a new browser attempt", async () => {
  const h = harness(true, async path => {
    if (path === "profiles") return [profile];
    if (path.endsWith("/links")) return [];
    return [{ id: "s1", status: "active", set_id: "cell", pack: { ...pack, availability: "unavailable" }, deliveries: [] }];
  });
  const tree = await h.flush();
  assert.match(h.text(tree), /Unavailable for new practice/);
  assert.ok(!h.nodes(tree).some(n => n?.props?.href?.startsWith("/web-practice/")));
  assert.ok(button(h, tree, "Remove from Practice"));
});

test("archived unavailable packs still allow failed removal retry", async () => {
  const calls = [];
  const h = harness(true, async (path, method) => {
    calls.push({ path, method });
    if (path === "profiles") return [profile];
    if (path.endsWith("/links")) return [{ link_id: "l1", status: "linked", device_name: "Pi" }];
    return [{ id: "s1", set_id: "cell", status: "removed", pack: { ...pack, availability: "unavailable" },
      deliveries: [{ id: "d1", link_id: "l1", status: "failed", operation: "remove" }] }];
  });
  const tree = await h.flush();
  assert.equal(button(h, tree, "Retry").props.disabled, false);
  assert.equal(button(h, tree, "Send to Pi"), undefined);
  button(h, tree, "Retry").props.onClick();
  await h.flush();
  assert.ok(calls.some(c => c.path === "profiles/p1/library/s1/retry-removal" && c.method === "POST"));
});

test("profile switching clears selection filter and requests fresh scoped state", async () => {
  const m = mock();
  const h = harness(false, path => path === "profiles" ? Promise.resolve([profile, { ...profile, id: "p2", name: "Second" }]) : m.api(path));
  let tree = await h.flush();
  h.nodes(tree).find(n => n?.props?.["aria-label"] === "Practice status").props.onChange({ target: { value: "true" } });
  tree = await h.flush();
  h.nodes(tree).find(n => n?.props?.["aria-label"] === "Study profile").props.onChange({ target: { value: "p2" } });
  await h.flush();
  const request = m.calls.filter(c => c.path.startsWith("library?")).at(-1);
  assert.match(request.path, /profile_id=p2/);
  assert.doesNotMatch(request.path, /selected=/);
});
