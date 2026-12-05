"use client";

import React, {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowUp, Mic, Square } from "lucide-react";
import { fetchVaultDetail, fetchVaultList } from "@/lib/api";
import { GaplessAudioQueue } from "@/lib/audioQueue";
import { streamGroundedChat } from "@/lib/sseClient";
import { VaultHydratedResponse, VaultProfile } from "@/lib/types";
import { Wav24kRecorder } from "@/lib/wavEncoder";

function isVideoUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  return /\.(mp4|mov|webm|m4v)(\?|$)/i.test(url);
}

function TranslucentVaultCanvas() {
  const searchParams = useSearchParams();
  const requestedVaultId = searchParams.get("vault_id");

  const [vaults, setVaults] = useState<VaultProfile[]>([]);
  const [vaultData, setVaultData] = useState<VaultHydratedResponse | null>(
    null
  );
  const [loading, setLoading] = useState(true);

  // Translucent surfacing memories state (pure imagery/video — supports multiple per memory!)
  const [activeMediaGallery, setActiveMediaGallery] = useState<string[]>([]);
  const [heroIndex, setHeroIndex] = useState(0);

  // Minimal input & voice state
  const [queryInput, setQueryInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [isPlayingAudio, setIsPlayingAudio] = useState(false);
  const [recordingMic, setRecordingMic] = useState(false);
  const [voiceEnergy, setVoiceEnergy] = useState(0);

  const audioQueueRef = useRef<GaplessAudioQueue | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const recorderRef = useRef<Wav24kRecorder | null>(null);

  // Gently cycle through multiple photos/videos of the same memory while voice speaks
  useEffect(() => {
    if (activeMediaGallery.length <= 1) return;
    const timer = window.setInterval(() => {
      setHeroIndex((idx) => (idx + 1) % activeMediaGallery.length);
    }, 4500);
    return () => window.clearInterval(timer);
  }, [activeMediaGallery]);

  useEffect(() => {
    audioQueueRef.current = new GaplessAudioQueue((playing) =>
      setIsPlayingAudio(playing)
    );
    return () => {
      audioQueueRef.current?.stopAll();
      abortRef.current?.abort();
    };
  }, []);

  // Subtle breathing modulation synced to the speaking voice
  useEffect(() => {
    if (!isPlayingAudio || !audioQueueRef.current) {
      setVoiceEnergy(0);
      return;
    }
    let rafId = 0;
    const tick = () => {
      const levels = audioQueueRef.current?.getVisualizerLevels(12) ?? [];
      const avg =
        levels.length > 0
          ? levels.reduce((a, b) => a + b, 0) / levels.length
          : 0;
      setVoiceEnergy(avg);
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [isPlayingAudio]);

  const loadVault = useCallback(
    async (targetId?: string | null) => {
      setLoading(true);
      try {
        const list = await fetchVaultList();
        setVaults(list);
        const chosenId = targetId || list[0]?.vault_id;
        if (chosenId) {
          const detail = await fetchVaultDetail(chosenId);
          setVaultData(detail);
        } else {
          setVaultData(null);
        }
      } catch {
        setVaultData(null);
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    void loadVault(requestedVaultId);
  }, [loadVault, requestedVaultId]);

  // All unlocked photo/video URLs currently stored across this vault
  const ambientVaultPhotos = useMemo(() => {
    if (!vaultData) return [];
    const urls: string[] = [];
    for (const m of vaultData.memories) {
      if (m.is_locked) continue;
      if (m.media_items && m.media_items.length > 0) {
        for (const it of m.media_items) {
          if (it.url) urls.push(it.url);
        }
      } else if (m.photo_url) {
        urls.push(m.photo_url);
      }
    }
    return Array.from(new Set(urls));
  }, [vaultData]);

  const activePool =
    activeMediaGallery.length > 0 ? activeMediaGallery : ambientVaultPhotos;
  const activeHeroPhoto =
    activePool.length > 0 ? activePool[heroIndex % activePool.length] : null;
  const primaryPhotoUrl = activeMediaGallery.length > 0 ? activeHeroPhoto : null;

  // Remaining photos/videos from the same memory (plus ambient) drifting gently around the periphery
  const peripheralPhotos = useMemo(() => {
    const combined = Array.from(
      new Set([...activeMediaGallery, ...ambientVaultPhotos])
    );
    return combined.filter((u) => u && u !== activeHeroPhoto).slice(0, 4);
  }, [activeMediaGallery, ambientVaultPhotos, activeHeroPhoto]);

  const executeQuery = async (opts: { text?: string; audioBlob?: Blob }) => {
    if (!vaultData) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    audioQueueRef.current?.stopAll();
    audioQueueRef.current?.unlock();
    setIsStreaming(true);

    try {
      await streamGroundedChat(
        vaultData.vault.vault_id,
        {
          queryText: opts.text,
          queryAudioBlob: opts.audioBlob,
          signal: controller.signal,
        },
        {
          onUISync: (payload) => {
            const citedItems = (payload.cited_memory?.media_items || [])
              .map((it) => it.url)
              .filter(Boolean);
            const fallbackSingle = payload.cited_memory?.photo_url
              ? [payload.cited_memory.photo_url]
              : [];
            const related = (payload.related_photo_urls || []).filter(Boolean);
            const gallery = Array.from(
              new Set(
                citedItems.length > 0
                  ? citedItems
                  : fallbackSingle.length > 0
                  ? fallbackSingle
                  : related
              )
            );
            if (gallery.length > 0) {
              setActiveMediaGallery(gallery);
              setHeroIndex(0);
            }
          },
          onAudioChunk: (chunk) => {
            audioQueueRef.current?.enqueueBase64Chunk(chunk.audio_base64);
          },
        }
      );
    } catch {
      // Silently ignore aborted streams
    } finally {
      setIsStreaming(false);
    }
  };

  const handleTextSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!queryInput.trim() || isStreaming || !vaultData) return;
    const text = queryInput.trim();
    setQueryInput("");
    void executeQuery({ text });
  };

  const handleMicToggle = async () => {
    if (!vaultData || isStreaming) return;
    if (recordingMic && recorderRef.current) {
      const wavBlob = await recorderRef.current.stop();
      recorderRef.current = null;
      setRecordingMic(false);
      void executeQuery({ audioBlob: wavBlob });
      return;
    }
    try {
      audioQueueRef.current?.stopAll();
      const rec = new Wav24kRecorder();
      recorderRef.current = rec;
      await rec.start();
      setRecordingMic(true);
    } catch {
      // Ignore if mic unavailable
    }
  };

  const peripheralPositions = [
    "left-[6%] top-[12%] w-48 sm:w-64 -rotate-3 animate-memory-float",
    "right-[6%] top-[14%] w-44 sm:w-60 rotate-3 animate-memory-float-alt",
    "left-[9%] bottom-[20%] w-44 sm:w-56 rotate-2 animate-memory-float-alt",
    "right-[8%] bottom-[22%] w-48 sm:w-64 -rotate-2 animate-memory-float",
  ];

  return (
    <div className="relative flex h-screen w-screen flex-col overflow-hidden bg-paper-100 text-ink-900">
      {/* Ambient Dreamy Color Wash Derived From Active Memory Photo or Video */}
      {activeHeroPhoto && (
        <div
          className="pointer-events-none fixed inset-0 z-0 transition-opacity duration-1000"
          style={{ opacity: isPlayingAudio ? 0.32 + voiceEnergy * 0.14 : 0.18 }}
        >
          {isVideoUrl(activeHeroPhoto) ? (
            <video
              key={`bg-${activeHeroPhoto}`}
              src={activeHeroPhoto}
              autoPlay
              loop
              muted
              playsInline
              aria-hidden="true"
              className="h-full w-full scale-110 object-cover blur-3xl saturate-125"
            />
          ) : (
            <img
              src={activeHeroPhoto}
              alt=""
              aria-hidden="true"
              className="h-full w-full scale-110 object-cover blur-3xl saturate-125"
            />
          )}
          <div className="absolute inset-0 bg-paper-100/55" />
        </div>
      )}

      {/* Whisper-Quiet Floating Navigation */}
      <header className="relative z-20 flex items-center justify-between px-6 py-5">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 rounded-full bg-paper-50/45 px-3.5 py-1.5 text-xs font-medium text-ink-700 backdrop-blur-md transition hover:bg-paper-50/75"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Memories
        </Link>

        {vaults.length > 1 && vaultData && (
          <select
            value={vaultData.vault.vault_id}
            onChange={(e) => {
              setActiveMediaGallery([]);
              setHeroIndex(0);
              void loadVault(e.target.value);
            }}
            className="rounded-full bg-paper-50/45 px-3.5 py-1.5 text-xs text-ink-700 backdrop-blur-md focus:outline-none"
          >
            {vaults.map((v) => (
              <option key={v.vault_id} value={v.vault_id}>
                {v.creator_name}
              </option>
            ))}
          </select>
        )}
      </header>

      {/* Main Translucent Memory Field (Occupies Most of the Page — Zero Opaque Text or Map) */}
      <main className="relative z-10 flex flex-1 items-center justify-center overflow-hidden px-6 pb-28">
        {loading ? null : !vaultData || !activeHeroPhoto ? (
          <div className="flex flex-col items-center justify-center text-center">
            <div className="h-44 w-44 rounded-full bg-gradient-to-br from-paper-200/80 to-paper-50/30 blur-2xl" />
            {!vaultData && (
              <Link
                href="/creator"
                className="mt-4 rounded-full bg-paper-50/60 px-4 py-2 text-xs text-ink-500 backdrop-blur-md transition hover:text-ink-900"
              >
                Create your first memory in Creator Mode
              </Link>
            )}
          </div>
        ) : (
          <div className="relative flex h-full w-full max-w-6xl items-center justify-center">
            {/* Peripheral Translucent Drifting Memories */}
            {peripheralPhotos.map((photoUrl, idx) => (
              <div
                key={`${photoUrl}-${idx}`}
                className={`pointer-events-none absolute overflow-hidden rounded-3xl transition-all duration-1000 ${
                  peripheralPositions[idx % peripheralPositions.length]
                }`}
                style={{
                  opacity: isPlayingAudio ? 0.34 : 0.45,
                }}
              >
                {isVideoUrl(photoUrl) ? (
                  <video
                    src={photoUrl}
                    autoPlay
                    loop
                    muted
                    playsInline
                    className="memory-feather-mask h-36 w-full object-cover sm:h-44"
                  />
                ) : (
                  <img
                    src={photoUrl}
                    alt=""
                    className="memory-feather-mask h-36 w-full object-cover sm:h-44"
                  />
                )}
              </div>
            ))}

            {/* Primary Surfacing Memory Photo or Video — Translucent & Softly Breathing With Voice */}
            <div
              className="relative z-10 flex max-h-[68vh] w-full max-w-3xl items-center justify-center transition-all duration-1000"
              style={{
                transform: `scale(${(1 + voiceEnergy * 0.045).toFixed(4)})`,
                opacity: isPlayingAudio
                  ? 0.92
                  : primaryPhotoUrl
                  ? 0.84
                  : 0.62,
              }}
            >
              {isVideoUrl(activeHeroPhoto) ? (
                <video
                  key={activeHeroPhoto}
                  src={activeHeroPhoto}
                  autoPlay
                  loop
                  muted
                  playsInline
                  className="memory-feather-mask max-h-[64vh] w-auto max-w-full rounded-[2.5rem] object-contain transition-opacity duration-1000"
                />
              ) : (
                <img
                  key={activeHeroPhoto}
                  src={activeHeroPhoto}
                  alt="Surfacing memory"
                  className="memory-feather-mask max-h-[64vh] w-auto max-w-full rounded-[2.5rem] object-contain transition-opacity duration-1000"
                />
              )}
            </div>
          </div>
        )}
      </main>

      {/* Bottom Floating Frosted Bar — ONLY Text Box + Mic */}
      <div className="pointer-events-none fixed inset-x-0 bottom-7 z-30 flex justify-center px-5">
        <form
          onSubmit={handleTextSubmit}
          className="pointer-events-auto flex w-full max-w-xl items-center gap-2 rounded-full border border-ink-900/10 bg-paper-50/55 p-2 pl-5 shadow-soft backdrop-blur-xl transition focus-within:border-ink-900/25 focus-within:bg-paper-50/75"
        >
          <input
            type="text"
            value={queryInput}
            onChange={(e) => setQueryInput(e.target.value)}
            disabled={!vaultData || isStreaming}
            placeholder={
              recordingMic
                ? "Listening…"
                : isStreaming
                ? "Recalling…"
                : "Ask about a memory…"
            }
            className="min-w-0 flex-1 bg-transparent text-sm text-ink-900 placeholder:text-ink-400 focus:outline-none disabled:opacity-50"
          />

          {queryInput.trim().length > 0 && (
            <button
              type="submit"
              disabled={isStreaming || !vaultData}
              aria-label="Send"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-ink-900/85 text-paper-50 transition hover:bg-ink-900 disabled:opacity-40"
            >
              <ArrowUp className="h-4 w-4" />
            </button>
          )}

          <button
            type="button"
            onClick={() => void handleMicToggle()}
            disabled={!vaultData || isStreaming}
            aria-label={recordingMic ? "Stop recording" : "Speak"}
            className={`relative flex h-10 w-10 shrink-0 items-center justify-center rounded-full transition ${
              recordingMic
                ? "bg-rose-600/90 text-white"
                : isPlayingAudio
                ? "bg-bronze-400/25 text-bronze-600"
                : "bg-ink-900/10 text-ink-900 hover:bg-ink-900/15"
            } disabled:opacity-35`}
          >
            {(recordingMic || isPlayingAudio) && (
              <span className="absolute inset-0 animate-ping rounded-full bg-current opacity-20" />
            )}
            {recordingMic ? (
              <Square className="h-3.5 w-3.5 fill-current" />
            ) : (
              <Mic className="h-4 w-4" />
            )}
          </button>
        </form>
      </div>
    </div>
  );
}

export default function VaultPage() {
  return (
    <Suspense fallback={<div className="h-screen w-screen bg-paper-100" />}>
      <TranslucentVaultCanvas />
    </Suspense>
  );
}
