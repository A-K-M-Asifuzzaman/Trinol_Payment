import { NextRequest, NextResponse } from "next/server";

type Context = { params: Promise<{ path?: string[] }> };
type Tokens = { access_token: string; refresh_token: string; expires_in: number };
const api = process.env.PAYFLUX_API_URL || "http://127.0.0.1:8000";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

async function body(request: NextRequest): Promise<Record<string, unknown> | null> {
  if (Number(request.headers.get("content-length") || 0) > 4096) return null;
  const reader = request.body?.getReader();
  if (!reader) return {};
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const part = await reader.read();
    if (part.done) break;
    size += part.value.byteLength;
    if (size > 4096) { await reader.cancel(); return null; }
    chunks.push(part.value);
  }
  try {
    const parsed: unknown = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? parsed as Record<string, unknown> : null;
  } catch { return null; }
}

function setTokens(response: NextResponse, request: NextRequest, tokens: Tokens) {
  const options = {
    httpOnly: true,
    secure: request.nextUrl.protocol === "https:",
    sameSite: "strict" as const,
    path: "/",
  };
  response.cookies.set("pf_operator_access", tokens.access_token, {
    ...options, maxAge: tokens.expires_in,
  });
  response.cookies.set("pf_operator_refresh", tokens.refresh_token, {
    ...options, maxAge: 60 * 60 * 24 * 30,
  });
}

async function relay(upstream: Response, request: NextRequest, tokens?: Tokens) {
  const response = new NextResponse(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("content-type") || "application/json",
      "Cache-Control": "no-store",
    },
  });
  if (tokens) setTokens(response, request, tokens);
  return response;
}

async function authorized(
  request: NextRequest,
  path: string,
  init: RequestInit = {},
): Promise<{ response: Response; tokens?: Tokens }> {
  let access = request.cookies.get("pf_operator_access")?.value;
  let response = await fetch(`${api}${path}`, {
    ...init,
    cache: "no-store",
    headers: { ...init.headers, Authorization: `Bearer ${access || ""}` },
  });
  if (response.status !== 401) return { response };
  const refresh = request.cookies.get("pf_operator_refresh")?.value;
  if (!refresh) return { response };
  const refreshed = await fetch(`${api}/api/v1/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
    cache: "no-store",
  });
  if (!refreshed.ok) return { response };
  const tokens = await refreshed.json() as Tokens;
  access = tokens.access_token;
  response = await fetch(`${api}${path}`, {
    ...init,
    cache: "no-store",
    headers: { ...init.headers, Authorization: `Bearer ${access}` },
  });
  return { response, tokens };
}

export async function GET(request: NextRequest, context: Context) {
  const { path = [] } = await context.params;
  let target: string;
  if (path.length === 1 && path[0] === "organizations") {
    target = "/api/v1/organizations";
  } else if (path.length === 1 && path[0] === "dashboard") {
    const organization = request.nextUrl.searchParams.get("organization_id") || "";
    const environment = request.nextUrl.searchParams.get("environment") || "test";
    if (!uuid.test(organization) || !["test", "live"].includes(environment)) {
      return NextResponse.json({ error: { code: "VALIDATION_ERROR" } }, { status: 422 });
    }
    target = `/api/v1/organizations/${organization}/dashboard?environment=${environment}`;
  } else if (path.length === 1 && path[0] === "cases") {
    const organization = request.nextUrl.searchParams.get("organization_id") || "";
    const status = request.nextUrl.searchParams.get("status");
    if (!uuid.test(organization) || (status && !["OPEN", "RESOLVED"].includes(status))) {
      return NextResponse.json({ error: { code: "VALIDATION_ERROR" } }, { status: 422 });
    }
    target = `/api/v1/organizations/${organization}/reconciliation${status ? `?status=${status}` : ""}`;
  } else {
    return NextResponse.json({ error: { code: "NOT_FOUND" } }, { status: 404 });
  }
  try {
    const result = await authorized(request, target);
    return relay(result.response, request, result.tokens);
  } catch {
    return NextResponse.json({ error: { code: "SERVICE_UNAVAILABLE" } }, { status: 503 });
  }
}

export async function POST(request: NextRequest, context: Context) {
  if (request.headers.get("origin") !== request.nextUrl.origin) {
    return NextResponse.json({ error: { code: "ORIGIN_INVALID" } }, { status: 403 });
  }
  const { path = [] } = await context.params;
  const data = await body(request);
  if (!data) return NextResponse.json({ error: { code: "VALIDATION_ERROR" } }, { status: 422 });
  if (path.length === 1 && path[0] === "session") {
    if (typeof data.email !== "string" || typeof data.password !== "string") {
      return NextResponse.json({ error: { code: "VALIDATION_ERROR" } }, { status: 422 });
    }
    try {
      const upstream = await fetch(`${api}/api/v1/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: data.email, password: data.password }),
        cache: "no-store",
      });
      if (!upstream.ok) return relay(upstream, request);
      const tokens = await upstream.json() as Tokens;
      const response = NextResponse.json({ ok: true });
      response.headers.set("Cache-Control", "no-store");
      setTokens(response, request, tokens);
      return response;
    } catch {
      return NextResponse.json({ error: { code: "SERVICE_UNAVAILABLE" } }, { status: 503 });
    }
  }
  const organization = data.organization_id;
  let target = "";
  if (typeof organization === "string" && uuid.test(organization)
      && path.length === 3 && path[0] === "cases" && uuid.test(path[1])
      && ["match", "unrelated", "note"].includes(path[2])) {
    target = `/api/v1/organizations/${organization}/reconciliation/${path[1]}/${path[2]}`;
  } else if (typeof organization === "string" && uuid.test(organization)
      && path.length === 3 && path[0] === "payments" && uuid.test(path[1])
      && path[2] === "reverse") {
    target = `/api/v1/organizations/${organization}/payments/${path[1]}/reverse`;
  } else {
    return NextResponse.json({ error: { code: "NOT_FOUND" } }, { status: 404 });
  }
  try {
    const payload = { ...data };
    delete payload.organization_id;
    const result = await authorized(request, target, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return relay(result.response, request, result.tokens);
  } catch {
    return NextResponse.json({ error: { code: "SERVICE_UNAVAILABLE" } }, { status: 503 });
  }
}

export async function DELETE(request: NextRequest, context: Context) {
  const { path = [] } = await context.params;
  if (path.length !== 1 || path[0] !== "session"
      || request.headers.get("origin") !== request.nextUrl.origin) {
    return NextResponse.json({ error: { code: "NOT_FOUND" } }, { status: 404 });
  }
  const refresh = request.cookies.get("pf_operator_refresh")?.value;
  const access = request.cookies.get("pf_operator_access")?.value;
  if (refresh && access) {
    try {
      await fetch(`${api}/api/v1/auth/logout`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${access}` },
        body: JSON.stringify({ refresh_token: refresh }),
        cache: "no-store",
      });
    } catch { /* Cookies are still cleared locally. */ }
  }
  const response = new NextResponse(null, { status: 204 });
  response.cookies.delete("pf_operator_access");
  response.cookies.delete("pf_operator_refresh");
  return response;
}
