"use client";

import React, { useRef, useState } from "react";
import {
  Camera,
  Clock,
  HeartHandshake,
  Lock,
  MapPin,
  Mic,
  Sparkles,
  Square,
  Unlock,
} from "lucide-react";
import { ingestMultimodalMemory } from "@/lib/api";
import { LockType, MilestoneLock } from "@/lib/types";
import { Wav24kRecorder } from "@/lib/wavEncoder";

interface Props {
  vaultId: string;
  onMemoryCreated: () => void;
}

const SOFT_INTENT_OPTIONS = [
  { value: "feeling_lost", label: "When Feeling Completely Lost / Failing Exams" },
  { value: "graduating", label: "Upon University Graduation" },
  { value: "heartbreak", label: "Going Through Heartbreak" },
  { value: "career_doubt", label: "Facing Career Doubt or Burnout" },
  { value: "parenting", label: "Welcoming First Child" },
];

export default function ConversationalIngestCard({
  vaultId,
  onMemoryCreated,
}: Props) {
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);
  const [voiceBlob, setVoiceBlob] = useState<Blob | null>(null);
  const [recording, setRecording] = useState(false);
  const [bars, setBars] = useState<number[]>(new Array(16).fill(0.08));

  const [textReflection, setTextReflection] = useState("");
  const [locationHint, setLocationHint] = useState("");
  const [capturedDate, setCapturedDate] = useState("");

  const [lockType, setLockType] = useState<LockType>("NONE");
  const [unlockAge, setUnlockAge] = useState<number>(25);
  const [milestoneLabel, setMilestoneLabel] = useState(
    "Open on your Wedding Day"
  );
  const [softIntentTag, setSoftIntentTag] = useState("feeling_lost");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedPreview, setSavedPreview] = useState<{
    title: string;
    placeName: string;
    lat: number;
    lng: number;
    lesson: string;
    photoUrl: string;
    values: string[];
  } | null>(null);

  const recorderRef = useRef<Wav24kRecorder | null>(null);

  const handlePhotoSelect = (file: File | undefined) => {
    if (!file) return;
    setPhotoFile(file);
    setPhotoPreview(URL.createObjectURL(file));
    setSavedPreview(null);
  };

  const toggleVoiceMemo = async () => {
    setError(null);
    if (recording && recorderRef.current) {
      const wav = await recorderRef.current.stop();
      recorderRef.current = null;
      setRecording(false);
      setVoiceBlob(wav);
      return;
    }
    try {
      const rec = new Wav24kRecorder();
      recorderRef.current = rec;
      await rec.start((b) => setBars(b.slice(0, 16)));
      setRecording(true);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Microphone unavailable — type your verbatim reflection below instead."
      );
    }
  };

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!photoFile) {
      setError("Please select a photograph to anchor this memory.");
      return;
    }
    if (!voiceBlob && !textReflection.trim()) {
      setError("Please record a spoken reflection or write your story.");
      return;
    }

    setSubmitting(true);
    setError(null);

    try {
      const lockPayload: MilestoneLock = {
        lock_type: lockType,
        unlock_age: lockType === "HARD_AGE" ? unlockAge : null,
        milestone_label:
          lockType === "HARD_MANUAL"
            ? milestoneLabel
            : lockType === "HARD_AGE"
            ? `Open at Age ${unlockAge}`
            : lockType === "SOFT_INTENT"
            ? `When ${softIntentTag.replace("_", " ")}`
            : null,
        soft_intent_tag: lockType === "SOFT_INTENT" ? softIntentTag : null,
        topic_hint: null,
        is_manually_unlocked: false,
      };

      const fd = new FormData();
      fd.append("photo", photoFile);
      if (voiceBlob) {
        fd.append("voice_memo", voiceBlob, "reflection_24khz.wav");
      }
      if (textReflection.trim()) {
        fd.append("text_reflection", textReflection.trim());
      }
      if (locationHint.trim()) {
        fd.append("location_hint", locationHint.trim());
      }
      if (capturedDate.trim()) {
        fd.append("captured_date_override", capturedDate.trim());
      }
      fd.append("milestone_lock_json", JSON.stringify(lockPayload));

      const response = await ingestMultimodalMemory(vaultId, fd);
      const mem = response.memory as {
        moment: { title: string };
        place: { name: string; lat: number; lng: number };
        mindset: { core_life_lesson: string; core_values: string[] };
      };

      setSavedPreview({
        title: mem.moment.title,
        placeName: mem.place.name,
        lat: mem.place.lat,
        lng: mem.place.lng,
        lesson: mem.mindset.core_life_lesson,
        photoUrl: response.photo_url,
        values: mem.mindset.core_values || [],
      });

      setVoiceBlob(null);
      setTextReflection("");
      onMemoryCreated();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to ingest memory."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="rounded-2xl border border-ambervault-400/20 bg-obsidian-800/90 p-6 shadow-heirloom">
      <div className="border-b border-white/10 pb-4">
        <div className="inline-flex items-center gap-2 rounded-full border border-ambervault-400/30 bg-ambervault-400/10 px-3 py-1 text-xs font-medium text-ambervault-300">
          <Camera className="h-3.5 w-3.5" />
          STEP 2 • MULTIMODAL MEMORY & TIME-CAPSULE INGESTION
        </div>
        <h2 className="mt-2 font-serif text-2xl text-[#FAF6EE]">
          Preserve a Place, Moment & Spoken Reflection
        </h2>
        <p className="mt-1 text-sm text-zinc-400">
          Extracts EXIF or Singapore-biased Places coordinates, verbatim
          Singlish cadence, and 768-dim vector embeddings in one pass.
        </p>
      </div>

      <form onSubmit={handleIngest} className="mt-6 grid gap-6 lg:grid-cols-12">
        {/* Photo Polaroid Dropzone */}
        <div className="lg:col-span-5">
          <label className="group flex min-h-[280px] cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-ambervault-400/30 bg-obsidian-900/70 p-4 text-center transition hover:border-ambervault-400">
            {photoPreview ? (
              <div className="w-full rounded-sm bg-polaroid p-3 text-polaroid-ink shadow-polaroid">
                <img
                  src={photoPreview}
                  alt="Preview"
                  className="h-48 w-full rounded-sm object-cover"
                />
                <p className="mt-2 font-serif text-xs italic text-zinc-700">
                  {photoFile?.name} • Click to replace
                </p>
              </div>
            ) : (
              <div className="space-y-2 py-8">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-ambervault-400/15 text-ambervault-300">
                  <Camera className="h-6 w-6" />
                </div>
                <p className="font-serif text-base text-[#FAF6EE]">
                  Drop Heirloom Photograph
                </p>
                <p className="text-xs text-zinc-400">
                  EXIF GPS parsed automatically • Stripped WhatsApp/IG photos
                  grounded via Singapore Places Search
                </p>
              </div>
            )}
            <input
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => handlePhotoSelect(e.target.files?.[0])}
            />
          </label>

          <div className="mt-3 grid grid-cols-2 gap-3">
            <input
              type="text"
              value={locationHint}
              onChange={(e) => setLocationHint(e.target.value)}
              placeholder="Place hint (e.g. Tiong Bahru)"
              className="rounded-lg border border-white/10 bg-obsidian-900 px-3 py-2 text-xs text-white placeholder:text-zinc-500 focus:border-ambervault-400 focus:outline-none"
            />
            <input
              type="date"
              value={capturedDate}
              onChange={(e) => setCapturedDate(e.target.value)}
              className="rounded-lg border border-white/10 bg-obsidian-900 px-3 py-2 text-xs text-white focus:border-ambervault-400 focus:outline-none"
            />
          </div>
        </div>

        {/* Voice Memo + Time-Capsule Controls */}
        <div className="space-y-4 lg:col-span-7">
          <div className="rounded-xl border border-white/10 bg-obsidian-900/80 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-ambervault-400">
                Spoken or Written Life Reflection
              </span>
              <button
                type="button"
                onClick={toggleVoiceMemo}
                className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                  recording
                    ? "bg-rose-600 text-white"
                    : "bg-ambervault-400 text-obsidian-950 hover:bg-ambervault-300"
                }`}
              >
                {recording ? (
                  <>
                    <Square className="h-3.5 w-3.5 fill-current" />
                    Stop Voice Note
                  </>
                ) : (
                  <>
                    <Mic className="h-3.5 w-3.5" />
                    {voiceBlob ? "Re-record Voice Note" : "Record Voice Reflection"}
                  </>
                )}
              </button>
            </div>

            {recording && (
              <div className="mt-3 flex h-8 items-center gap-1 rounded-lg bg-obsidian-950 px-3">
                {bars.map((v, i) => (
                  <span
                    key={i}
                    className="w-1.5 rounded-full bg-ambervault-400"
                    style={{ height: `${Math.max(18, Math.round(v * 100))}%` }}
                  />
                ))}
              </div>
            )}

            {voiceBlob && !recording && (
              <p className="mt-2 text-xs text-emerald-400">
                ✓ 24 kHz WAV reflection captured ({(voiceBlob.size / 1024).toFixed(0)} KB)
              </p>
            )}

            <textarea
              rows={3}
              value={textReflection}
              onChange={(e) => setTextReflection(e.target.value)}
              placeholder="Or speak/write naturally here: “Honestly... sitting at Tiong Bahru Market eating warm chwee kueh with Ah Ma lah...”"
              className="mt-3 w-full rounded-lg border border-white/10 bg-obsidian-950/90 p-3 text-sm text-zinc-200 placeholder:text-zinc-500 focus:border-ambervault-400 focus:outline-none"
            />
          </div>

          {/* Time-Capsule Lock Selector */}
          <div className="rounded-xl border border-white/10 bg-obsidian-900/80 p-4">
            <span className="text-xs font-semibold uppercase tracking-wider text-ambervault-400">
              Time-Capsule Milestone Gatekeeper
            </span>
            <div className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                { id: "NONE", label: "Unlocked", icon: Unlock },
                { id: "HARD_AGE", label: "Age Lock", icon: Clock },
                { id: "HARD_MANUAL", label: "Ceremony Lock", icon: Lock },
                { id: "SOFT_INTENT", label: "Emotional Intent", icon: HeartHandshake },
              ].map((opt) => {
                const Icon = opt.icon;
                const active = lockType === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setLockType(opt.id as LockType)}
                    className={`flex flex-col items-center gap-1 rounded-lg border p-2.5 text-xs font-medium transition ${
                      active
                        ? "border-ambervault-400 bg-ambervault-400/15 text-ambervault-300"
                        : "border-white/10 bg-obsidian-950/60 text-zinc-400 hover:border-white/25"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {opt.label}
                  </button>
                );
              })}
            </div>

            {lockType === "HARD_AGE" && (
              <div className="mt-3 flex items-center gap-3">
                <span className="text-xs text-zinc-300">Unlock at Age:</span>
                <input
                  type="number"
                  min={1}
                  max={80}
                  value={unlockAge}
                  onChange={(e) => setUnlockAge(Number(e.target.value))}
                  className="w-20 rounded-lg border border-white/15 bg-obsidian-950 px-3 py-1.5 text-xs text-ambervault-300"
                />
              </div>
            )}

            {lockType === "HARD_MANUAL" && (
              <div className="mt-3">
                <input
                  type="text"
                  value={milestoneLabel}
                  onChange={(e) => setMilestoneLabel(e.target.value)}
                  placeholder="e.g., Open on your Wedding Day"
                  className="w-full rounded-lg border border-white/15 bg-obsidian-950 px-3 py-2 text-xs text-ambervault-300"
                />
              </div>
            )}

            {lockType === "SOFT_INTENT" && (
              <div className="mt-3">
                <select
                  value={softIntentTag}
                  onChange={(e) => setSoftIntentTag(e.target.value)}
                  className="w-full rounded-lg border border-white/15 bg-obsidian-950 px-3 py-2 text-xs text-ambervault-300"
                >
                  {SOFT_INTENT_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-ambervault-400 to-ambervault-500 px-5 py-2.5 text-sm font-semibold text-obsidian-950 shadow-lg transition hover:brightness-110 disabled:opacity-40"
            >
              <Sparkles className="h-4 w-4" />
              {submitting
                ? "Extracting Place, Moment & Vector Indexing…"
                : "Seal Artifact into Legacy Vault"}
            </button>
          </div>
        </div>
      </form>

      {/* Extracted Memory Confirmation */}
      {savedPreview && (
        <div className="mt-6 flex flex-col gap-4 rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4 sm:flex-row sm:items-center">
          <img
            src={savedPreview.photoUrl}
            alt={savedPreview.title}
            className="h-24 w-32 rounded-md border border-white/20 object-cover"
          />
          <div className="space-y-1">
            <div className="text-xs font-semibold uppercase tracking-wider text-emerald-300">
              ✓ Indexed Atomic MemoryNode (768-dim)
            </div>
            <h3 className="font-serif text-lg text-[#FAF6EE]">
              {savedPreview.title}
            </h3>
            <p className="inline-flex items-center gap-1 text-xs text-ambervault-300">
              <MapPin className="h-3.5 w-3.5" />
              {savedPreview.placeName} ({savedPreview.lat.toFixed(4)},{" "}
              {savedPreview.lng.toFixed(4)})
            </p>
            <p className="text-xs text-zinc-300">{savedPreview.lesson}</p>
          </div>
        </div>
      )}
    </section>
  );
}
