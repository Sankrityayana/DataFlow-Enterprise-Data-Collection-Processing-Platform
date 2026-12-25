export type ExportItem = {
  id: string;
  dataset_id: string;
  format: string;
  classification: string;
  status: string;
  schema_version: number;
  created_at: string | null;
};

type Success<T> = { success: true; data: T; message: string };
type Failure = { success: false; error: { code: string; message: string } };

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

export async function listExports(datasetId: string): Promise<{ items: ExportItem[]; total: number }> {
  const response = await fetch(`/api/v1/exports?dataset_id=${datasetId}`, { credentials: "include" });
  return read<{ items: ExportItem[]; total: number }>(response);
}

export async function createExport(datasetId: string, format: string): Promise<ExportItem> {
  const response = await fetch(`/api/v1/datasets/${datasetId}/exports`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken() },
    body: JSON.stringify({ format, classification: "" }),
  });
  return read<ExportItem>(response);
}
