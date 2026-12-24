"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { getProfile, listRecords, type DatasetRecord, type Profile } from "@/lib/datasets";

export default function ProfilePage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [profile, setProfile] = useState<Profile | null>(null);
  const [records, setRecords] = useState<DatasetRecord[]>([]);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    let active = true;
    getProfile(id)
      .then(async (found) => {
        if (!active) return;
        setProfile(found);
        const listed = await listRecords(id, found.job_id);
        if (active) setRecords(listed.items);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, [id]);

  const summary = profile
    ? [
        ["Records", profile.total_records],
        ["Complete", profile.complete_records],
        ["With missing fields", profile.records_with_missing],
        ["Duplicates", profile.duplicate_records],
        ["Invalid", profile.invalid_records],
      ]
    : [];

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col gap-6 px-6 py-12">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Data profile</h1>
        <p className="mt-1 text-sm text-slate-600">
          {profile
            ? `schema v${profile.schema_version} · job ${profile.job_id.slice(0, 8)}`
            : failure
              ? "No profile to show."
              : "Loading…"}
        </p>
      </header>

      {failure ? <p className="text-sm text-red-700">{failure}</p> : null}

      <section className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {summary.map(([label, value]) => (
          <div key={String(label)} className="rounded-lg border border-slate-200 bg-white p-4">
            <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
            <p className="text-xl font-semibold">{value}</p>
          </div>
        ))}
      </section>

      <section className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-left text-slate-500">
              <th className="p-3">Field</th>
              <th className="p-3">Type</th>
              <th className="p-3 text-right">Missing</th>
              <th className="p-3 text-right">Distinct</th>
              <th className="p-3 text-right">Min</th>
              <th className="p-3 text-right">Max</th>
              <th className="p-3 text-right">Mean</th>
              <th className="p-3">Observed</th>
            </tr>
          </thead>
          <tbody>
            {(profile?.fields ?? []).map((field) => (
              <tr key={field.name} className="border-b border-slate-100">
                <td className="p-3 font-medium">{field.name}</td>
                <td className="p-3 text-slate-500">{field.declared_type}</td>
                <td className="p-3 text-right">
                  {field.missing} ({(field.missing_rate * 100).toFixed(1)}%)
                </td>
                <td className="p-3 text-right">{field.distinct}</td>
                <td className="p-3 text-right">{field.minimum ?? "—"}</td>
                <td className="p-3 text-right">{field.maximum ?? "—"}</td>
                <td className="p-3 text-right">{field.mean ?? "—"}</td>
                <td className="p-3 text-slate-500">
                  {Object.entries(field.observed_types)
                    .map(([kind, count]) => `${kind} ${count}`)
                    .join(", ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">
          Records ({records.length})
        </h2>
        <ul className="mt-2 divide-y divide-slate-100 text-sm">
          {records.map((record) => (
            <li key={record.id} className="flex items-center justify-between gap-4 py-2">
              <span className="truncate font-mono text-xs">
                {JSON.stringify(record.payload)}
              </span>
              <span className="shrink-0 text-slate-500">{record.validation_status ?? "—"}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
