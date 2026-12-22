"use client";

import { useEffect, useState } from "react";

import { listJobs, type Job } from "@/lib/ingestions";

export default function IngestionsPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listJobs()
      .then((data) => {
        if (active) setJobs(data.items);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 px-6 py-12">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Ingestion jobs</h1>
        <p className="mt-1 text-sm text-slate-600">
          {jobs.length === 0 ? "No ingestion jobs yet." : `${jobs.length} visible to you.`}
        </p>
      </header>

      {failure ? <p className="text-sm text-red-700">{failure}</p> : null}

      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-left text-slate-500">
            <th className="py-2">File</th>
            <th className="py-2">Status</th>
            <th className="py-2 text-right">Rows</th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => (
            <tr key={job.id} className="border-b border-slate-100">
              <td className="py-2">
                <a href={`/ingestions/${job.id}`} className="underline">
                  {job.source_reference}
                </a>
              </td>
              <td className="py-2">{job.status}</td>
              <td className="py-2 text-right">{job.total_records}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
