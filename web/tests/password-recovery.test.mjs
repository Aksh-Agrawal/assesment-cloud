import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { test, after } from "node:test";
import ts from "typescript";
import { createRequire } from "node:module";

const source = readFileSync(new URL("../app/api/student/[...path]/route.ts", import.meta.url), "utf8");
const code = ts.transpileModule(source, { compilerOptions: {
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext,
}}).outputText;
const { POST, GET } = await import(`data:text/javascript;base64,${Buffer.from(code).toString("base64")}`);
const originalFetch = globalThis.fetch;
const originalEnv = { ...process.env };
after(() => { globalThis.fetch = originalFetch; process.env = originalEnv; });
const context = path => ({ params: Promise.resolve({ path: path.split("/") }) });
function request(path, method = "POST", origin = "https://student.example.test") {
  const req = new Request("https://student.example.test/api/student/" + path, {
    method, headers: { Origin: origin, Cookie: "assessment_student_session=synthetic", "Content-Type": "application/json" },
    ...(method === "GET" ? {} : { body: JSON.stringify({ email: "synthetic@example.test" }) }),
  });
  req.nextUrl = new URL(req.url);
  return req;
}
function configure() {
  process.env.WEB_ORIGIN = "https://student.example.test";
  process.env.API_URL = "https://backend.example.test";
  process.env.NEXT_PUBLIC_API_URL = "https://wrong-backend.example.test";
}
test("auth proxy uses server backend, retains cookies, Origin and exact failure status", async () => {
  configure();
  for (const [path, status] of [["auth/login", 401], ["auth/forgot-password", 202], ["auth/reset-password", 400], ["auth/login", 503]]) {
    globalThis.fetch = async (url, options) => {
      assert.equal(url, "https://backend.example.test/api/v1/student/" + path);
      assert.equal(options.headers.get("origin"), process.env.WEB_ORIGIN);
      assert.equal(options.headers.get("cookie"), "assessment_student_session=synthetic");
      assert.equal(options.redirect, "manual");
      return Response.json({ detail: "Synthetic response" }, { status, headers: {
        "Set-Cookie": "assessment_student_session=new-synthetic; HttpOnly; Secure; SameSite=Lax; Path=/",
      }});
    };
    const response = await POST(request(path), context(path));
    assert.equal(response.status, status);
    assert.match(response.headers.get("set-cookie"), /HttpOnly/);
    assert.equal(response.headers.get("cache-control"), "no-store");
  }
});
test("auth proxy rejects Origin and malformed backend configuration before forwarding credentials", async () => {
  configure();
  globalThis.fetch = async () => { throw Error("Upstream must not be contacted"); };
  assert.equal((await POST(request("auth/login", "POST", "https://evil.test"), context("auth/login"))).status, 403);
  for (const url of ["invalid", "https://backend.example.test/api/v1", "https://user:secret@backend.example.test", "https://backend.example.test?x=y"]) {
    process.env.API_URL = url;
    assert.equal((await POST(request("auth/login"), context("auth/login"))).status, 503);
  }
});
test("auth proxy reports unreachable backend as unavailable rather than invalid credentials", async () => {
  configure();
  globalThis.fetch = async () => { throw Error("synthetic network failure"); };
  const response = await POST(request("auth/login"), context("auth/login"));
  assert.equal(response.status, 502);
  assert.match((await response.json()).detail, /unavailable/i);
});
test("recovery availability supports documented public-backend fallback", async () => {
  configure(); delete process.env.API_URL;
  globalThis.fetch = async url => {
    assert.equal(url, "https://wrong-backend.example.test/api/v1/student/auth/recovery");
    return Response.json({ available: false });
  };
  assert.deepEqual(await (await GET(request("auth/recovery", "GET"), context("auth/recovery"))).json(), { available: false });
});

