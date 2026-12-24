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

export type FieldProfile = {
  name: string;
  declared_type: string;
  total: number;
  present: number;
  missing: number;
  missing_rate: number;
  distinct: number;
  top_values: { value: string; count: number }[];
  observed_types: Record<string, number>;
  minimum?: number;
  maximum?: number;
  mean?: number;
};

export type Profile = {
  dataset_id: string;
  job_id: string;
  schema_version: number;
  total_records: number;
  complete_records: number;
  records_with_missing: number;
  duplicate_records: number;
  invalid_records: number;
  fields: FieldProfile[];
};

export type DatasetRecord = {
  id: string;
  row_number: number;
  record_reference: string;
  validation_status: string | null;
  payload: Record<string, unknown>;
};

export function getProfile(id: string): Promise<Profile> {
  return request<Profile>(`/datasets/${id}/profile`);
}

export function listRecords(
  id: string,
  jobId?: string,
): Promise<{ items: DatasetRecord[]; total: number }> {
  // Scoped to one job when given, because the profile describes a single batch and a list
  // spanning every batch would quietly disagree with the numbers above it.
  const query = jobId ? `?limit=50&job_id=${jobId}` : "?limit=50";
  return request<{ items: DatasetRecord[]; total: number }>(`/datasets/${id}/records${query}`);
}

export type CleaningRule = {
  id: string;
  dataset_id: string;
  rule_name: string;
  field_name: string;
  operation: string;
  configuration: Record<string, unknown>;
  is_active: boolean;
  sequence: number;
};

export function listCleaningRules(id: string): Promise<{ items: CleaningRule[]; total: number }> {
  return request<{ items: CleaningRule[]; total: number }>(`/datasets/${id}/cleaning-rules`);
}

export function createCleaningRule(
  id: string,
  rule: { rule_name: string; field_name: string; operation: string; configuration: unknown },
): Promise<CleaningRule> {
  return request<CleaningRule>(`/datasets/${id}/cleaning-rules`, {
    method: "POST",
    body: JSON.stringify(rule),
  });
}

export function setRuleActive(id: string, isActive: boolean): Promise<CleaningRule> {
  return request<CleaningRule>(`/cleaning-rules/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
  });
}
