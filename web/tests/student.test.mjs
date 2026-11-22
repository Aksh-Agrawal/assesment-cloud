import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";
const require = createRequire(import.meta.url);
const React = require("react");
class ApiError extends Error { constructor(status, message) { super(message); this.status = status; } }
function compile(file, imports) {
  const code = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const compiledModule = { exports: {} };
  new Function("require", "module", "exports", code)((id) => imports[id] || require(id), compiledModule, compiledModule.exports);
  return compiledModule.exports;
}
function harness(route, api) {
  const values = []; let cursor = 0; let effect;
  const destinations = [];
  const hooks = { ...React,
    useState(initial) { const i = cursor++; if (!(i in values)) values[i] = initial; return [values[i], v => { values[i] = v; }]; },
    useRef(current) { const i = cursor++; return values[i] ??= { current }; },
    useEffect(fn) { if (!effect) effect = fn; },
  };
  const Component = compile("../components/student-portal.tsx", {
    "@/components/student-institutes": { __esModule: true, default: "student-institutes" },
    "@/components/jee-main": { __esModule: true, default: "jee-main" },
    "@/components/student-profile-form": { __esModule: true, default: "student-profile-form" },
    "./student-auth.module.css": { __esModule: true, default: {} },
    "./student-analytics.module.css": { __esModule: true, default: {} },
    "./student-shell.module.css": { __esModule: true, default: {} },
    "@/components/student-performance": { __esModule: true, default: "student-performance", RECENT_ATTEMPT_LIMIT: 20 },
    "@/components/student-analytics": { __esModule: true, default: "student-analytics" },
    react: hooks, "@/components/browser-practice": { __esModule: true, default: "browser-practice" },
    "@/components/student-history": { __esModule: true, default: "student-history" }, "@/components/student-library": { __esModule: true, default: "student-library" }, "@/components/student-home": { __esModule: true, default: "student-home" }, "@/components/account-devices": { __esModule: true, default: "account-devices" }, "@/components/profile-links": { __esModule: true, default: "profile-links" }, "next/link": { __esModule: true, default: "a" },
    "@/components/toast": { showToast: () => {}, useToast: () => ({ showToast: () => {} }), ToastBanner: () => null, ToastProvider: ({ children }) => children },

    "next/navigation": { useRouter: () => ({ push: path => destinations.push(path) }) },
    "@/lib/api": { ApiError }, "@/lib/student-api": { studentApi: api },
  }).default;
  function render() { cursor = 0; return Component({ route }); }
  function nodes(tree) {
    if (tree == null || typeof tree === "boolean") return [];
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    if (typeof tree !== "object") return [tree];
    return [tree, ...nodes(tree.props?.children)];
  }
  return {
    destinations, render, nodes,
    text: tree => nodes(tree).filter(x => typeof x === "string").join(" "),
    async load() { render(); const oldStorage = globalThis.localStorage; globalThis.localStorage = { getItem() { return null; }, setItem() {} }; effect(); await new Promise(resolve => setTimeout(resolve, 0)); globalThis.localStorage = oldStorage; return render(); },
  };
}
const me = { id: "a", email: "a@test", display_name: "Student" };
test("student home and shell expose student navigation", async () => {
  const h = harness([], async path => path === "me" ? me : []);
  const text = h.text(await h.load());
  for (const label of ["Profiles", "Library", "History", "Analytics", "Account & Devices"]) assert.ok(text.includes(label));
  assert.doesNotMatch(text, /Global results|Publishing|Release management/);
});
test("profile list selects a profile and creation posts no owner ID", async () => {
  const calls = [];
  const h = harness(["profiles"], async (path, method, body) => {
    calls.push({ path, method, body });
    return path === "me" ? me : method === "POST" ? { id: "new" } :
      [{ id: "p1", name: "NEET", exam_context: "NEET", status: "active" }];
  });
  const tree = await h.load();
  assert.ok(h.nodes(tree).some(n => n.props?.href === "/profiles/p1"));
  const form = h.nodes(tree).find(n => n.type === "student-profile-form");
  const old = globalThis.FormData;
  globalThis.FormData = class { get(key) { return { name: "JEE", exam_context: "JEE" }[key]; } };
  try { form.props.onSubmit({ preventDefault() {}, currentTarget: {} }); await new Promise(r => setTimeout(r, 0)); }
  finally { globalThis.FormData = old; }
  assert.deepEqual(calls.at(-1), { path: "profiles", method: "POST", body: { name: "JEE", exam_context: "JEE" } });
  assert.deepEqual(h.destinations, ["/profiles/new"]);
});
test("selected profile loads detail with edit and archive", async () => {
  const h = harness(["profiles", "p1"], async path => path === "me" ? me : path === "profiles" ? [] :
    { id: "p1", name: "NEET", exam_context: "NEET", status: "active" });
  const tree = await h.load();
  const text = h.text(tree);
  assert.ok(h.nodes(tree).some(n => n.type === "student-profile-form" && n.props.profile?.id === "p1"));
  assert.ok(text.includes("Archive profile"));
});
test("analytics asks for a study profile before loading recovery", async () => {
  const h = harness(["analytics"], async path => path === "me" ? me : []);
  const text = h.text(await h.load());
  assert.ok(text.includes("Choose a study profile to see your recovery progress."));
  assert.doesNotMatch(text, /predicted|ranking|projection|recommendation/i);
});
test("login and registration have credentials and a separate staff entry", () => {
  for (const route of ["login", "register"]) {
    const h = harness([route], async () => {});
    const nodes = h.nodes(h.render());
    assert.ok(nodes.some(n => n.props?.name === "email"));
    assert.ok(nodes.some(n => n.props?.type === "password"));
    assert.ok(nodes.some(n => n.props?.href === "/staff/login"));
  }
});
test("foreign profile errors show no edit form", async () => {
  const h = harness(["profiles", "other"], async path => {
    if (path === "me") return me;
    throw new ApiError(404, "Profile not found");
  });
  const tree = await h.load();
  assert.ok(h.text(tree).includes("Profile not found"));
  assert.ok(!h.nodes(tree).some(n => n.type === "form"));
});
test("staff routes remain separate and root defaults to student", async () => {
  const page = compile("../app/[[...route]]/page.tsx", {
    "@/components/institute-portal": { __esModule: true, default: "institute-portal" },
    "@/components/portal": { __esModule: true, default: "staff-portal" },
    "@/components/student-portal": { __esModule: true, default: "student-portal" },
    "@/components/student-password-recovery": { __esModule: true, default: "password-recovery" },
  }).default;
  assert.equal((await page({ params: Promise.resolve({}) })).type, "student-portal");
  assert.equal((await page({ params: Promise.resolve({ route: ["staff", "login"] }) })).type, "staff-portal");
  assert.equal((await page({ params: Promise.resolve({ route: ["content"] }) })).type, "staff-portal");
  assert.equal((await page({ params: Promise.resolve({ route: ["forgot-password"] }) })).props.reset, false);
  assert.equal((await page({ params: Promise.resolve({ route: ["reset-password"] }) })).props.reset, true);
});
test("student proxy enforces published streams on profile edits", async () => {
  const source = readFileSync(new URL("../app/api/student/[...path]/route.ts", import.meta.url), "utf8");
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
  const { PATCH, POST } = await import("data:text/javascript;base64," + Buffer.from(compiled).toString("base64"));
  const original = globalThis.fetch;
  process.env.WEB_ORIGIN = "https://student.test";
  process.env.NEXT_PUBLIC_API_URL = "https://api.test";
  globalThis.fetch = async (url, options) => {
    assert.equal(url, "https://api.test/api/v1/student/profiles/p1?published_stream=true");
    assert.equal(options.method, "PATCH");
    assert.equal(options.headers.get("authorization"), null);
    return Response.json({ name: "Saved" });
  };
  const request = new Request("https://student.test/api/student/profiles/p1?published_stream=false", {
    method: "PATCH", body: "{}", headers: { Origin: "https://student.test" },
  });
  request.nextUrl = new URL(request.url);
  try {
    assert.equal((await PATCH(request, { params: Promise.resolve({ path: ["profiles", "p1"] }) })).status, 200);
    assert.equal((await POST(new Request(request.url, { method: "POST" }), { params: Promise.resolve({ path: ["auth", "login"] }) })).status, 403);
  } finally { globalThis.fetch = original; }
});

