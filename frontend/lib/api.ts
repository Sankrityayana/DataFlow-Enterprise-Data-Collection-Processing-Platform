export type Health = { status: string; database: string };

type Envelope<T> = { success: boolean; data: T; message: string };

export async function fetchHealth(): Promise<Health> {
  const response = await fetch("/api/v1/health", { credentials: "include" });
  const body = (await response.json()) as Envelope<Health>;
  if (!response.ok || !body.success) {
    throw new Error("the API did not answer");
  }
  return body.data;
}
