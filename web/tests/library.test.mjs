import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";
const require = createRequire(import.meta.url);
const React = require("react");
const profile = { id: "p1", name: "NEET", status: "active" };
const pack = { set_id: "cell", title: "Cell", subject: "Biology", chapter: "Cells", version: 1, question_count: 20, size_bytes: 2000 };

function harness(personal, api, activeProfile = profile) {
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
    "@/components/neet-preview": { __esModule: true, default: "neet-preview" },
    "@/components/assessment-device-status": statusModule.exports,
    "./assessment-device-status": statusModule.exports,
    "next/link": { __esModule: true, default: "a" },
    "@/lib/student-api": { studentApi: api },
    "@/components/toast": { useToast: () => ({ showToast: () => {} }), ToastProvider: ({ children }) => children },
  })[id] || require(id), compiledModule, compiledModule.exports);

  function render() { cursor = effectCursor = 0; return compiledModule.exports.default({ personal, profile: activeProfile }); }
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
    if (path === "jee-main") return { total: 0, chapters: [] };
    if (path.startsWith("library?")) {
      const empty = path.includes("category=iat") || (path.includes("saved=true") && !saved);
      return { items: empty ? [] : [{ ...pack, saved }], next_offset: null };
    }
    if (path.startsWith("collection/")) { saved = method === "PUT"; return { saved }; }
    if (path.endsWith("/versions")) return [pack];
    if (path.endsWith("/links")) return [{ link_id: "l1", status: "linked", device_name: "Pi", local_profile_id: "local" }];
    const selection = { id: "s1", status: "active", set_id: "cell", pack, deliveries: queued ? [{ id: "d1", link_id: "l1", status: "queued" }] : [] };
    if (method === "DELETE") { chosen = false; return { ...selection, status: "removed", deliveries: [] }; }
    if (method === "POST" && path.endsWith("/deliveries")) {
      queued = true;
      return { ...selection, deliveries: [{ id: "d1", link_id: "l1", status: "queued" }] };
    }
    if (method === "POST") { chosen = true; return selection; }
    return chosen ? [selection] : [];
  }};
}

function button(h, tree, name) {
  return h.nodes(tree).find(n => n?.type === "button" && (n.props?.children === name || n.props?.["aria-label"] === name));
}

test("general library shows real metadata and selected-profile add", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  assert.ok(h.text(tree).includes("Library"));
  assert.ok(h.text(tree).includes("Cell"));
  button(h, tree, "Add to Practice").props.onClick();
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path === "profiles/p1/library" && c.method === "POST" && c.body.set_id === "cell"));
  assert.equal((h.text(tree).match(/In Practice/g) || []).length, 1);
});

test("library details expose versions and direct students to their selected profile", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  button(h, tree, "View details").props.onClick();
  tree = await h.flush();
  assert.ok(h.text(tree).includes("Start browser practice"));
  assert.ok(m.calls.some(c => c.path === "library/cell/versions"));
});

test("personal library targets an exact profile link and supports removal", async () => {
  const m = mock();
  await m.api("profiles/p1/library", "POST", { set_id: "cell" });
  const h = harness(true, m.api);
  let tree = await h.flush();
  button(h, tree, "Send to Pi").props.onClick();
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path === "profiles/p1/library/s1/deliveries" && c.body.link_id === "l1"));
  assert.ok(h.text(tree).includes("Waiting for device"));
  const removeBtn = button(h, tree, "Remove from Practice") || button(h, tree, "Remove from My Library");
  removeBtn.props.onClick();
  tree = await h.flush();
  assert.ok(m.calls.some(c => c.path === "profiles/p1/library/s1" && c.method === "DELETE"));
  assert.ok(h.text(tree).includes("No available packs"));
});

test("foreign profile errors clear personal library data and actions", async () => {
  const h = harness(true, async path => {
    if (path === "profiles") return [profile];
    if (path.startsWith("library?")) return { items: [], next_offset: null };
    throw new Error("Profile not found");
  });
  const tree = await h.flush();
  assert.ok(h.text(tree).includes("Profile not found"));
  assert.equal(button(h, tree, "Send to Pi"), undefined);
});

test("pending removal survives reload, offers re-add and never claims In Practice", async () => {
  for (const [status, step] of [["removal_requested", 1], ["device_seen", 2], ["removing", 3], ["failed", 1]]) {
    const calls = [];
    const h = harness(true, async (path, method) => {
      calls.push({ path, method });
      if (path === "profiles") return [profile];
      if (path.startsWith("library?")) return { items: [], next_offset: null };
      if (path.endsWith("/links")) return [{ link_id: "l1", status: "linked", device_name: "Pi" }];
      return [{ id: "s1", set_id: "cell", status: "removed", pack,
        deliveries: [{ id: "d1", link_id: "l1", status, operation: "remove" }] }];
    });
    const tree = await h.flush();
    assert.ok(h.text(tree).includes(status === "failed" ? "Removal failed" : "Waiting for device"));
    assert.ok(!h.text(tree).includes("In Practice"));
    assert.ok(button(h, tree, "Add to Practice"));
    assert.equal(button(h, tree, "Send to Pi"), undefined);
    assert.equal(button(h, tree, "Remove from Practice"), undefined);
    assert.equal(button(h, tree, "Remove from My Library"), undefined);
    assert.equal(h.nodes(tree).find((n) => n?.type === "progress")?.props.value, status === "failed" ? undefined : step);
    if (status === "failed") {
      button(h, tree, "Retry").props.onClick();
      await h.flush();
      assert.ok(calls.some((c) => c.path.endsWith("/retry-removal") && c.method === "POST"));
    }
  }
});