function linkHarness(api) {
  const values = []; let cursor = 0; let effect;
  const Component = compile("../components/profile-links.tsx", {
    react: { ...React,
      useState(initial) { const i = cursor++; if (!(i in values)) values[i] = initial; return [values[i], v => { values[i] = typeof v === "function" ? v(values[i]) : v; }]; },
      useEffect(fn) { effect = fn; },
    }, "@/lib/student-api": { studentApi: api },
  }).default;
  function render() { cursor = 0; return Component({ profileId: "p1", enabled: true }); }
  function nodes(tree) {
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    if (!tree || typeof tree !== "object") return [];
    return [tree, ...nodes(tree.props?.children)];
  }
  return { render, nodes, async load() {
    render();
    const original = globalThis.setInterval;
    globalThis.setInterval = () => 0;
    try { effect(); } finally { globalThis.setInterval = original; }
    await new Promise(r => setTimeout(r, 0));
    return render();
  }};
}
test("profile linking generates a code and cancels the exact session", async () => {
  const calls = [];
  const intent = { id: "s1", code: "ABCDEFGH23", status: "pending", expires_at: new Date(Date.now() + 600000).toISOString() };
  const h = linkHarness(async (path, method) => {
    calls.push({ path, method });
    return path.endsWith("/links") ? [] : path.endsWith("/cancel") ? { ...intent, status: "cancelled" } : intent;
  });
  let tree = await h.load();
  await h.nodes(tree).find(n => n.type === "button" && n.props.children === "Link Raspberry Pi").props.onClick();
  await new Promise(r => setTimeout(r, 0));
  tree = h.render();
  assert.ok(h.nodes(tree).some(n => n.type === "strong" && n.props.children === "ABCDE FGH23"));
  h.nodes(tree).find(n => n.type === "button" && n.props.children === "Cancel link code").props.onClick();
  await new Promise(r => setTimeout(r, 0));
  assert.equal(calls.at(-1).path, "profiles/p1/link-sessions/s1/cancel");
  assert.ok(!h.nodes(h.render()).some(n => n.type === "strong"));
});
test("profile linked-device management revokes only the selected link", async () => {
  const calls = [];
  const h = linkHarness(async (path, method) => {
    calls.push({ path, method });
    return method === "DELETE" ? {} : [{ link_id: "l1", status: "linked", device_name: "Pi",
      local_profile_id: "local", created_at: new Date().toISOString() }];
  });
  const tree = await h.load();
  const previous = globalThis.window;
  globalThis.window = { confirm: () => true };
  try {
    h.nodes(tree).find(n => n.type === "button" && n.props.children === "Unlink").props.onClick();
    await new Promise(r => setTimeout(r, 0));
    assert.ok(calls.some(c => c.path === "profiles/p1/links/l1" && c.method === "DELETE"));
  } finally { globalThis.window = previous; }
});


