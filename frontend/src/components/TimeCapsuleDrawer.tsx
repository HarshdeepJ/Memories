"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  Clock,
  HeartHandshake,
  KeyRound,
  Lock,
  MapPin,
  Sparkles,
  X,
} from "lucide-react";
import { unlockMilestoneCapsule } from "@/lib/api";
import { MaskedMemorySummary } from "@/lib/types";

interface Props {
  isOpen: boolean;
  vaultId: string;
  recipientAge: number;
  memories: MaskedMemorySummary[];
  onClose: () => void;
  onCapsuleUnlocked: (unlockedMemory: MaskedMemorySummary) => void;
  onSelectMemory?: (memory: MaskedMemorySummary) => void;
}

export default function TimeCapsuleDrawer({
  isOpen,
  vaultId,
  recipientAge,
  memories,
  onClose,
  onCapsuleUnlocked,
  onSelectMemory,
}: Props) {
  const [unlockingId, setUnlockingId] = useState<string | null>(null);
  const [justUnlockedId, setJustUnlockedId] = useState<string | null>(null);

  if (!isOpen) return null;

  const lockedCapsules = memories.filter((m) => m.is_locked);
  const unlockedMemories = memories.filter((m) => !m.is_locked);

  const handleCeremonialUnlock = async (memoryId: string) => {
    setUnlockingId(memoryId);
    try {
      const res = await unlockMilestoneCapsule(vaultId, memoryId);
      setJustUnlockedId(memoryId);
      onCapsuleUnlocked(res.memory);
    } finally {
      setUnlockingId(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-ambervault-400/25 bg-obsidian-900 shadow-2xl">
        {/* Drawer Header */}
        <div className="flex items-center justify-between border-b border-white/10 px-6 py-5">
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-widest text-ambervault-400">
              Milestone Gatekeeper • Recipient Age {recipientAge}
            </span>
            <h2 className="font-serif text-2xl text-[#FAF6EE]">
              Time-Capsule Legacy Drawer
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-white/10 p-2 text-zinc-400 transition hover:border-white/30 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto p-6">
          {/* Sealed Time Capsules */}
          <div>
            <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ambervault-300">
              <Lock className="h-3.5 w-3.5" />
              Sealed Lifecycle Capsules ({lockedCapsules.length})
            </h3>
            <p className="mt-1 text-xs text-zinc-400">
              Secret transcripts and photographs remain isolated on disk until
              milestone criteria are satisfied.
            </p>

            {lockedCapsules.length === 0 ? (
              <div className="mt-3 rounded-xl border border-white/10 bg-obsidian-800/60 p-4 text-xs text-zinc-400">
                All lifecycle capsules are currently unlocked!
              </div>
            ) : (
              <div className="mt-3 space-y-3">
                {lockedCapsules.map((cap) => {
                  const lk = cap.milestone_lock;
                  const isManual = lk.lock_type === "HARD_MANUAL";
                  const isAge = lk.lock_type === "HARD_AGE";
                  const isSoft = lk.lock_type === "SOFT_INTENT";

                  return (
                    <div
                      key={cap.memory_id}
                      className="rounded-xl border border-ambervault-400/30 bg-gradient-to-br from-obsidian-800 via-obsidian-800 to-ambervault-500/10 p-4"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="space-y-1">
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-ambervault-400/35 bg-ambervault-400/10 px-2.5 py-0.5 text-[11px] font-medium text-ambervault-300">
                            {isAge && <Clock className="h-3 w-3" />}
                            {isManual && <Lock className="h-3 w-3" />}
                            {isSoft && <HeartHandshake className="h-3 w-3" />}
                            {lk.lock_type}
                          </span>
                          <h4 className="font-serif text-lg text-[#FAF6EE]">
                            {lk.milestone_label || "Sealed Milestone Capsule"}
                          </h4>
                          {isAge && lk.unlock_age && (
                            <p className="text-xs text-zinc-400">
                              Unlocks automatically at Age {lk.unlock_age}{" "}
                              (adjust Age Slider above to preview).
                            </p>
                          )}
                          {isSoft && (
                            <p className="text-xs text-zinc-400">
                              Unlocks organically during conversation when
                              emotional intent{" "}
                              <code className="text-ambervault-300">
                                {lk.soft_intent_tag}
                              </code>{" "}
                              is sensed.
                            </p>
                          )}
                          {isManual && (
                            <p className="text-xs text-zinc-400">
                              Requires ceremonial milestone confirmation to
                              break the seal.
                            </p>
                          )}
                        </div>
                      </div>

                      {isManual && (
                        <button
                          type="button"
                          disabled={unlockingId === cap.memory_id}
                          onClick={() => handleCeremonialUnlock(cap.memory_id)}
                          className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-ambervault-400 to-ambervault-500 px-4 py-2 text-xs font-semibold text-obsidian-950 shadow-md transition hover:brightness-110 disabled:opacity-50"
                        >
                          <KeyRound className="h-3.5 w-3.5" />
                          {unlockingId === cap.memory_id
                            ? "Breaking Ceremonial Seal…"
                            : "Trigger Ceremonial Unlock"}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Unlocked Memories */}
          <div>
            <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Unlocked Memories ({unlockedMemories.length})
            </h3>
            <div className="mt-3 space-y-3">
              {unlockedMemories.map((mem) => (
                <button
                  key={mem.memory_id}
                  type="button"
                  onClick={() => {
                    onSelectMemory?.(mem);
                    onClose();
                  }}
                  className={`flex w-full items-center gap-3.5 rounded-xl border p-3 text-left transition ${
                    justUnlockedId === mem.memory_id
                      ? "border-ambervault-400 bg-ambervault-400/15"
                      : "border-white/10 bg-obsidian-800/80 hover:border-ambervault-400/40"
                  }`}
                >
                  {mem.photo_url && (
                    <img
                      src={mem.photo_url}
                      alt={mem.title || "Memory"}
                      className="h-14 w-16 shrink-0 rounded object-cover"
                    />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate font-serif text-sm text-[#FAF6EE]">
                        {mem.title}
                      </span>
                      {mem.milestone_lock.is_manually_unlocked && (
                        <span className="inline-flex items-center gap-1 rounded bg-ambervault-400/20 px-1.5 py-0.5 text-[10px] text-ambervault-300">
                          <Sparkles className="h-2.5 w-2.5" />
                          Unsealed
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 flex items-center gap-1 text-xs text-ambervault-300/90">
                      <MapPin className="h-3 w-3 shrink-0" />
                      <span className="truncate">{mem.place?.name}</span>
                      <span className="text-zinc-500">• {mem.captured_date}</span>
                    </p>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
