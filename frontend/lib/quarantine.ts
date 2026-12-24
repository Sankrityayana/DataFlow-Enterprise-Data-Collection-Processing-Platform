type Success<T> = { success: true; data: T; message: string };
type Failure = { success: false; error: { code: string; message: string; field: string | null } };

export type QuarantineItem = {
  id: string;
  job_id: string;
  dataset_id: string;
  record_reference: string;
  reason: string;
  status: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string | null;
};

export type QuarantineDetail = QuarantineItem & {
  original_payload: Record<string, unknown>;
  issues: {
    field_name: string;
    error_code: string;
    severity: string;
    message: string;
    original_value: unknown;
  }[];
};

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function read<T>(response: Response): Promise<T> {
  const body = (await response.json()) as Success<T> | Failure;
  if (!body.success) {
    throw new Error(body.error.message);
  }
  return body.data;
}

export async function listQuarantine(status?: string): Promise<{ items: QuarantineItem[]; total: number }> {
  const query = status ? `?status=${status}` : "";
  const response = await fetch(`/api/v1/quarantine${query}`, { credentials: "include" });
  return read<{ items: QuarantineItem[]; total: number }>(response);
}

export async function getQuarantine(id: string): Promise<QuarantineDetail> {
  const response = await fetch(`/api/v1/quarantine/${id}`, { credentials: "include" });
  return read<QuarantineDetail>(response);
}

export async function correctQuarantine(
  id: string,
  payload: Record<string, unknown>,
): Promise<QuarantineDetail> {
  const response = await fetch(`/api/v1/quarantine/${id}/correct`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
    body: JSON.stringify({ payload }),
  });
  return read<QuarantineDetail>(response);
}

export async function retryQuarantine(id: string): Promise<QuarantineDetail> {
  const response = await fetch(`/api/v1/quarantine/${id}/retry`, {
    method: "POST",
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
  });
  return read<QuarantineDetail>(response);
}

export async function rejectQuarantine(id: string): Promise<QuarantineDetail> {
  const response = await fetch(`/api/v1/quarantine/${id}/reject`, {
    method: "POST",
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
  });
  return read<QuarantineDetail>(response);
}