test("analytics navigation retains selected profile and links only its history", async () => {
  const calls=[];
  const h=harness(["analytics","p1"],async path=>{
    calls.push(path);
    if(path==="me")return me;
    if(path==="profiles")return [{id:"p1",name:"NEET",exam_context:"NEET"},{id:"p2",name:"JEE",exam_context:"JEE"}];
    if(path==="profiles/p1/analytics")return {recovery:[]};
    assert.equal(path,"profiles/p1/history?limit=20");return {items:[{attempt_id:"a1"}]};
  });
  const tree=await h.load();
  assert.ok(h.nodes(tree).some(n=>n.props?.href==="/history/profile/p1"));
  const select=h.nodes(tree).find(n=>n.type==="select");
  select.props.onChange({target:{value:"p2"}});
  assert.deepEqual(h.destinations,["/analytics/p2"]);
  assert.ok(calls.includes("profiles/p1/analytics"));
  assert.ok(calls.includes("profiles/p1/history?limit=20"));
  const analytics = h.nodes(tree).find(n => n.type === "student-analytics");
  assert.equal(analytics.props.attempts[0].attempt_id, "a1");
  assert.equal(analytics.props.profileId, "p1");
  assert.deepEqual(analytics.props.retention, []);
});

test("foreign analytics profile fails closed without a history link",async()=>{
  const h=harness(["analytics","foreign"],async path=>{
    if(path==="me")return me;
    if(path==="profiles")return [];
    throw new ApiError(404,"Profile not found");
  });
  const tree=await h.load();assert.match(h.text(tree),/Profile not found/);
  assert.ok(!h.nodes(tree).some(n=>n.props?.href==="/history/profile/foreign" && h.text(n)==="View History"));
});
