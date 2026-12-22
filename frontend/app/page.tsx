"use client";

import { useEffect, useState } from "react";

import { logout, me, type User } from "@/lib/session";

export default function Home() {
  const [user, setUser] = useState<User | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    me()
      .then((data) => {
        if (active) setUser(data);
      })
      .catch((error: Error) => {
        if (active) setFailure(error.message);
      });
    return () => {
      active = false;
    };
  }, []);

  async function signOut() {
    await logout();
    setUser(null);
    setFailure("signed out");
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-6 px-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">DataFlow</h1>
        <p className="mt-2 text-slate-600">
          Enterprise data collection, validation and processing platform.
        </p>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500">Session</h2>
        {user ? (
          <div className="mt-3 flex flex-col gap-2 text-sm">
            <p>
              Signed in as <span className="font-medium">{user.email}</span> ({user.role})
            </p>
            <button
              type="button"
              onClick={signOut}
              className="w-fit rounded border border-slate-300 px-3 py-1 text-sm"
            >
              Sign out
            </button>
          </div>
        ) : (
          <p className="mt-2 text-sm text-slate-600">
            {failure ?? "Checking…"} — <a className="underline" href="/login">sign in</a>
          </p>
        )}
      </section>

      <p className="text-sm text-slate-500">
        Phase 2a of 9. Datasets, ingestion and processing are not built yet.
      </p>
    </main>
  );
}
