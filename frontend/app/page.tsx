"use client";

import { useEffect, useState } from "react";

import { fetchHealth, type Health } from "@/lib/api";

export default function Home() {
  const [health, setHealth] = useState<Health | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((data) => {
        if (active) setHealth(data);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-6 px-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">DataFlow</h1>
        <p className="mt-2 text-slate-600">
          Enterprise data collection, validation and processing platform.
        </p>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">
          Backend status
        </h2>
        {failure ? (
          <p className="mt-2 text-red-700">API unreachable: {failure}</p>
        ) : health ? (
          <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
            <dt className="text-slate-500">Service</dt>
            <dd className="font-medium">{health.status}</dd>
            <dt className="text-slate-500">Database</dt>
            <dd className="font-medium">{health.database}</dd>
          </dl>
        ) : (
          <p className="mt-2 text-slate-500">Checking…</p>
        )}
      </section>

      <p className="text-sm text-slate-500">
        Phase 1 of 9. Authentication, ingestion and processing are not built yet.
      </p>
    </main>
  );
}
