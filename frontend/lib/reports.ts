type Success<T> = { success: true; data: T; message: string };
type Failure = { success: false; error: { code: string; message: string } };

export type Metric = { numerator: number; denominator: number; percent: number | null };

export type RecentJob = {
  id: string;
  dataset_id: string;
  status: string;
  total_records: number;
  created_at: string | null;
  duration_seconds: number | null;
};

export type Dashboard = {
  overview: {
    datasets: number;
    jobs: number;
    processed_records: number;
    quarantined_records: number;
    rejected_records: number;
    open_quarantine: number;
  };
  quality: {
    validity_post_cleaning: Metric;
    duplicate_rate: Metric;
    correction_rate: Metric;
  };
  activity: { recent_jobs: RecentJob[]; failure_rate: Metric };
  datasets: {
    id: string;
    name: string;
    status: string;
    processed_records: number;
    quarantined_records: number;
  }[];
};

export type QualityReport = {
  dataset_id: string;
  dataset_name: string;
  job_id: string;
  schema_version: number;
  generated_at: string;
  records: {
    total: number;
    evaluated: number;
    valid: number;
    corrected: number;
    quarantined: number;
    rejected: number;
  };
  metrics: {
    completeness: Metric;
    validity_initial: Metric;
    validity_post_cleaning: Metric;
    duplicate_rate: Metric;
    correction_rate: Metric;
  };
  issues: { total: number; by_severity: Record<string, number>; by_code: Record<string, number> };
};

async function read<T>(response: Response): Promise<T> {
  const body = (await response.json()) as Success<T> | Failure;
  if (!body.success) {
    throw new Error(body.error.message);
  }
  return body.data;
}

export async function getDashboard(): Promise<Dashboard> {
  const response = await fetch("/api/v1/dashboard", { credentials: "include" });
  return read<Dashboard>(response);
}

export async function getQualityReport(datasetId: string): Promise<QualityReport> {
  const response = await fetch(`/api/v1/datasets/${datasetId}/quality-report`, {
    credentials: "include",
  });
  return read<QualityReport>(response);
}
