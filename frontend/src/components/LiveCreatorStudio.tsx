"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Camera,
  Check,
  ImagePlus,
  MapPin,
  Mic,
  MicOff,
  PhoneOff,
  X,
} from "lucide-react";
import {
  AttachedMediaItem,
  LiveCreatorClient,
  LiveMemorySavedPayload,
} from "@/lib/liveCreatorClient";
import { VaultProfile } from "@/lib/types";

interface Props {
  vault: VaultProfile;
  onMemorySaved: () => void;
}

export default function LiveCreatorStudio({ vault, onMemorySaved }: Props) {
  const [status, setStatus] = useState<
    "disconnected" | "connecting" | "live" | "saving"
  >("disconnected");
  const [muted, setMuted] = useState(false);
  const [userLevel, setUserLevel] = useState(0);
  const [assistantLevel, setAssistantLevel] = useState(0);

  const [lastAssistantLine, setLastAssistantLine] = useState("");
  const [lastUserLine, setLastUserLine] = useState("");

  const [photoPrompt, setPhotoPrompt] = useState<string | null>(null);
  const [attachedMediaList, setAttachedMediaList] = useState<
    AttachedMediaItem[]
  >([]);
  const [uploadingMedia, setUploadingMedia] = useState(false);

  const [recentSaved, setRecentSaved] =
    useState<LiveMemorySavedPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  const clientRef = useRef<LiveCreatorClient | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    return () => {
      clientRef.current?.disconnect();
    };
  }, []);

  const handleToggleSession = async () => {
    setError(null);
    if (status === "live") {
      clientRef.current?.endSession();
      setUserLevel(0);
      setAssistantLevel(0);
      return;
    }
    if (status === "connecting" || status === "saving") {
      clientRef.current?.disconnect();
      clientRef.current = null;
      setStatus("disconnected");
      return;
    }

    setLastAssistantLine("");
    setLastUserLine("");
    setPhotoPrompt(null);
    setAttachedMediaList([]);
    setRecentSaved(null);

    const client = new LiveCreatorClient({
      onStatusChange: (next) => setStatus(next),
      onAudioLevel: (source, lvl) => {
        if (source === "user") setUserLevel(lvl);
        else setAssistantLevel(lvl);
      },
      onTranscript: (role, text) => {
        if (role === "assistant") {
          setLastAssistantLine((prev) => (prev + " " + text).trim().slice(-240));
        } else {
          setLastUserLine((prev) => (prev + " " + text).trim().slice(-180));
        }
      },
      onPhotoRequested: (promptMsg) => {
        setPhotoPrompt(promptMsg);
      },
      onMediaListChange: (items) => {
        setAttachedMediaList(items);
        setPhotoPrompt(null);
        setUploadingMedia(false);
      },
      onMemorySaved: (payload) => {
        setRecentSaved(payload);
        setAttachedMediaList([]);
        setPhotoPrompt(null);
        onMemorySaved();
      },
      onError: (msg) => {
        setError(msg);
      },
    });

    clientRef.current = client;
    try {
      await client.connect(vault.vault_id);
    } catch (err) {
      setStatus("disconnected");
      setError(
        err instanceof Error
          ? err.message
          : "Microphone access is required for Creator Mode."
      );
    }
  };

  const handleMuteToggle = () => {
    const next = !muted;
    setMuted(next);
    clientRef.current?.setMuted(next);
  };

  const handleMediaFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || !clientRef.current) return;
    setUploadingMedia(true);
    setError(null);
    try {
      await clientRef.current.sendMediaFiles(
        vault.vault_id,
        Array.from(fileList)
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not attach media.");
    } finally {
      setUploadingMedia(false);
    }
  };

  const isLive = status === "live";
  const isConnecting = status === "connecting";
  const isSaving = status === "saving";
  const activeEnergy = Math.max(userLevel, assistantLevel);
  const assistantSpeaking = assistantLevel > 0.05;

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col items-center">
      {/* Minimal Breathing Voice Presence Orb */}
      <div className="relative mt-10 flex h-56 w-56 items-center justify-center">
        {/* Outer reactive aura */}
        <div
          className={`absolute rounded-full transition-all duration-150 ${
            isLive
              ? assistantSpeaking
                ? "bg-bronze-400/15"
                : "bg-ink-900/10"
              : "bg-paper-200/70"
          }`}
          style={{
            width: `${164 + Math.round(activeEnergy * 56)}px`,
            height: `${164 + Math.round(activeEnergy * 56)}px`,
          }}
        />

        {/* Inner tactile circle */}
        <button
          type="button"
          onClick={handleToggleSession}
          disabled={isConnecting || isSaving}
          aria-label={isLive ? "End voice session" : "Start voice session"}
          className={`relative z-10 flex h-36 w-36 flex-col items-center justify-center rounded-full border transition-all duration-300 ${
            isLive
              ? assistantSpeaking
                ? "border-bronze-400 bg-paper-50 text-ink-900 shadow-card"
                : "border-ink-900 bg-ink-900 text-paper-50 shadow-card"
              : "border-paper-300 bg-paper-50 text-ink-900 shadow-soft hover:border-ink-900/35 hover:shadow-card"
          }`}
        >
          {isLive ? (
            <PhoneOff className="h-6 w-6" />
          ) : (
            <Mic className="h-6 w-6" />
          )}
          <span className="mt-2 text-xs font-medium tracking-wide">
            {isConnecting
              ? "Connecting…"
              : isSaving
              ? "Preserving…"
              : isLive
              ? assistantSpeaking
                ? "Listening…"
                : "Tap to end"
              : "Start speaking"}
          </span>
        </button>
      </div>

      {/* Subtle status line */}
      <p className="mt-3 text-xs tracking-wide text-ink-400">
        {isSaving
          ? "Saving your memory and grounding location…"
          : isLive
          ? assistantSpeaking
            ? "Gemini Live is speaking"
            : muted
            ? "Microphone muted"
            : "Speak naturally — Gemini will ask follow-up questions"
          : "All inputs are spoken. Tap the circle when you are ready."}
      </p>

      {/* Minimal Secondary Controls (Only shown while live: Mute + Photo) */}
      {isLive && (
        <div className="mt-6 flex items-center gap-3">
          <button
            type="button"
            onClick={handleMuteToggle}
            className={`inline-flex items-center gap-2 rounded-full border px-4 py-2 text-xs font-medium transition ${
              muted
                ? "border-rose-300 bg-rose-50 text-rose-700"
                : "border-paper-300 bg-paper-50 text-ink-700 hover:border-ink-900/30"
            }`}
          >
            {muted ? (
              <MicOff className="h-3.5 w-3.5" />
            ) : (
              <Mic className="h-3.5 w-3.5" />
            )}
            {muted ? "Unmute" : "Mute"}
          </button>

          <button
            type="button"
            disabled={uploadingMedia}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-full border border-paper-300 bg-paper-50 px-4 py-2 text-xs font-medium text-ink-700 transition hover:border-ink-900/30 disabled:opacity-40"
          >
            <Camera className="h-3.5 w-3.5" />
            {uploadingMedia
              ? "Uploading…"
              : attachedMediaList.length > 0
              ? "Add more photos / videos"
              : "Add photos or videos"}
          </button>
        </div>
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*,video/*"
        multiple
        className="hidden"
        onChange={(e) => {
          void handleMediaFiles(e.target.files);
          e.target.value = "";
        }}
      />

      {/* Contextual Media Drop Card (Triggered when Gemini asks for photos/videos) */}
      {isLive && photoPrompt && (
        <div className="mt-8 w-full max-w-md rounded-2xl border border-paper-300 bg-paper-50 p-5 shadow-soft">
          <div className="flex items-start justify-between gap-3">
            <p className="text-sm text-ink-700">{photoPrompt}</p>
            <button
              type="button"
              onClick={() => setPhotoPrompt(null)}
              className="text-ink-400 hover:text-ink-700"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <button
            type="button"
            disabled={uploadingMedia}
            onClick={() => fileInputRef.current?.click()}
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-paper-300 bg-paper-100 py-6 text-sm text-ink-700 transition hover:border-ink-900/35"
          >
            <ImagePlus className="h-4 w-4 text-ink-500" />
            {uploadingMedia
              ? "Sharing with Gemini…"
              : "Choose photos or short videos"}
          </button>
        </div>
      )}

      {/* Attached Multi-Media Strip (Photos & Videos for the Current Memory) */}
      {attachedMediaList.length > 0 && (
        <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
          {attachedMediaList.map((item) => (
            <div
              key={item.uri}
              className="group relative h-16 w-16 overflow-hidden rounded-xl border border-paper-300 bg-paper-50 shadow-soft"
            >
              {item.media_type === "video" ? (
                <video
                  src={item.url}
                  autoPlay
                  loop
                  muted
                  playsInline
                  className="h-full w-full object-cover"
                />
              ) : (
                <img
                  src={item.url}
                  alt="Attached memory"
                  className="h-full w-full object-cover"
                />
              )}
              <button
                type="button"
                aria-label="Remove media"
                onClick={() => clientRef.current?.removeMedia(item.uri)}
                className="absolute right-1 top-1 flex h-5 w-5 items-center justify-center rounded-full bg-ink-900/75 text-paper-50 opacity-0 transition group-hover:opacity-100"
              >
                <X className="h-3 w-3" />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Quiet Live Captions */}
      {(lastAssistantLine || lastUserLine) && (
        <div className="mt-8 w-full space-y-3 text-center">
          {lastAssistantLine && (
            <p className="font-serif text-lg leading-relaxed text-ink-900">
              “{lastAssistantLine}”
            </p>
          )}
          {lastUserLine && (
            <p className="text-xs leading-relaxed text-ink-400">
              You: {lastUserLine}
            </p>
          )}
        </div>
      )}

      {/* Subtle Saved Memory Confirmation */}
      {recentSaved && (
        <div className="mt-8 flex w-full max-w-md items-center gap-4 rounded-2xl border border-paper-300 bg-paper-50 p-4 shadow-soft">
          {recentSaved.photo_url &&
            (recentSaved.media_type === "video" ||
            recentSaved.memory.moment.media_type === "video" ? (
              <video
                src={recentSaved.photo_url}
                autoPlay
                loop
                muted
                playsInline
                className="h-16 w-16 shrink-0 rounded-lg object-cover"
              />
            ) : (
              <img
                src={recentSaved.photo_url}
                alt={recentSaved.memory.moment.title}
                className="h-16 w-16 shrink-0 rounded-lg object-cover"
              />
            ))}
          <div className="min-w-0 flex-1">
            <div className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
              <Check className="h-3.5 w-3.5" />
              Preserved in vault
            </div>
            <h3 className="truncate font-serif text-base text-ink-900">
              {recentSaved.memory.moment.title}
            </h3>
            <p className="mt-0.5 flex items-center gap-1 text-xs text-ink-500">
              <MapPin className="h-3 w-3 shrink-0" />
              <span className="truncate">{recentSaved.memory.place.name}</span>
            </p>
          </div>
        </div>
      )}

      {error && (
        <p className="mt-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {error}
        </p>
      )}
    </div>
  );
}
