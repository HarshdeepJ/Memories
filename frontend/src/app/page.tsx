import Link from "next/link";
import { ArrowRight } from "lucide-react";

export default function LandingPage() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-paper-100 px-6 py-16">
      <div className="w-full max-w-xl text-center">
        <h1 className="font-serif text-5xl font-normal tracking-tight text-ink-900 sm:text-6xl">
          Memories
        </h1>
        <p className="mt-4 text-base text-ink-500">
          Preserve your voice, places, and lived stories.
        </p>

        <div className="mt-12 grid gap-4 sm:grid-cols-2">
          <Link
            href="/creator"
            className="group flex flex-col justify-between rounded-2xl border border-paper-300 bg-paper-50 p-7 text-left shadow-soft transition hover:border-ink-900/25 hover:shadow-card"
          >
            <div>
              <span className="text-[11px] font-medium uppercase tracking-widest text-ink-400">
                Mode A
              </span>
              <h2 className="mt-2 font-serif text-2xl text-ink-900">
                Creator
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-ink-500">
                Talk through your experiences with Gemini Live and attach
                photographs as you go.
              </p>
            </div>
            <div className="mt-8 inline-flex items-center gap-1.5 text-sm font-medium text-ink-900">
              Open
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
            </div>
          </Link>

          <Link
            href="/vault"
            className="group flex flex-col justify-between rounded-2xl border border-paper-300 bg-paper-50 p-7 text-left shadow-soft transition hover:border-ink-900/25 hover:shadow-card"
          >
            <div>
              <span className="text-[11px] font-medium uppercase tracking-widest text-ink-400">
                Mode B
              </span>
              <h2 className="mt-2 font-serif text-2xl text-ink-900">
                Vault
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-ink-500">
                Revisit preserved memories, places, and milestone capsules.
              </p>
            </div>
            <div className="mt-8 inline-flex items-center gap-1.5 text-sm font-medium text-ink-900">
              Open
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
            </div>
          </Link>
        </div>
      </div>
    </main>
  );
}
