"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  ImagePlus,
  Lock,
  MapPin,
  Mic,
  Square,
  X,
} from "lucide-react";
import LiveCreatorStudio from "@/components/LiveCreatorStudio";
import {
  createVault,
  enrollConsentLockedVoice,
  fetchVaultDetail,
  fetchVaultList,
  ingestMultimodalMemory,
  REQUIRED_CONSENT_SCRIPT,
} from "@/lib/api";
import { VaultHydratedResponse, VaultProfile } from "@/lib/types";
import { Wav24kRecorder } from "@/lib/wavEncoder";

export default function CreatorPage() {
  const [vaults, setVaults] = useState<VaultProfile[]>([]);
  const [activeVault, setActiveVault] = useState<VaultHydratedResponse | null>(
    null
  );
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Minimal new-vault creation state (for everyone I know — just creator's name)
  const [creatorName, setCreatorName] = useState("");
  const [creating, setCreating] = useState(false);

  // Mode A view toggle: Quick direct add vs. Gemini Live voice interview
  const [creatorTab, setCreatorTab] = useState<"quick" | "live">("quick");

  // Quick Direct Add state
  const [quickFiles, setQuickFiles] = useState<
    { file: File; previewUrl: string; isVideo: boolean }[]
  >([]);
  const [quickReflection, setQuickReflection] = useState("");
  const [quickLocation, setQuickLocation] = useState("");
  const [quickDate, setQuickDate] = useState("");
  const [quickVoiceBlob, setQuickVoiceBlob] = useState<Blob | null>(null);
  const [quickRecording, setQuickRecording] = useState(false);
  const [quickSaving, setQuickSaving] = useState(false);
  const [quickError, setQuickError] = useState<string | null>(null);
  const quickFileRef = useRef<HTMLInputElement | null>(null);
  const quickRecorderRef = useRef<Wav24kRecorder | null>(null);

  // Optional minimal Voice Consent sheet
  const [consentOpen, setConsentOpen] = useState(false);
  const [sourceBlob, setSourceBlob] = useState<Blob | null>(null);
  const [consentBlob, setConsentBlob] = useState<Blob | null>(null);
  const [recSlot, setRecSlot] = useState<"source" | "consent" | null>(null);
  const [enrolling, setEnrolling] = useState(false);
  const [consentError, setConsentError] = useState<string | null>(null);
  const recorderRef = useRef<Wav24kRecorder | null>(null);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const list = await fetchVaultList();
      setVaults(list);
      if (list.length > 0) {
        const detail = await fetchVaultDetail(list[0].vault_id);
        setActiveVault(detail);
      }
    } catch {
      setLoadError(
        "Could not reach the backend on http://localhost:8000. Make sure uvicorn is running."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  const refreshActiveVault = useCallback(async (vaultId: string) => {
    const detail = await fetchVaultDetail(vaultId);
    setActiveVault(detail);
  }, []);

  const handleCreateVault = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!creatorName.trim()) return;
    setCreating(true);
    try {
      const created = await createVault({
        creator_name: creatorName.trim(),
        recipient_name: "everyone I know",
      });
      setActiveVault(created);
      setVaults((prev) => [created.vault, ...prev]);
    } finally {
      setCreating(false);
    }
  };

  const handleAddQuickFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const added = Array.from(fileList).map((file) => ({
      file,
      previewUrl: URL.createObjectURL(file),
      isVideo:
        file.type.startsWith("video/") ||
        /\.(mp4|mov|webm|m4v)$/i.test(file.name),
    }));
    setQuickFiles((prev) => [...prev, ...added]);
  };

  const handleRemoveQuickFile = (idx: number) => {
    setQuickFiles((prev) => {
      const target = prev[idx];
      if (target) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((_, i) => i !== idx);
    });
  };

  const toggleQuickVoice = async () => {
    setQuickError(null);
    if (quickRecording && quickRecorderRef.current) {
      const wav = await quickRecorderRef.current.stop();
      quickRecorderRef.current = null;
      setQuickRecording(false);
      setQuickVoiceBlob(wav);
      return;
    }
    try {
      const rec = new Wav24kRecorder();
      quickRecorderRef.current = rec;
      await rec.start();
      setQuickRecording(true);
    } catch (err) {
      setQuickError(
        err instanceof Error ? err.message : "Microphone access denied."
      );
    }
  };

  const handleQuickSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeVault) return;
    if (
      quickFiles.length === 0 &&
      !quickReflection.trim() &&
      !quickVoiceBlob
    ) {
      setQuickError("Add at least one photo/video or a short note.");
      return;
    }
    setQuickSaving(true);
    setQuickError(null);
    try {
      const fd = new FormData();
      for (const item of quickFiles) {
        fd.append("files", item.file, item.file.name);
      }
      if (quickVoiceBlob) {
        fd.append("voice_memo", quickVoiceBlob, "quick_memo_24khz.wav");
      }
      if (quickReflection.trim()) {
        fd.append("text_reflection", quickReflection.trim());
      }
      if (quickLocation.trim()) {
        fd.append("location_hint", quickLocation.trim());
      }
      if (quickDate.trim()) {
        fd.append("captured_date_override", quickDate.trim());
      }
      await ingestMultimodalMemory(activeVault.vault.vault_id, fd);
      quickFiles.forEach((f) => URL.revokeObjectURL(f.previewUrl));
      setQuickFiles([]);
      setQuickReflection("");
      setQuickLocation("");
      setQuickDate("");
      setQuickVoiceBlob(null);
      await refreshActiveVault(activeVault.vault.vault_id);
    } catch (err) {
      setQuickError(
        err instanceof Error ? err.message : "Could not save memory."
      );
    } finally {
      setQuickSaving(false);
    }
  };

  const toggleConsentRecord = async (slot: "source" | "consent") => {
    setConsentError(null);
    if (recSlot === slot && recorderRef.current) {
      const wav = await recorderRef.current.stop();
      recorderRef.current = null;
      setRecSlot(null);
      if (slot === "source") setSourceBlob(wav);
      else setConsentBlob(wav);
      return;
    }
    try {
      const rec = new Wav24kRecorder();
      recorderRef.current = rec;
      await rec.start();
      setRecSlot(slot);
    } catch (err) {
      setConsentError(
        err instanceof Error ? err.message : "Microphone permission denied."
      );
    }
  };

  const handleEnrollVoice = async () => {
    const hasCapturedSource = Boolean(
      activeVault?.vault.voice_profile.source_audio_uri
    );
    if (!activeVault || !consentBlob || (!sourceBlob && !hasCapturedSource)) {
      return;
    }
    setEnrolling(true);
    setConsentError(null);
    try {
      await enrollConsentLockedVoice(
        activeVault.vault.vault_id,
        sourceBlob,
        consentBlob
      );
      await refreshActiveVault(activeVault.vault.vault_id);
      setConsentOpen(false);
    } catch (err) {
      setConsentError(
        err instanceof Error ? err.message : "Voice verification failed."
      );
    } finally {
      setEnrolling(false);
    }
  };

  return (
    <div className="min-h-screen bg-paper-100 text-ink-900">
      {/* Minimal Top Bar */}
      <header className="mx-auto flex max-w-4xl items-center justify-between px-6 py-6">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-ink-500 transition hover:text-ink-900"
        >
          <ArrowLeft className="h-4 w-4" />
          Memories
        </Link>

        {activeVault && (
          <div className="flex items-center gap-5 text-sm">
            <button
              type="button"
              onClick={() => setConsentOpen(true)}
              className={`inline-flex items-center gap-1.5 transition ${
                activeVault.vault.voice_profile.status === "CONSENT_LOCKED"
                  ? "text-ink-500 hover:text-ink-900"
                  : "rounded-full border border-bronze-400/40 bg-paper-50 px-3 py-1 text-xs font-medium text-ink-900 hover:border-bronze-500"
              }`}
            >
              {activeVault.vault.voice_profile.status === "CONSENT_LOCKED" ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                  Voice cloned
                </>
              ) : (
                <>
                  <span className="h-1.5 w-1.5 rounded-full bg-bronze-500" />
                  Clone your voice
                </>
              )}
            </button>
            <Link
              href={`/vault?vault_id=${encodeURIComponent(
                activeVault.vault.vault_id
              )}`}
              className="text-ink-500 transition hover:text-ink-900"
            >
              Vault
            </Link>
          </div>
        )}
      </header>

      <main className="mx-auto max-w-4xl px-6 pb-24 pt-4">
        {loading ? (
          <div className="py-24 text-center text-sm text-ink-400">Loading…</div>
        ) : loadError ? (
          <div className="mx-auto mt-16 max-w-md rounded-2xl border border-paper-300 bg-paper-50 p-6 text-center shadow-soft">
            <p className="text-sm text-ink-700">{loadError}</p>
            <button
              type="button"
              onClick={() => void loadInitial()}
              className="mt-4 rounded-full bg-ink-900 px-5 py-2 text-xs font-medium text-paper-50"
            >
              Retry
            </button>
          </div>
        ) : !activeVault ? (
          /* Clean Empty State: Just Your Name — For Everyone You Know */
          <div className="mx-auto mt-16 max-w-sm rounded-2xl border border-paper-300 bg-paper-50 p-8 shadow-soft">
            <h1 className="font-serif text-3xl text-ink-900">
              Start your vault
            </h1>
            <p className="mt-2 text-sm text-ink-500">
              Preserve your memories for everyone you know.
            </p>

            <form onSubmit={handleCreateVault} className="mt-6 space-y-4">
              <div>
                <label className="block text-xs font-medium text-ink-500">
                  Your name
                </label>
                <input
                  type="text"
                  required
                  autoFocus
                  value={creatorName}
                  onChange={(e) => setCreatorName(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-paper-300 bg-paper-100 px-3.5 py-2.5 text-sm text-ink-900 focus:border-ink-900 focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={creating}
                className="mt-2 w-full rounded-xl bg-ink-900 py-3 text-sm font-medium text-paper-50 transition hover:bg-ink-700 disabled:opacity-40"
              >
                {creating ? "Creating…" : "Begin"}
              </button>
            </form>
          </div>
        ) : (
          /* Creator Stage: Quick Direct Add OR Gemini Live Interview */
          <div>
            <div className="text-center">
              <p className="text-xs font-medium uppercase tracking-widest text-ink-400">
                {activeVault.vault.creator_name}
              </p>
              <h1 className="mt-2 font-serif text-4xl font-normal text-ink-900">
                Add a memory
              </h1>

              {/* Minimal 2-option pill toggle */}
              <div className="mt-5 inline-flex rounded-full border border-paper-300 bg-paper-50 p-1 shadow-soft">
                <button
                  type="button"
                  onClick={() => setCreatorTab("quick")}
                  className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
                    creatorTab === "quick"
                      ? "bg-ink-900 text-paper-50"
                      : "text-ink-500 hover:text-ink-900"
                  }`}
                >
                  Quick add
                </button>
                <button
                  type="button"
                  onClick={() => setCreatorTab("live")}
                  className={`rounded-full px-4 py-1.5 text-xs font-medium transition ${
                    creatorTab === "live"
                      ? "bg-ink-900 text-paper-50"
                      : "text-ink-500 hover:text-ink-900"
                  }`}
                >
                  Voice interview
                </button>
              </div>
            </div>

            {creatorTab === "live" ? (
              <LiveCreatorStudio
                vault={activeVault.vault}
                onMemorySaved={() =>
                  void refreshActiveVault(activeVault.vault.vault_id)
                }
              />
            ) : (
              <form
                onSubmit={handleQuickSave}
                className="mx-auto mt-8 max-w-xl space-y-4 rounded-2xl border border-paper-300 bg-paper-50 p-6 shadow-soft"
              >
                {/* Multi-Photo / Multi-Video Dropzone */}
                <div>
                  <button
                    type="button"
                    onClick={() => quickFileRef.current?.click()}
                    className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-paper-300 bg-paper-100 py-7 text-sm text-ink-600 transition hover:border-ink-900/35 hover:text-ink-900"
                  >
                    <ImagePlus className="h-4 w-4 text-ink-400" />
                    {quickFiles.length > 0
                      ? "Add more photos or videos"
                      : "Add photos or videos"}
                  </button>
                  <input
                    ref={quickFileRef}
                    type="file"
                    accept="image/*,video/*"
                    multiple
                    className="hidden"
                    onChange={(e) => {
                      handleAddQuickFiles(e.target.files);
                      e.target.value = "";
                    }}
                  />

                  {quickFiles.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2.5">
                      {quickFiles.map((item, idx) => (
                        <div
                          key={item.previewUrl}
                          className="group relative h-16 w-16 overflow-hidden rounded-xl border border-paper-300"
                        >
                          {item.isVideo ? (
                            <video
                              src={item.previewUrl}
                              muted
                              loop
                              autoPlay
                              playsInline
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <img
                              src={item.previewUrl}
                              alt=""
                              className="h-full w-full object-cover"
                            />
                          )}
                          <button
                            type="button"
                            onClick={() => handleRemoveQuickFile(idx)}
                            className="absolute right-1 top-1 flex h-5 w-5 items-center justify-center rounded-full bg-ink-900/75 text-paper-50 opacity-0 transition group-hover:opacity-100"
                          >
                            <X className="h-3 w-3" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Short reflection + optional 1-tap voice note */}
                <div className="relative">
                  <textarea
                    rows={3}
                    value={quickReflection}
                    onChange={(e) => setQuickReflection(e.target.value)}
                    placeholder="What happened here?"
                    className="w-full rounded-xl border border-paper-300 bg-paper-100 p-3.5 pr-12 text-sm text-ink-900 placeholder:text-ink-400 focus:border-ink-900 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => void toggleQuickVoice()}
                    title={
                      quickRecording
                        ? "Stop voice note"
                        : "Record quick voice note"
                    }
                    className={`absolute bottom-3 right-3 flex h-8 w-8 items-center justify-center rounded-full transition ${
                      quickRecording
                        ? "bg-rose-600 text-white"
                        : quickVoiceBlob
                        ? "bg-emerald-600 text-white"
                        : "bg-paper-200 text-ink-700 hover:bg-ink-900 hover:text-paper-50"
                    }`}
                  >
                    {quickRecording ? (
                      <Square className="h-3 w-3 fill-current" />
                    ) : (
                      <Mic className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>

                {/* Optional Place & Date */}
                <div className="grid grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={quickLocation}
                    onChange={(e) => setQuickLocation(e.target.value)}
                    placeholder="Place (optional)"
                    className="rounded-xl border border-paper-300 bg-paper-100 px-3.5 py-2.5 text-xs text-ink-900 placeholder:text-ink-400 focus:border-ink-900 focus:outline-none"
                  />
                  <input
                    type="date"
                    value={quickDate}
                    onChange={(e) => setQuickDate(e.target.value)}
                    className="rounded-xl border border-paper-300 bg-paper-100 px-3.5 py-2.5 text-xs text-ink-900 focus:border-ink-900 focus:outline-none"
                  />
                </div>

                {quickError && (
                  <p className="text-xs text-rose-600">{quickError}</p>
                )}

                <button
                  type="submit"
                  disabled={quickSaving}
                  className="w-full rounded-xl bg-ink-900 py-3 text-sm font-medium text-paper-50 transition hover:bg-ink-700 disabled:opacity-40"
                >
                  {quickSaving ? "Saving…" : "Save memory"}
                </button>
              </form>
            )}

            {/* Minimal Preserved Memories List (only visible once user has saved at least 1 memory) */}
            {activeVault.memories.length > 0 && (
              <section className="mx-auto mt-16 max-w-2xl border-t border-paper-300 pt-10">
                <h2 className="text-xs font-medium uppercase tracking-widest text-ink-400">
                  Preserved ({activeVault.memories.length})
                </h2>
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  {activeVault.memories.map((m) => (
                    <div
                      key={m.memory_id}
                      className="flex items-center gap-3.5 rounded-2xl border border-paper-300 bg-paper-50 p-3.5 shadow-soft"
                    >
                      {!m.is_locked && m.photo_url ? (
                        m.media_type === "video" ||
                        /\.(mp4|mov|webm|m4v)(\?|$)/i.test(m.photo_url) ? (
                          <video
                            src={m.photo_url}
                            muted
                            loop
                            autoPlay
                            playsInline
                            className="h-14 w-14 shrink-0 rounded-xl object-cover"
                          />
                        ) : (
                          <img
                            src={m.photo_url}
                            alt={m.title || "Memory"}
                            className="h-14 w-14 shrink-0 rounded-xl object-cover"
                          />
                        )
                      ) : (
                        <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl bg-paper-200 text-ink-400">
                          {m.is_locked ? (
                            <Lock className="h-4 w-4" />
                          ) : (
                            <MapPin className="h-4 w-4" />
                          )}
                        </div>
                      )}
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-serif text-base text-ink-900">
                          {m.is_locked
                            ? m.milestone_lock.milestone_label || "Sealed capsule"
                            : m.title}
                        </p>
                        <p className="mt-0.5 truncate text-xs text-ink-500">
                          {m.is_locked
                            ? m.milestone_lock.lock_type
                            : `${m.place?.name || ""} · ${m.captured_date || ""}${
                                m.media_items && m.media_items.length > 1
                                  ? ` · ${m.media_items.length} media`
                                  : ""
                              }`}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* Subtle Vault Switcher only if multiple vaults exist */}
            {vaults.length > 1 && (
              <div className="mt-12 text-center">
                <select
                  value={activeVault.vault.vault_id}
                  onChange={(e) => void refreshActiveVault(e.target.value)}
                  className="rounded-full border border-paper-300 bg-paper-50 px-3.5 py-1.5 text-xs text-ink-500 focus:outline-none"
                >
                  {vaults.map((v) => (
                    <option key={v.vault_id} value={v.vault_id}>
                      {v.creator_name} → {v.recipient_name}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        )}
      </main>

      {/* Minimal Voice Consent Modal (Light Mode, Voice-Only) */}
      {consentOpen && activeVault && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/30 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-2xl border border-paper-300 bg-paper-50 p-6 shadow-card">
            <div className="flex items-center justify-between">
              <h2 className="font-serif text-2xl text-ink-900">
                Voice consent
              </h2>
              <button
                type="button"
                onClick={() => setConsentOpen(false)}
                className="text-ink-400 hover:text-ink-900"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <p className="mt-2 text-xs leading-relaxed text-ink-500">
              Record a brief natural voice sample, then recite the consent
              statement below so Gemini can verify your voice identity.
            </p>

            <div className="mt-5 space-y-4">
              <div className="flex items-center justify-between rounded-xl border border-paper-300 bg-paper-100 p-3.5">
                <div className="text-xs">
                  <p className="font-medium text-ink-900">1. Natural voice</p>
                  <p className="text-ink-500">
                    {sourceBlob
                      ? "Recorded"
                      : activeVault.vault.voice_profile.source_audio_uri
                      ? "Captured from your session"
                      : "Speak for 20–30 seconds"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void toggleConsentRecord("source")}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium ${
                    recSlot === "source"
                      ? "bg-rose-600 text-white"
                      : "bg-ink-900 text-paper-50"
                  }`}
                >
                  {recSlot === "source" ? (
                    <>
                      <Square className="h-3 w-3 fill-current" />
                      Stop
                    </>
                  ) : (
                    <>
                      <Mic className="h-3 w-3" />
                      {sourceBlob ||
                      activeVault.vault.voice_profile.source_audio_uri
                        ? "Redo"
                        : "Record"}
                    </>
                  )}
                </button>
              </div>

              <div className="rounded-xl border border-paper-300 bg-paper-100 p-3.5">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-medium text-ink-900">
                    2. Consent statement
                  </p>
                  <button
                    type="button"
                    onClick={() => void toggleConsentRecord("consent")}
                    className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium ${
                      recSlot === "consent"
                        ? "bg-rose-600 text-white"
                        : "bg-ink-900 text-paper-50"
                    }`}
                  >
                    {recSlot === "consent" ? (
                      <>
                        <Square className="h-3 w-3 fill-current" />
                        Stop
                      </>
                    ) : (
                      <>
                        <Mic className="h-3 w-3" />
                        {consentBlob ? "Redo" : "Recite"}
                      </>
                    )}
                  </button>
                </div>
                <p className="mt-2.5 font-serif text-xs italic leading-relaxed text-ink-700">
                  “{REQUIRED_CONSENT_SCRIPT}”
                </p>
              </div>
            </div>

            {consentError && (
              <p className="mt-4 text-xs text-rose-600">{consentError}</p>
            )}

            <button
              type="button"
              disabled={
                (!sourceBlob &&
                  !activeVault.vault.voice_profile.source_audio_uri) ||
                !consentBlob ||
                enrolling
              }
              onClick={() => void handleEnrollVoice()}
              className="mt-5 w-full rounded-xl bg-ink-900 py-2.5 text-sm font-medium text-paper-50 transition hover:bg-ink-700 disabled:opacity-35"
            >
              {enrolling ? "Verifying & cloning…" : "Verify & clone my voice"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
