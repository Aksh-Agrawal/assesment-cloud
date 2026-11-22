import { NextRequest } from "next/server";
export const dynamic = "force-dynamic";

const MAX_BYTES = 25 * 1024 * 1024;

async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  if (path.some((p) => !/^[a-zA-Z0-9_.-]+$/.test(p) || p === "." || p === "..")) {
    return Response.json({ detail: "Invalid path" }, { status: 400 });
  }

  const origin = process.env.WEB_ORIGIN;
  const upstreamUrl = process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

  const headers = new Headers();
  if (origin) {
    headers.set("Origin", origin);
  }
  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers.set("content-type", contentType);
  }
  const idempotencyKey = request.headers.get("idempotency-key");
  if (idempotencyKey) headers.set("idempotency-key", idempotencyKey);

  let body: BodyInit | undefined;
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
            return Response.json({ detail: "Upload exceeds 25 MiB" }, { status: 413 });
          }
          chunks.push(value);
        }
      }
      const combined = new Uint8Array(size);
      let offset = 0;
      for (const chunk of chunks) {
        combined.set(chunk, offset);
        offset += chunk.length;
      }
      body = combined;
  }

  try {
    const upstream = await fetch(
      `${upstreamUrl.replace(/\/$/, "")}/api/v1/mobile-upload/${path.join("/")}${request.nextUrl.search}`,
      {
        method: request.method,
        headers,
        body,
        cache: "no-store",
        redirect: "manual",
        signal: AbortSignal.timeout(60000),
      },
    );

    const outputHeaders = new Headers({
      "Cache-Control": "no-store",
      "Content-Type": upstream.headers.get("content-type") || "application/json",
    });
    const disposition = upstream.headers.get("content-disposition");
    if (disposition) {
      outputHeaders.set("Content-Disposition", disposition);
    }
    outputHeaders.set("X-Content-Type-Options", "nosniff");
    const policy = upstream.headers.get("content-security-policy");
    if (policy) outputHeaders.set("Content-Security-Policy", policy);

    return new Response(upstream.body, {
      status: upstream.status,
      headers: outputHeaders,
    });
  } catch (err) {
    return Response.json(
      { detail: "Cloud API unavailable. Please check connection and try again." },
      { status: 502 },
    );
  }
}

export { proxy as GET, proxy as POST, proxy as DELETE, proxy as PATCH, proxy as PUT };
