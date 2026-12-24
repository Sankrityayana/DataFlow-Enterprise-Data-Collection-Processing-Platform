"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { listQuarantine, type QuarantineItem } from "@/lib/quarantine";

const STATUSES = ["", "PENDING_REVIEW", "UNDER_INVESTIGATION", "CORRECTED", "REJECTED", "REPROCESSED"];

export default function QuarantinePage() {
  const [items, setItems] = useState<QuarantineItem[]>([]);
  const [status, setStatus] = useState("");
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listQuarantine(status || undefined)
      .then((body) => {
        if (active) setItems(body.items);
      })
      .catch((error: unknown) => {
        if (active) setFailure(error instanceof Error ? error.message : "could not load");
      });
    return () => {
      active = false;
    };
  }, [status]);

  return (
    <main className="mx-auto max-w-4xl p-8">
      <h1 className="text-2xl font-semibold">Quarantine</h1>
      <p className="mt-1 text-sm text-slate-600">Records that need a person to look at them.</p>

      <div className="mt-4">
        <select
          className="rounded border border-slate-300 px-2 py-1 text-sm"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          {STATUSES.map((value) => (
            <option key={value} value={value}>
              {value || "all statuses"}
            </option>
          ))}
        </select>
      </div>

      {failure ? <p className="mt-4 text-sm text-red-600">{failure}</p> : null}

      <ul className="mt-6 space-y-2">
        {items.map((item) => (
          <li key={item.id} className="rounded border border-slate-200 p-3">
            <Link className="font-medium text-blue-700" href={`/quarantine/${item.id}`}>
              {item.record_reference || "(no reference)"}
            </Link>
            <p className="text-sm text-slate-600">{item.reason}</p>
            <p className="text-xs text-slate-500">{item.status}</p>
          </li>
        ))}
      </ul>
      {items.length === 0 && !failure ? (
        <p className="mt-6 text-sm text-slate-600">Nothing in quarantine.</p>
      ) : null}
    </main>
  );
}
