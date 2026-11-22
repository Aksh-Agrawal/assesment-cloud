import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { test, after } from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../app/api/mobile-upload/[...path]/route.ts', import.meta.url), 'utf8');
const code = ts.transpileModule(source, {compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText;
const { POST } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
const savedFetch = globalThis.fetch;
after(() => {globalThis.fetch = savedFetch;});
process.env.WEB_ORIGIN = 'https://portal.example.test';
process.env.API_URL = 'https://api.example.test';
const context = {params:Promise.resolve({path:['qr-token','imports']})};

test('mobile multipart upload stops reading at the proxy size limit', async () => {
  let upstream = false, reads = 0, cancelled = false;
  globalThis.fetch = async () => {upstream = true; return Response.json({});};
  const request = new Request('https://portal.example.test/api/mobile-upload/qr-token/imports', {
    method:'POST', headers:{'content-type':'multipart/form-data; boundary=test'}, duplex:'half',
    body:new ReadableStream({pull(controller){reads++;controller.enqueue(new Uint8Array(1024*1024));},cancel(){cancelled=true;}}),
  });
  request.nextUrl = new URL(request.url);
  const response = await POST(request, context);
  assert.equal(response.status,413);assert.equal(upstream,false);assert.ok(cancelled);assert.ok(reads<=27);
});

test('mobile multipart proxy preserves bytes and upload retry key', async () => {
  const data = new FormData();data.append('files',new Blob(['question,text']), 'paper.csv');
  const request = new Request('https://portal.example.test/api/mobile-upload/qr-token/imports', {
    method:'POST',headers:{'idempotency-key':'retry-one'},body:data,
  });request.nextUrl = new URL(request.url);
  const bytes = Buffer.from(await request.clone().arrayBuffer());
  globalThis.fetch = async (url, options) => {
    assert.equal(url,'https://api.example.test/api/v1/mobile-upload/qr-token/imports');
    assert.equal(options.headers.get('idempotency-key'),'retry-one');
    assert.deepEqual(Buffer.from(options.body),bytes);
    return Response.json({status:'queued'},{status:201});
  };
  assert.equal((await POST(request,context)).status,201);
});
