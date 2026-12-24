"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import {
  createSchema,
  getDataset,
  listSchemas,
  type Dataset,
  type SchemaVersion,
} from "@/lib/datasets";
import { uploadCsv, type Job } from "@/lib/ingestions";

const PLACEHOLDER = JSON.stringify(
  { fields: [{ name: "record_id", type: "integer", required: true }] },
  null,
  2,
);

export default function DatasetDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [schemas, setSchemas] = useState<SchemaVersion[]>([]);
  const [draft, setDraft] = useState(PLACEHOLDER);
  const [failure, setFailure] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [job, setJob] = useState<Job | null>(null);

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.all([getDataset(id), listSchemas(id)])
      .then(([found, versions]) => {
        if (!active) return;
        setDataset(found);
        setSchemas(versions.items);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, [id]);

  async function upload(event: React.FormEvent) {
    event.preventDefault();
    setFailure(null);
    if (!file) return;
    try {
      setJob(await uploadCsv(id, file));
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "upload failed");
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setFailure(null);
    try {
      const created = await createSchema(id, JSON.parse(draft) as Record<string, unknown>);
      setSchemas((current) => [...current, created]);
      setDataset(await getDataset(id));
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "could not add the schema");
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 px-6 py-12">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">
          {dataset ? dataset.name : "Dataset"}
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          {dataset
            ? `${dataset.source_type} · ${dataset.status} · current schema v${dataset.current_schema_version}`
            : "Loading…"}
        </p>
      </header>

      <a href={`/datasets/${id}/profile`} className="text-sm underline">
        View data profile
      </a>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">
          Schema versions
        </h2>
        {schemas.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">No schema yet. Add version 1 below.</p>
        ) : (
          <ul className="mt-2 flex flex-col gap-1 text-sm">
            {schemas.map((schema) => (
              <li key={schema.id}>
                v{schema.version} · {schema.definition.fields ? "published" : "empty"}
              </li>
            ))}
          </ul>
        )}
      </section>

      <form
        onSubmit={submit}
        className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white p-4"
      >
        <label className="flex flex-col gap-1 text-sm">
          New schema version (JSON)
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            rows={10}
            className="rounded border border-slate-300 px-3 py-2 font-mono text-xs"
          />
        </label>
        <button
          type="submit"
          className="w-fit rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white"
        >
          Publish version
        </button>
      </form>

      <form
        onSubmit={upload}
        className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-4"
      >
        <input
          type="file"
          accept=".csv,.json"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          className="text-sm"
        />
        <button
          type="submit"
          disabled={!file}
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Upload CSV
        </button>
        {job ? (
          <span className="text-sm text-slate-600">
            {job.status} · {job.total_records} rows from {job.source_reference}
          </span>
        ) : null}
      </form>

      {failure ? <p className="text-sm text-red-700">{failure}</p> : null}
    </main>
  );
}
