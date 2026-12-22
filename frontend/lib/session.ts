export type User = { id: string; email: string; role: string; is_active: boolean };

type Success<T> = { success: true; data: T; message: string };
type Failure = { success: false; error: { code: string; message: string; field: string | null } };

export class ApiError extends Error {}

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|; )csrf_token=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {};
  if (init.body) {
    headers["Content-Type"] = "application/json";
  }
  if (method !== "GET") {
    // The cookie is readable so the client can echo it; another origin cannot.
    headers["X-CSRF-Token"] = csrfToken();
  }
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });
  const body = (await response.json()) as Success<T> | Failure;
  if (!body.success) {
    throw new ApiError(body.error.message);
  }
  return body.data;
}

export function register(email: string, password: string): Promise<User> {
  return request<User>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function login(email: string, password: string): Promise<User> {
  return request<User>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function logout(): Promise<null> {
  return request<null>("/auth/logout", { method: "POST" });
}

export function me(): Promise<User> {
  return request<User>("/auth/me");
}
