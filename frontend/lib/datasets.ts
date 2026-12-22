export type Dataset = {
  id: string;
  name: string;
  description: string;
  source_type: string;
  status: string;
  current_schema_version: number;
};

export type SchemaVersion = { id: string; version: number; definition: Record<string, unknown> };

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

export function listDatasets(): Promise<{ items: Dataset[]; total: number }> {
  return request<{ items: Dataset[]; total: number }>("/datasets");
}

export function createDataset(name: string, sourceType: string): Promise<Dataset> {
  return request<Dataset>("/datasets", {
    method: "POST",
    body: JSON.stringify({ name, source_type: sourceType }),
  });
}

export function getDataset(id: string): Promise<Dataset> {
  return request<Dataset>(`/datasets/${id}`);
}

export function listSchemas(id: string): Promise<{ items: SchemaVersion[] }> {
  return request<{ items: SchemaVersion[] }>(`/datasets/${id}/schemas`);
}

export function createSchema(id: string, definition: Record<string, unknown>): Promise<SchemaVersion> {
  return request<SchemaVersion>(`/datasets/${id}/schemas`, {
    method: "POST",
    body: JSON.stringify({ definition }),
  });
}