test("saved collection removes and re-adds independently of Practice", async () => {
  const m = mock(), h = harness(false, m.api);
  let tree = await h.flush();
  button(h, tree, "Add to My Library").props.onClick();
  tree = await h.flush();
  button(h, tree, "My Library").props.onClick();
  tree = await h.flush();
  assert.ok(h.text(tree).includes("Cell"));
  button(h, tree, "Remove from My Library").props.onClick();
  tree = await h.flush();
  assert.equal(button(h, tree, "Remove from My Library"), undefined);
  assert.equal(button(h, tree, "View details"), undefined);
  button(h, tree, "General").props.onClick();
  tree = await h.flush();
  assert.ok(h.text(tree).includes("Cell"));
  assert.equal(button(h, tree, "Add to Practice") !== undefined, true);
  assert.ok(!m.calls.some(c => c.path.startsWith("profiles/") && c.method === "DELETE"));
});

test("JEE Main archive chapters appear when the published practice pack list is empty", async () => {
  const h = harness(false, async (path) => {
    if (path === "profiles") return [{ ...profile, exam_context: "JEE Main" }];
    if (path.startsWith("library?")) return { items: [], next_offset: null };
    if (path === "jee-main") return {
      total: 208,
      chapters: [{ id: "physics-chapter", subject: "Physics", title: "Laws of Motion", count: 208 }],
    };
    return [];
  });
  let view = await h.flush();
  assert.match(h.text(view), /JEE Main previous-year questions/);
  assert.match(h.text(view), /208 questions across 1 chapter/);
  assert.match(h.text(view), /Laws of Motion 208 questions/);
  h.nodes(view).find((node) => node?.type === "button" && h.text(node).includes("Laws of Motion")).props.onClick();
  view = await h.flush();
  assert.ok(h.nodes(view).some((node) => node.props?.href === "/jee-main/physics-chapter"));
  assert.doesNotMatch(h.text(view), /no practice sets available|Previous page|Next page/i);
});

test("JEE Main preserves confirmed zero counts and keeps the chapter navigable", async () => {
  const h = harness(false, async (path) => {
    if (path === "profiles") return [{ ...profile, exam_context: "JEE Main" }];
    if (path.startsWith("library?")) return { items: [], next_offset: null };
    if (path === "jee-main") return {
      total: 0,
      chapters: [{ id: "empty-chapter", subject: "Physics", title: "No eligible questions", count: 0 }],
    };
    return [];
  });
  let view = await h.flush();
  assert.match(h.text(view), /0 questions across 1 chapter/);
  assert.match(h.text(view), /No eligible questions 0 questions/);
  h.nodes(view).find((node) => node?.type === "button" && h.text(node).includes("No eligible questions")).props.onClick();
  view = await h.flush();
  assert.ok(h.nodes(view).some((node) => node.props?.href === "/jee-main/empty-chapter"));
});

test("JEE Main labels unknown counts without presenting them as zero", async () => {
  const h = harness(false, async (path) => {
    if (path === "profiles") return [{ ...profile, exam_context: "JEE Main" }];
    if (path.startsWith("library?")) return { items: [], next_offset: null };
    if (path === "jee-main") return {
      total: null,
      chapters: [{ id: "unknown-chapter", subject: "Chemistry", title: "Filtered historical index", count: null }],
    };
    return [];
  });
  let view = await h.flush();
  assert.match(h.text(view), /Question count unavailable across 1 chapter/);
  assert.match(h.text(view), /Filtered historical index Question count unavailable/);
  h.nodes(view).find((node) => node?.type === "button" && h.text(node).includes("Filtered historical index")).props.onClick();
  view = await h.flush();
  assert.ok(h.nodes(view).some((node) => node.props?.href === "/jee-main/unknown-chapter"));
  assert.doesNotMatch(h.text(view), /0 questions/);
});

