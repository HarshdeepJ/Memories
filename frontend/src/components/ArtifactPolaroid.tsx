"use client";

import React from "react";
import {
  Calendar,
  CheckCircle2,
  GitBranch,
  HeartHandshake,
  KeyRound,
  Lock,
  MapPin,
  Sparkles,
  Users,
} from "lucide-react";
import {
  CitedMemoryPayload,
  GroundingMode,
  LockedTeaserPayload,
} from "@/lib/types";

interface Props {
  mode: GroundingMode | null;
  spokenScript: string | null;
  citedMemory: CitedMemoryPayload | null;
  lockedTeaser: LockedTeaserPayload | null;
  latencyMs?: number | null;
  onUnlockManualCapsule?: (memoryId: string) => void;
}

export default function ArtifactPolaroid({
  mode,
  spokenScript,
  citedMemory,
  lockedTeaser,
  latencyMs,
  onUnlockManualCapsule,
}: Props) {
  // Empty idle state before first query or selection
  if (!mode && !citedMemory && !lockedTeaser) {
    return (
      <div className="flex h-full min-h-[420px] flex-col items-center justify-center rounded-2xl border border-ambervault-400/20 bg-obsidian-800/75 p-8 text-center shadow-heirloom">
        <div className="flex h-14 w-14 items-center justify-center rounded-full border border-ambervault-400/30 bg-ambervault-400/10 text-ambervault-300">
          <Sparkles className="h-6 w-6" />
        </div>
        <h3 className="mt-4 font-serif text-2xl text-[#FAF6EE]">
          Grounded Heirloom Artifact Stage
        </h3>
        <p className="mt-2 max-w-sm text-sm leading-relaxed text-zinc-400">
          Ask a question below or pick a test prompt. Every spoken response is
          deterministically anchored to an indexed{" "}
          <code className="text-ambervault-300">MemoryNode</code> — zero
          hallucination.
        </p>
      </div>
    );
  }

  // Case 3: LOCKED_TEASER — Sealed Time-Capsule Card (Secret Photo & Transcript Never Loaded)
  if (mode === "LOCKED_TEASER" && lockedTeaser) {
    return (
      <div className="flex h-full min-h-[420px] flex-col justify-between rounded-2xl border border-violet-400/35 bg-gradient-to-br from-[#191429] via-obsidian-900 to-[#241B12] p-6 shadow-heirloom">
        <div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-ambervault-400/45 bg-violet-500/20 px-3 py-1 text-xs font-semibold text-ambervault-300">
              <Lock className="h-3.5 w-3.5" />
              🔒 Time-Capsule Sealed Until Milestone
            </span>
            {latencyMs != null && (
              <span className="font-mono text-[11px] text-zinc-400">
                ui_sync: {latencyMs}ms
              </span>
            )}
          </div>

          <div className="mt-6 rounded-xl border border-ambervault-400/25 bg-black/35 p-6 text-center">
            <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full border-2 border-ambervault-400/50 bg-ambervault-400/10 text-ambervault-300 shadow-[0_0_30px_rgba(229,169,60,0.25)]">
              <Lock className="h-7 w-7" />
            </div>
            <p className="mt-3 text-[11px] font-semibold uppercase tracking-widest text-violet-300">
              {lockedTeaser.lock_type} CAPSULE • ZERO CONTEXT LEAKAGE
            </p>
            <h3 className="mt-1 font-serif text-2xl text-[#FAF6EE]">
              {lockedTeaser.milestone_label || "Sealed Milestone Capsule"}
            </h3>
            {lockedTeaser.unlock_age && (
              <p className="mt-1 text-xs text-zinc-400">
                Sealed until Recipient Age {lockedTeaser.unlock_age}
              </p>
            )}
            <p className="mt-2 text-xs text-zinc-400">
              Secret photograph URI and verbatim transcript were never loaded
              into the LLM context window.
            </p>

            {lockedTeaser.lock_type === "HARD_MANUAL" &&
              onUnlockManualCapsule && (
                <button
                  type="button"
                  onClick={() => onUnlockManualCapsule(lockedTeaser.memory_id)}
                  className="mt-5 inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-ambervault-400 to-ambervault-500 px-5 py-2.5 text-xs font-semibold text-obsidian-950 shadow-lg transition hover:brightness-110"
                >
                  <KeyRound className="h-4 w-4" />
                  Trigger Ceremonial Unlock Now
                </button>
              )}
          </div>
        </div>

        {spokenScript && (
          <blockquote className="mt-5 rounded-xl border border-white/10 bg-obsidian-950/75 p-4 font-serif text-base italic leading-relaxed text-[#FAF6EE]">
            “{spokenScript}”
          </blockquote>
        )}
      </div>
    );
  }

  // Cases 1 & 2: EXACT_GROUNDED or BOUNDARY_PIVOT with tactile Polaroid artifact card
  const isPivot = mode === "BOUNDARY_PIVOT";

  return (
    <div className="flex h-full flex-col justify-between gap-4 rounded-2xl border border-ambervault-400/20 bg-obsidian-800/85 p-5 shadow-heirloom">
      {/* Grounding Status Provenance Badge */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        {isPivot ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/45 bg-amber-500/15 px-3 py-1 text-xs font-semibold text-amber-300">
            <GitBranch className="h-3.5 w-3.5" />
            ↺ Unrecorded Topic — Pivoted to Closest Recorded Memory
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/45 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
            <CheckCircle2 className="h-3.5 w-3.5" />
            ✓ Strictly Grounded • Cited Memory #{citedMemory?.memory_id}
          </span>
        )}

        <div className="flex items-center gap-2">
          {citedMemory?.was_soft_unlocked && (
            <span className="inline-flex items-center gap-1 rounded-full border border-ambervault-400/40 bg-ambervault-400/15 px-2.5 py-0.5 text-[11px] font-medium text-ambervault-300">
              <HeartHandshake className="h-3 w-3" />
              Soft-Intent Unlocked
            </span>
          )}
          {latencyMs != null && (
            <span className="font-mono text-[11px] text-zinc-400">
              ui_sync: {latencyMs}ms
            </span>
          )}
        </div>
      </div>

      {/* Tactile Off-White Heirloom Polaroid Card */}
      {citedMemory && (
        <div className="mx-auto w-full max-w-md rounded-sm bg-polaroid p-3.5 text-polaroid-ink shadow-polaroid">
          <div className="relative overflow-hidden rounded-[2px] bg-zinc-900">
            <img
              src={citedMemory.photo_url}
              alt={citedMemory.title}
              className="h-52 w-full object-cover"
            />
            <span className="absolute bottom-2 right-2 rounded bg-black/70 px-2 py-0.5 font-mono text-[11px] tracking-wider text-ambervault-300">
              {citedMemory.captured_date}
            </span>
          </div>

          <div className="mt-3 space-y-1.5 px-1">
            <h3 className="font-serif text-xl font-semibold leading-snug text-polaroid-ink">
              {citedMemory.title}
            </h3>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-700">
              <span className="inline-flex items-center gap-1 font-medium">
                <MapPin className="h-3.5 w-3.5 text-amber-700" />
                {citedMemory.place.name}
              </span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5 text-zinc-500" />
                {citedMemory.captured_date}
              </span>
              {citedMemory.companions.length > 0 && (
                <span className="inline-flex items-center gap-1">
                  <Users className="h-3.5 w-3.5 text-zinc-500" />
                  {citedMemory.companions.join(", ")}
                </span>
              )}
            </div>
            <p className="pt-1 text-[11px] font-medium uppercase tracking-wider text-amber-800">
              {citedMemory.provenance_label}
            </p>
          </div>
        </div>
      )}

      {/* Spoken Style-Conditioned Transcript */}
      {spokenScript && (
        <blockquote className="rounded-xl border border-ambervault-400/20 bg-obsidian-950/85 p-4 font-serif text-[15px] italic leading-relaxed text-[#FAF6EE]">
          “{spokenScript}”
        </blockquote>
      )}
    </div>
  );
}
