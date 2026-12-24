export type Job = {
  id: string;
  dataset_id: string;
  source_type: string;
  source_reference: string;
  status: string;
  total_records: number;
  processed_records: number;
  rejected_records: number;
  error_message: string;
};

type Success<T> = { success: true; data: T; message: string };
type Failure = { success: false; error: { code: string; message: string; field: string | null } };

export class ApiError extends Error {}

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|; )csrf_token=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function read<T>(response: Response): Promise<T> {
  const body = (await response.json()) as Success<T> | Failure;
  if (!body.success) {
    throw new ApiError(body.error.message);
  }
  return body.data;
}

export async function listJobs(): Promise<{ items: Job[]; total: number }> {
  const response = await fetch("/api/v1/ingestions", { credentials: "include" });
  return read<{ items: Job[]; total: number }>(response);
}

export async function uploadCsv(datasetId: string, file: File): Promise<Job> {
  const form = new FormData();
  form.append("file", file);
  // No Content-Type: the browser must set the multipart boundary itself.
  const response = await fetch(`/api/v1/datasets/${datasetId}/ingestions/upload`, {
    method: "POST",
    body: form,
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
  });
  return read<Job>(response);
}

export type Issue = {
  id: string;
  raw_record_id: string;
  field_name: string;
  error_code: string;
  severity: string;
  message: string;
};

export type Report = {
  job_id: string;
  status: string;
  schema_version: number;
  total_records: number;
  processed_records: number;
  rejected_records: number;
  issues: { total: number; by_severity: Record<string, number>; by_code: Record<string, number> };
  records: Record<string, number>;
};

export async function getJob(id: string): Promise<Job> {
  const response = await fetch(`/api/v1/ingestions/${id}`, { credentials: "include" });
  return read<Job>(response);
}

export async function getReport(id: string): Promise<Report> {
  const response = await fetch(`/api/v1/ingestions/${id}/report`, { credentials: "include" });
  return read<Report>(response);
}

export async function listIssues(id: string): Promise<{ items: Issue[]; total: number }> {
  const response = await fetch(`/api/v1/ingestions/${id}/issues?limit=100`, {
    credentials: "include",
  });
  return read<{ items: Issue[]; total: number }>(response);
}

export type ProcessSummary = {
  job_id: string;
  total_records: number;
  valid: number;
  corrected: number;
  quarantined: number;
  rejected: number;
  dropped: number;
  transformations: number;
};

export type JobProgress = {
  job_id: string;
  status: string;
  total_records: number;
  processed_records: number;
  percent: number;
};

export async function processJob(id: string): Promise<Job> {
  // The API only queues the job now; the worker does the work.
  const response = await fetch(`/api/v1/ingestions/${id}/process`, {
    method: "POST",
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
  });
  return read<Job>(response);
}

export async function getProgress(id: string): Promise<JobProgress> {
  const response = await fetch(`/api/v1/ingestions/${id}/progress`, {
    credentials: "include",
  });
  return read<JobProgress>(response);
}