test("JEE chapter opens shared pack details with practice, save, browser, and Pi paths", async () => {
  const jeePack = {
    ...pack, set_id: "jee-main-pi-" + "a".repeat(24), title: "JEE Main - Laws of Motion",
    subject: "JEE Main Physics", chapter: "Laws of Motion", question_count: 12, saved: false,
  };
  const calls = [];
  let selected = false;
  let saved = false;
  const h = harness(false, async (path, method, body) => {
    calls.push({ path, method, body });
    if (path === "profiles") return [{ ...profile, exam_context: "JEE Main" }];
    if (path.startsWith("library?")) return { items: [], next_offset: null };
    if (path === "jee-main") return { total: 12, chapters: [{
      id: "a".repeat(24), subject: "Physics", title: "Laws of Motion", count: 12, years: [2024],
      library_packs: [{ ...jeePack, saved }],
    }] };
    if (path.endsWith("/versions")) return [{ ...jeePack, saved }];
    if (path.startsWith("collection/")) { saved = method === "PUT"; return { saved }; }
    if (path === "profiles/p1/library" && method === "POST") {
      selected = true;
      return { id: "selection-jee", set_id: jeePack.set_id, status: "active", pack: jeePack, deliveries: [] };
    }
    if (path === "profiles/p1/library") return selected
      ? [{ id: "selection-jee", set_id: jeePack.set_id, status: "active", pack: jeePack, deliveries: [] }]
      : [];
    if (path.endsWith("/links")) return [];
    return [];
  });
  let tree = await h.flush();
  const chapterButton = h.nodes(tree).find((node) => node?.type === "button" && h.text(node).includes("Laws of Motion"));
  assert.ok(chapterButton);
  assert.equal(h.nodes(tree).some((node) => node?.props?.href === "/jee-main/" + "a".repeat(24)), false);
  chapterButton.props.onClick();
  tree = await h.flush();
  assert.match(h.text(tree), /JEE Main chapter details/);
  assert.match(h.text(tree), /JEE Main - Laws of Motion/);
  assert.ok(h.nodes(tree).some((node) => node?.props?.href === "/web-practice/setup/p1/" + encodeURIComponent(jeePack.set_id)));
  assert.ok(button(h, tree, "Add to Practice"));
  button(h, tree, "Add to Practice").props.onClick();
  tree = await h.flush();
  assert.ok(calls.some((call) => call.path === "profiles/p1/library" && call.method === "POST" && call.body.set_id === jeePack.set_id));
  assert.ok(h.text(tree).includes("Open Practice & Downloads to send to Pi"));
  assert.ok(h.nodes(tree).some((node) => node?.props?.href === "/practice/p1"));
  button(h, tree, "Add to My Library").props.onClick();
  tree = await h.flush();
  assert.ok(calls.some((call) => call.path === "collection/" + encodeURIComponent(jeePack.set_id) && call.method === "PUT"));
  assert.ok(button(h, tree, "Remove from My Library"));
});

test("an unpublished JEE chapter offers question browsing without fake pack actions", async () => {
  const chapterId = "b".repeat(24);
  const h = harness(false, async (path) => {
    if (path === "profiles") return [{ ...profile, exam_context: "JEE Main" }];
    if (path.startsWith("library?")) return { items: [], next_offset: null };
    if (path === "jee-main") return { total: null, chapters: [{
      id: chapterId, subject: "Physics", title: "Electromagnetic Induction", count: null, years: [2024],
      library_packs: [],
    }] };
    return [];
  });
  let tree = await h.flush();
  h.nodes(tree).find((node) => node?.type === "button" && h.text(node).includes("Electromagnetic Induction")).props.onClick();
  tree = await h.flush();
  assert.match(h.text(tree), /No published JEE pack is available for this chapter yet/);
  assert.ok(h.nodes(tree).some((node) => node?.props?.href === "/jee-main/" + chapterId));
  assert.equal(button(h, tree, "Add to Practice"), undefined);
  assert.equal(button(h, tree, "Add to My Library"), undefined);
  assert.equal(button(h, tree, "Send to Pi"), undefined);
});

test("IAT profiles open the compact IAT panel and can find both exam banks in General", async () => {
  const h = harness(false, async (path) => {
    if (path === "profiles") return [{ ...profile, exam_context: "IAT" }];
    if (path.startsWith("library?")) return {
      items: path.includes("category=iat") ? [{ ...pack, title: "IAT Biology · Cell Theory", chapter: "Cell Theory" }] : [pack],
      next_offset: null,
    };
    if (path === "jee-main") return {
      total: 208,
      chapters: [{ id: "physics-chapter", subject: "Physics", title: "Laws of Motion", count: 208 }],
    };
    return [];
  }, { ...profile, exam_context: "IAT" });
  const iatView = await h.flush();
  assert.equal(button(h, iatView, "IAT").props["aria-pressed"], true);
  assert.match(h.text(iatView), /IAT previous-year questions/);
  assert.match(h.text(iatView), /Cell Theory 20 questions/);
  assert.doesNotMatch(h.text(iatView), /IAT Biology · Cell Theory/);
  assert.doesNotMatch(h.text(iatView), /JEE Main previous-year questions/);
  button(h, iatView, "General").props.onClick();
  const generalView = await h.flush();
  assert.match(h.text(generalView), /JEE Main previous-year questions/);
  assert.match(h.text(generalView), /IAT previous-year questions/);
  assert.doesNotMatch(h.text(generalView), /IAT Biology · Cell Theory/);
  button(h, generalView, "IAT question bank").props.onClick();
  assert.equal(button(h, await h.flush(), "IAT").props["aria-pressed"], true);
});
