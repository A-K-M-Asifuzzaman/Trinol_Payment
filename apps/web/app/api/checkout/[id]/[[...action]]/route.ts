import { NextRequest, NextResponse } from "next/server";

type Context = { params: Promise<{ id: string; action?: string[] }> };
const api = process.env.PAYFLUX_API_URL || "http://127.0.0.1:8000";

async function proxy(request: NextRequest, context: Context) {
  const { id, action = [] } = await context.params;
  const operation = action.join("/");
  if (!/^[0-9a-f-]{36}$/i.test(id) || action.length > 1 ||
      !(request.method === "GET" ? ["", "events"] : ["sessions", "sender"]).includes(operation)) {
    return NextResponse.json({ error: { code: "NOT_FOUND" } }, { status: 404 });
  }
  if (request.method !== "GET" && request.headers.get("origin") !== request.nextUrl.origin) {
    return NextResponse.json({ error: { code: "ORIGIN_INVALID" } }, { status: 403 });
  }
  const cookie = `pf_checkout_${id}`;
  let body: string | undefined;
  if (operation === "sender") {
    const reader = request.body?.getReader();
    if (!reader) return NextResponse.json({ error: { code: "VALIDATION_ERROR" } }, { status: 422 });
    const chunks: Uint8Array[] = []; let size = 0;
    for (;;) {
      const part = await reader.read(); if (part.done) break;
      size += part.value.byteLength;
      if (size > 4096) { await reader.cancel(); return NextResponse.json({ error: { code: "BODY_TOO_LARGE" } }, { status: 413 }); }
      chunks.push(part.value);
    }
    body = Buffer.concat(chunks).toString("utf8");
  }
  try {
    const response = await fetch(`${api}/api/v1/checkout/${id}${operation ? `/${operation}` : ""}`, {
      method: request.method, body, cache: "no-store", signal: request.signal,
      headers: { "Content-Type": "application/json", ...(operation === "sender" ? { "X-Checkout-Session": request.cookies.get(cookie)?.value || "" } : {}) },
    });
    if (operation === "sessions" && response.ok) {
      const session = await response.json();
      const result = NextResponse.json({ ok: true }, { status: 201 });
      result.cookies.set(cookie, session.token, { httpOnly: true, secure: request.nextUrl.protocol === "https:", sameSite: "strict", path: `/api/checkout/${id}`, expires: new Date(session.expires_at) });
      result.headers.set("Cache-Control", "no-store");
      return result;
    }
    return new Response(response.body, { status: response.status, headers: {
      "Content-Type": response.headers.get("Content-Type") || "application/json",
      "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    } });
  } catch {
    return NextResponse.json({ error: { code: "SERVICE_UNAVAILABLE" } }, { status: 503 });
  }
}

export const GET = proxy;
export const POST = proxy;
