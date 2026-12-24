"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import {
  getJob,
  getReport,
  listIssues,
  getProgress,
  processJob,
  type Issue,
  type Job,
  type Report,
} from "@/lib/ingestions";

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [job, setJob] = useState<Job | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [failure, setFailure] = useState<string | null>(null);
  const [summary, setSummary] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.all([getJob(id), getReport(id), listIssues(id)])
      .then(([found, summary, found_] ) => {
        if (!active) return;
        setJob(found);
        setReport(summary);
        setIssues(found_.items);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, [id]);

  async function runCleaning() {
    setFailure(null);
    try {
      await processJob(id);
      // Queued, not done: follow the progress until the worker finishes.
      for (let attempt = 0; attempt < 30; attempt += 1) {
        const progress = await getProgress(id);
        setSummary(`${progress.status} · ${progress.percent}%`);
        if (progress.status !== "QUEUED" && progress.status !== "PROCESSING") break;
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "cleaning failed");
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 px-6 py-12">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">
          {job ? job.source_reference : "Ingestion job"}
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          {report
            ? `${report.status} · schema v${report.schema_version} · ${report.processed_records} processed · ${report.rejected_records} rejected`
            : "Loading…"}
        </p>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">Cleaning</h2>
          <button
            type="button"
            onClick={runCleaning}
            className="rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white"
          >
            Run cleaning
          </button>
        </div>
        {summary ? (
          <p className="mt-2 text-sm text-slate-600">{summary}</p>
        ) : (
          <p className="mt-2 text-sm text-slate-600">Not cleaned yet.</p>
        )}
      </section>

      {failure ? <p className="text-sm text-red-700">{failure}</p> : null}

      <section className="grid grid-cols-3 gap-3 text-sm">
        {["VALID", "WARNING", "INVALID"].map((label) => (
          <div key={label} className="rounded-lg border border-slate-200 bg-white p-4">
            <p className="text-slate-500">{label}</p>
            <p className="text-xl font-semibold">{report ? (report.records[label] ?? 0) : 0}</p>
          </div>
        ))}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">
          Issues {report ? `(${report.issues.total})` : ""}
        </h2>
        {issues.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">No issues recorded.</p>
        ) : (
          <ul className="mt-2 divide-y divide-slate-100 text-sm">
            {issues.map((issue) => (
              <li key={issue.id} className="flex items-center justify-between py-2">
                <span>
                  <span className="font-medium">{issue.field_name || "(record)"}</span> ·{" "}
                  {issue.message}
                </span>
                <span className="text-slate-500">
                  {issue.severity} · {issue.error_code}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
