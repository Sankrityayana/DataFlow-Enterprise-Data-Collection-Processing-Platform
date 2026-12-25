"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { createExport, listExports, type ExportItem } from "@/lib/exports";

import {
  createSchema,
  getDataset,
  listSchemas,
  type Dataset,
  type SchemaVersion,
} from "@/lib/datasets";
import { uploadCsv, type Job } from "@/lib/ingestions";
import {
  createCleaningRule,
  listCleaningRules,
  setRuleActive,
  type CleaningRule,
} from "@/lib/datasets";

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
  const [exports, setExports] = useState<ExportItem[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [rules, setRules] = useState<CleaningRule[]>([]);
  const [ruleName, setRuleName] = useState("");
  const [ruleField, setRuleField] = useState("");
  const [ruleOperation, setRuleOperation] = useState("trim");

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.all([getDataset(id), listSchemas(id), listCleaningRules(id)])
      .then(([found, versions, cleaning]) => {
        if (!active) return;
        setDataset(found);
        setSchemas(versions.items);
        setRules(cleaning.items);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    listExports(id)
      .then((body) => {
        if (active) setExports(body.items);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [id]);

  async function addRule(event: React.FormEvent) {
    event.preventDefault();
    setFailure(null);
    try {
      const created = await createCleaningRule(id, {
        rule_name: ruleName,
        field_name: ruleField,
        operation: ruleOperation,
        configuration: {},
      });
      setRules((current) => [...current, created]);
      setRuleName("");
      setRuleField("");
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "could not add the rule");
    }
  }

  async function toggleRule(rule: CleaningRule) {
    setFailure(null);
    try {
      const updated = await setRuleActive(rule.id, !rule.is_active);
      setRules((current) => current.map((item) => (item.id === rule.id ? updated : item)));
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "could not change the rule");
    }
  }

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

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">
          Cleaning rules
        </h2>
        {rules.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">No cleaning rules yet.</p>
        ) : (
          <ul className="mt-2 divide-y divide-slate-100 text-sm">
            {rules.map((rule) => (
              <li key={rule.id} className="flex items-center justify-between py-2">
                <span>
                  <span className="font-medium">{rule.rule_name}</span> · {rule.operation} on{" "}
                  {rule.field_name}
                </span>
                <button
                  type="button"
                  onClick={() => toggleRule(rule)}
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  {rule.is_active ? "Deactivate" : "Activate"}
                </button>
              </li>
            ))}
          </ul>
        )}

        <form onSubmit={addRule} className="mt-4 flex flex-wrap items-end gap-2 text-sm">
          <label className="flex flex-col gap-1">
            Name
            <input
              required
              value={ruleName}
              onChange={(event) => setRuleName(event.target.value)}
              className="rounded border border-slate-300 px-2 py-1"
            />
          </label>
          <label className="flex flex-col gap-1">
            Field
            <input
              required
              value={ruleField}
              onChange={(event) => setRuleField(event.target.value)}
              className="rounded border border-slate-300 px-2 py-1"
            />
          </label>
          <label className="flex flex-col gap-1">
            Operation
            <select
              value={ruleOperation}
              onChange={(event) => setRuleOperation(event.target.value)}
              className="rounded border border-slate-300 px-2 py-1"
            >
              {["trim", "collapse_spaces", "case", "date_format", "value_map", "default_value", "type_convert"].map(
                (operation) => (
                  <option key={operation} value={operation}>
                    {operation}
                  </option>
                ),
              )}
            </select>
          </label>
          <button
            type="submit"
            className="rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white"
          >
            Add rule
          </button>
        </form>
      </section>

      {failure ? <p className="text-sm text-red-700">{failure}</p> : null}

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">Exports</h2>
        <div className="mt-2 flex gap-2">
          {["CSV", "JSON"].map((format) => (
            <button
              key={format}
              className="rounded border border-slate-300 px-3 py-1 text-sm"
              onClick={async () => {
                try {
                  await createExport(id, format);
                  setExports((await listExports(id)).items);
                } catch (error) {
                  setFailure(error instanceof Error ? error.message : "export failed");
                }
              }}
            >
              Export {format}
            </button>
          ))}
        </div>
        <ul className="mt-3 space-y-1 text-sm">
          {exports.map((item) => (
            <li key={item.id}>
              <a className="text-blue-700" href={`/api/v1/exports/${item.id}/download`}>
                {item.format} · {item.classification || "all records"} ·{" "}
                {item.created_at ? item.created_at.slice(0, 19).replace("T", " ") : ""}
              </a>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
