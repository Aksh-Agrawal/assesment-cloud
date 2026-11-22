import { NextRequest } from "next/server";
export const dynamic = "force-dynamic";
const MAX_BYTES = 25 * 1024 * 1024;
async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  if (path.some((p) => !/^[a-zA-Z0-9_.-]+$/.test(p) || p === "." || p === ".."))
    return Response.json({ detail: "Invalid path" }, { status: 400 });
  const origin = process.env.WEB_ORIGIN;
  const upstreamUrl = process.env.API_URL || process.env.NEXT_PUBLIC_API_URL;
  if (!origin || !upstreamUrl)
    return Response.json({ detail: "Server configuration incomplete" }, { status: 503 });
  if (
    !["GET", "HEAD"].includes(request.method) &&
    request.headers.get("origin") !== origin
  )
    return Response.json({ detail: "Untrusted origin" }, { status: 403 });
  const headers = new Headers({ Origin: origin });
  for (const key of ["cookie", "content-type", "idempotency-key"]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  let body: Uint8Array | undefined;
  if (!["GET", "HEAD"].includes(request.method)) {
    const reader = request.body?.getReader();
    const chunks: Uint8Array[] = [];
    let size = 0;
    if (reader) {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        size += value.length;
        if (size > MAX_BYTES) {
          await reader.cancel();
          return Response.json(
            { detail: "Upload exceeds 25 MiB" },
            { status: 413 },
          );
        }
        chunks.push(value);
      }
    }
    body = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) {
      body.set(chunk, offset);
      offset += chunk.length;
    }
  }
  try {
    const upstream = await fetch(
      `${upstreamUrl.replace(/\/$/, "")}/api/v1/admin/${path.join("/")}${request.nextUrl.search}`,
      {
        method: request.method,
        headers,
        body: body as BodyInit | undefined,
        cache: "no-store",
        redirect: "manual",
        signal: AbortSignal.timeout(60000),
      },
    );
    const output = new Headers({
      "Cache-Control": "no-store",
      "Content-Type":
        upstream.headers.get("content-type") || "application/json",
    });
    for (const cookie of upstream.headers.getSetCookie())
      output.append("set-cookie", cookie);
    for (const key of ["content-disposition", "x-content-type-options", "content-security-policy"]) {
      const value = upstream.headers.get(key);
      if (value) output.set(key, value);
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers: output,
    });
  } catch {
    return Response.json(
      { detail: "Cloud API unavailable. Try again shortly." },
      { status: 502 },
    );
  }
}
export { proxy as GET, proxy as POST, proxy as DELETE, proxy as PUT };