const require = createRequire(import.meta.url);
const React = require("react");
function compile(file, imports) {
  const compiled = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const compiledModule = { exports: {} };
  new Function("require", "module", "exports", compiled)(id => imports[id] || require(id), compiledModule, compiledModule.exports);
  return compiledModule.exports;
}
function nodes(node) {
  if (Array.isArray(node)) return node.flatMap(nodes);
  if (!node || typeof node !== "object") return [];
  return [node, ...nodes(node.props?.children)];
}
function recoveryHarness(reset, api, fragment = "") {
  const values = []; let cursor = 0, effect;
  const savedWindow = globalThis.window, savedFormData = globalThis.FormData;
  globalThis.window = { location: { hash: fragment, pathname: "/reset-password" },
    addEventListener() {}, removeEventListener() {},
    history: { replaceState() { globalThis.window.location.hash = ""; } } };
  globalThis.FormData = class { constructor(values) { this.values = values; } get(key) { return this.values[key]; } };
  const Component = compile("../components/student-password-recovery.tsx", {
    react: { ...React,
      useState(initial) { const index = cursor++; if (!(index in values)) values[index] = initial;
        return [values[index], value => { values[index] = value; }]; },
      useRef(initial) { const index = cursor++; return values[index] ??= { current: initial }; },
      useEffect(callback) { effect ||= callback; },
    },
    "next/link": { __esModule: true, default: "a" },
    "@/lib/student-api": { studentApi: api },
    "./student-auth.module.css": { __esModule: true, default: {} },
  }).default;
  const render = () => { cursor = 0; return Component({ reset }); };
  render();
  return { render, async load(strict = false) {
    const cleanup = effect(); await new Promise(setImmediate);
    if (strict) { cleanup(); effect(); await new Promise(setImmediate); }
  }, restore() { globalThis.window = savedWindow; globalThis.FormData = savedFormData; } };
}
test("recovery UI explains disabled email instead of offering a dead request", async () => {
  const harness = recoveryHarness(false, async () => ({ available: false }));
  try {
    await harness.load();
    const rendered = nodes(harness.render());
    assert.equal(rendered.filter(node => node.type === "form").length, 0);
    assert.ok(rendered.some(node => node.props.role === "status"));
    assert.ok(rendered.some(node => node.props.href === "/login"));
  } finally { harness.restore(); }
});
test("recovery UI preserves fragment token through Strict Mode, validates confirmation and consumes once", async () => {
  const calls = [], token = "a".repeat(43);
  const harness = recoveryHarness(true, async (...args) => { calls.push(args); return { message: "Password updated." }; }, "#token=" + token);
  try {
    await harness.load(true);
    assert.equal(globalThis.window.location.hash, "");
    const form = nodes(harness.render()).find(node => node.type === "form");
    assert.ok(form);
    const event = confirmation => ({ preventDefault() {}, currentTarget: { password: "synthetic-password", confirmation } });
    await form.props.onSubmit(event("mismatch"));
    assert.equal(calls.length, 0);
    assert.ok(nodes(harness.render()).some(node => node.props.role === "alert"));
    await form.props.onSubmit(event("synthetic-password"));
    assert.deepEqual(calls, [["auth/reset-password", "POST", {
      token, password: "synthetic-password", confirmation: "synthetic-password",
    }]]);
    assert.equal(nodes(harness.render()).filter(node => node.type === "form").length, 0);
  } finally { harness.restore(); }
});
test("recovery UI rejects a malformed link without a credential form", async () => {
  const harness = recoveryHarness(true, async () => { throw Error("No API request expected"); }, "#token=bad");
  try {
    await harness.load();
    assert.ok(nodes(harness.render()).some(node => node.props.role === "alert"));
    assert.equal(nodes(harness.render()).filter(node => node.type === "form").length, 0);
  } finally { harness.restore(); }
});
test("student API preserves non-JSON infrastructure failure status", async () => {
  class ApiError extends Error { constructor(status, message) { super(message); this.status = status; } }
  const { studentApi } = compile("../lib/student-api.ts", { "./api": { ApiError } });
  globalThis.fetch = async () => new Response("<html>Service unavailable</html>", { status: 503 });
  await assert.rejects(studentApi("auth/login", "POST", {}), error => error.status === 503 && /unavailable/.test(error.message));
  globalThis.fetch = async () => new Response("invalid-success-body", { status: 200 });
  await assert.rejects(studentApi("me"), error => error.status === 502 && /unreadable/.test(error.message));
});
