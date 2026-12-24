"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import {
  correctQuarantine,
  getQuarantine,
  rejectQuarantine,
  retryQuarantine,
  type QuarantineDetail,
} from "@/lib/quarantine";

export default function QuarantineDetailPage() {
  const params = useParams();
  const id = String(params.id);
  const [detail, setDetail] = useState<QuarantineDetail | null>(null);
  const [draft, setDraft] = useState("");
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getQuarantine(id)
      .then((body) => {
        if (!active) return;
        setDetail(body);
        setDraft(JSON.stringify(body.original_payload, null, 2));
      })
      .catch((error: unknown) => {
        if (active) setFailure(error instanceof Error ? error.message : "could not load");
      });
    return () => {
      active = false;
    };
  }, [id]);

  async function act(work: () => Promise<QuarantineDetail>) {
    setFailure(null);
    try {
      setDetail(await work());
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "action failed");
    }
  }

  if (!detail) {
    return <main className="mx-auto max-w-3xl p-8">{failure ?? "Loading…"}</main>;
  }

  return (
    <main className="mx-auto max-w-3xl p-8">
      <h1 className="text-2xl font-semibold">{detail.record_reference || "(no reference)"}</h1>
      <p className="mt-1 text-sm text-slate-600">{detail.reason}</p>
      <p className="text-xs text-slate-500">{detail.status}</p>

      <h2 className="mt-6 font-medium">Original payload</h2>
      <pre className="mt-2 overflow-x-auto rounded bg-slate-100 p-3 text-xs">
        {JSON.stringify(detail.original_payload, null, 2)}
      </pre>

      <h2 className="mt-6 font-medium">Issues</h2>
      <ul className="mt-2 space-y-1 text-sm">
        {detail.issues.map((issue, index) => (
          <li key={index}>
            {issue.field_name} · {issue.error_code} · {issue.message}
          </li>
        ))}
      </ul>

      <h2 className="mt-6 font-medium">Correct the record</h2>
      <textarea
        className="mt-2 h-40 w-full rounded border border-slate-300 p-2 font-mono text-xs"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
      />
      <div className="mt-2 flex gap-2">
        <button
          className="rounded bg-slate-900 px-3 py-1 text-sm text-white"
          onClick={() =>
            act(() => correctQuarantine(id, JSON.parse(draft) as Record<string, unknown>))
          }
        >
          Submit correction
        </button>
        <button
          className="rounded border border-slate-300 px-3 py-1 text-sm"
          onClick={() => act(() => retryQuarantine(id))}
        >
          Retry cleaning
        </button>
        <button
          className="rounded border border-slate-300 px-3 py-1 text-sm"
          onClick={() => act(() => rejectQuarantine(id))}
        >
          Reject
        </button>
      </div>
      {failure ? <p className="mt-2 text-sm text-red-600">{failure}</p> : null}
    </main>
  );
}
