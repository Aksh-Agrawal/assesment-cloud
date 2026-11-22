import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { test, after } from "node:test";
import ts from "typescript";

// Exercise the actual route handler, erasing only TypeScript annotations.
const source = readFileSync(
  new URL("../app/api/admin/[...path]/route.ts", import.meta.url),
  "utf8",
);
const compiled = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
  },
}).outputText;
const { GET, POST, DELETE } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
);
const originalFetch = globalThis.fetch;
after(() => {
  globalThis.fetch = originalFetch;
});
process.env.WEB_ORIGIN = "https://portal.example.test";
process.env.NEXT_PUBLIC_API_URL = "https://api.example.test";
function request(method, options = {}) {
  const req = new Request(
    "https://portal.example.test/api/admin/content?limit=5",
    { method, ...options },
  );
  req.nextUrl = new URL(req.url);
  return req;
}
const context = (path) => ({ params: Promise.resolve({ path }) });

test("forwards only approved headers to the fixed admin upstream and passes session cookies", async () => {
  let captured;
  globalThis.fetch = async (url, options) => {
    captured = { url, options };
    return Response.json(
      { role: "teacher" },
      {
        headers: {
          "Set-Cookie":
            "assessment_session=opaque; HttpOnly; Secure; SameSite=Lax; Path=/",
        },
      },
    );
  };
  const response = await GET(
    request("GET", {
      headers: {
        Cookie: "assessment_session=opaque",
        Authorization: "Bearer must-not-forward",
      },
    }),
    context(["auth", "me"]),
  );
  assert.equal(response.status, 200);
  assert.equal(
    captured.url,
    "https://api.example.test/api/v1/admin/auth/me?limit=5",
  );
  assert.equal(
    captured.options.headers.get("cookie"),
    "assessment_session=opaque",
  );
  assert.equal(captured.options.headers.get("authorization"), null);
  assert.equal(
    captured.options.headers.get("origin"),
    "https://portal.example.test",
  );
  assert.equal(captured.options.cache, "no-store");
  assert.equal(captured.options.redirect, "manual");
  assert.match(response.headers.get("set-cookie"), /HttpOnly/);
  assert.equal(response.headers.get("cache-control"), "no-store");
});

test("rejects missing and untrusted origins before mutation", async () => {
  globalThis.fetch = async () => {
    throw new Error("Must not reach upstream");
  };
  for (const origin of [undefined, "https://attacker.test"]) {
    const response = await POST(
      request("POST", {
        headers: origin ? { Origin: origin } : {},
        body: "{}",
      }),
      context(["auth", "login"]),
    );
    assert.equal(response.status, 403);
  }
});

test("forwards trusted mutations and preserves exact JSON bytes", async () => {
  const body = '{ "set": "test" }\n';
  globalThis.fetch = async (_url, options) => {
    assert.equal(Buffer.from(options.body).toString(), body);
    return Response.json({ status: "saved" }, { status: 201 });
  };
  const response = await POST(
    request("POST", {
      headers: {
        Origin: process.env.WEB_ORIGIN,
        "Content-Type": "application/json",
      },
      body,
    }),
    context(["content", "upload"]),
  );
  assert.equal(response.status, 201);
});

test("rejects unsafe upstream path segments", async () => {
  for (const path of [["..", "auth"], ["."], ["auth/me"], ["%2e%2e"]]) {
    const response = await GET(request("GET"), context(path));
    assert.equal(response.status, 400);
  }
});

test("bounds streamed request bytes before contacting upstream", async () => {
  const response = await POST(
    request("POST", {
      headers: { Origin: process.env.WEB_ORIGIN },
      body: new Uint8Array(25 * 1024 * 1024 + 1),
    }),
    context(["content", "upload"]),
  );
  assert.equal(response.status, 413);
});

test("upstream failure produces a safe retryable error", async () => {
  globalThis.fetch = async () => {
    throw new Error("private upstream connection string");
  };
  const response = await DELETE(
    request("DELETE", { headers: { Origin: process.env.WEB_ORIGIN } }),
    context(["assignments", "1"]),
  );
  assert.equal(response.status, 502);
  assert.doesNotMatch(await response.text(), /private upstream/);
});

test("teaching file uploads preserve retry identity and private download headers", async () => {
  globalThis.fetch = async (_url, options) => {
    assert.equal(options.headers.get("idempotency-key"), "file-retry-key");
    return new Response("private file", {headers:{"content-disposition":'attachment; filename="work.txt"',"x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; sandbox"}});
  };
  const response = await POST(request("POST", {headers:{Origin:process.env.WEB_ORIGIN,"Idempotency-Key":"file-retry-key"},body:"file"}),context(["institutes","test","assignment-files"]));
  assert.equal(response.headers.get("x-content-type-options"),"nosniff");assert.match(response.headers.get("content-disposition"),/attachment/);assert.match(response.headers.get("content-security-policy"),/sandbox/);
});
