"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { getDashboard, type Dashboard, type Metric } from "@/lib/reports";

function show(metric: Metric): string {
  if (metric.percent === null) return "not applicable";
  return `${metric.percent}% (${metric.numerator}/${metric.denominator})`;
}

export default function DashboardPage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getDashboard()
      .then((body) => {
        if (active) setData(body);
      })
      .catch((error: unknown) => {
        if (active) setFailure(error instanceof Error ? error.message : "could not load");
      });
    return () => {
      active = false;
    };
  }, []);

  if (!data) {
    return <main className="mx-auto max-w-5xl p-8">{failure ?? "Loading…"}</main>;
  }

  return (
    <main className="mx-auto max-w-5xl p-8">
      <h1 className="text-2xl font-semibold">Dashboard</h1>

      <section className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Tile label="Datasets" value={data.overview.datasets} />
        <Tile label="Jobs" value={data.overview.jobs} />
        <Tile label="Processed records" value={data.overview.processed_records} />
        <Tile label="Quarantined" value={data.overview.quarantined_records} />
        <Tile label="Rejected" value={data.overview.rejected_records} />
        <Tile label="Open quarantine" value={data.overview.open_quarantine} />
      </section>

      <h2 className="mt-8 font-medium">Data quality</h2>
      <ul className="mt-2 space-y-1 text-sm">
        <li>Validity after cleaning: {show(data.quality.validity_post_cleaning)}</li>
        <li>Duplicate rate: {show(data.quality.duplicate_rate)}</li>
        <li>Correction rate: {show(data.quality.correction_rate)}</li>
      </ul>

      <h2 className="mt-8 font-medium">Processing activity</h2>
      <p className="text-sm text-slate-600">Failure rate: {show(data.activity.failure_rate)}</p>
      <ul className="mt-2 space-y-1 text-sm">
        {data.activity.recent_jobs.map((job) => (
          <li key={job.id}>
            <Link className="text-blue-700" href={`/ingestions/${job.id}`}>
              {job.id.slice(0, 8)}
            </Link>{" "}
            · {job.status} · {job.total_records} records ·{" "}
            {job.duration_seconds === null ? "not run yet" : `${job.duration_seconds}s`}
          </li>
        ))}
      </ul>

      <h2 className="mt-8 font-medium">Datasets</h2>
      <ul className="mt-2 space-y-1 text-sm">
        {data.datasets.map((dataset) => (
          <li key={dataset.id}>
            <Link className="text-blue-700" href={`/datasets/${dataset.id}`}>
              {dataset.name}
            </Link>{" "}
            · {dataset.processed_records} processed · {dataset.quarantined_records} quarantined
          </li>
        ))}
      </ul>
    </main>
  );
}

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded border border-slate-200 p-3">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="text-xl font-semibold">{value}</p>
    </div>
  );
}
