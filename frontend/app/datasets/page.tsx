"use client";

import { useEffect, useState } from "react";

import { createDataset, listDatasets, type Dataset } from "@/lib/datasets";

export default function DatasetsPage() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [name, setName] = useState("");
  const [sourceType, setSourceType] = useState("CSV");
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listDatasets()
      .then((data) => {
        if (active) setDatasets(data.items);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, []);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setFailure(null);
    try {
      const created = await createDataset(name, sourceType);
      setDatasets((current) => [created, ...current]);
      setName("");
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "could not create the dataset");
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 px-6 py-12">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Datasets</h1>
        <p className="mt-1 text-sm text-slate-600">
          {datasets.length === 0 ? "No datasets yet." : `${datasets.length} visible to you.`}
        </p>
      </header>

      <form
        onSubmit={submit}
        className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4"
      >
        <label className="flex flex-col gap-1 text-sm">
          Name
          <input
            required
            value={name}
            onChange={(event) => setName(event.target.value)}
            className="rounded border border-slate-300 px-3 py-2"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Source
          <select
            value={sourceType}
            onChange={(event) => setSourceType(event.target.value)}
            className="rounded border border-slate-300 px-3 py-2"
          >
            <option value="CSV">CSV</option>
            <option value="JSON">JSON</option>
            <option value="API">API</option>
          </select>
        </label>
        <button
          type="submit"
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white"
        >
          Create
        </button>
      </form>

      {failure ? <p className="text-sm text-red-700">{failure}</p> : null}

      <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
        {datasets.map((dataset) => (
          <li key={dataset.id} className="flex items-center justify-between px-4 py-3 text-sm">
            <a href={`/datasets/${dataset.id}`} className="font-medium underline">
              {dataset.name}
            </a>
            <span className="text-slate-500">
              {dataset.source_type} · {dataset.status} · schema v{dataset.current_schema_version}
            </span>
          </li>
        ))}
      </ul>
    </main>
  );
}
