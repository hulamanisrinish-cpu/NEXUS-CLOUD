const BASE = "/api/v1";
const TOKEN_KEY = "nexus.tokens";
const ORG_KEY = "nexus.org";

export const TOKENS_CHANGED = "nexus:tokens";
export const UNAUTHORIZED = "nexus:unauthorized";

export interface Tokens {
  access_token: string;
  refresh_token: string;
  token_type?: string;
  expires_in?: number;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getTokens(): Tokens | null {
  const raw = localStorage.getItem(TOKEN_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Tokens;
  } catch {
    return null;
  }
}

export function setTokens(tokens: Tokens | null) {
  if (tokens) localStorage.setItem(TOKEN_KEY, JSON.stringify(tokens));
  else localStorage.removeItem(TOKEN_KEY);
  window.dispatchEvent(new Event(TOKENS_CHANGED));
}

export function getOrgId(): number | null {
  const raw = localStorage.getItem(ORG_KEY);
  return raw ? Number(raw) : null;
}

export function setOrgId(id: number | null) {
  if (id) localStorage.setItem(ORG_KEY, String(id));
  else localStorage.removeItem(ORG_KEY);
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  skipOrg?: boolean;
  skipAuth?: boolean;
}

async function send(path: string, options: RequestOptions, accessToken: string | null) {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken && !options.skipAuth) headers.Authorization = `Bearer ${accessToken}`;
  const orgId = getOrgId();
  if (orgId && !options.skipOrg) headers["X-Organization-Id"] = String(orgId);
  Object.assign(headers, options.headers || {});

  return fetch(`${BASE}${path}`, {
    method: options.method || "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
}

let refreshing: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  const tokens = getTokens();
  if (!tokens?.refresh_token) return false;
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const response = await fetch(`${BASE}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: tokens.refresh_token }),
        });
        if (!response.ok) return false;
        const next = (await response.json()) as Tokens;
        setTokens(next);
        return true;
      } catch {
        return false;
      } finally {
        setTimeout(() => {
          refreshing = null;
        }, 0);
      }
    })();
  }
  return refreshing;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const tokens = getTokens();
  let response = await send(path, options, tokens?.access_token ?? null);

  if (response.status === 401 && !options.skipAuth) {
    const refreshed = await refreshSession();
    if (refreshed) {
      response = await send(path, options, getTokens()?.access_token ?? null);
    } else {
      setTokens(null);
      window.dispatchEvent(new Event(UNAUTHORIZED));
    }
  }

  if (!response.ok) {
    let code = "request_failed";
    let message = `Request failed (${response.status})`;
    let details: Record<string, unknown> = {};
    try {
      const payload = await response.json();
      if (payload?.error) {
        code = payload.error.code;
        message = payload.error.message;
        details = payload.error.details ?? {};
      } else if (payload?.detail) {
        message = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
      }
    } catch {
      /* non-JSON response */
    }
    if (response.status === 401) window.dispatchEvent(new Event(UNAUTHORIZED));
    throw new ApiError(response.status, code, message, details);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function query(params: Record<string, string | number | boolean | undefined | null>) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  });
  const text = search.toString();
  return text ? `?${text}` : "";
}
