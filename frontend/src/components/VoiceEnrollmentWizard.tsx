"use client";

import React, { useRef, useState } from "react";
import {
  CheckCircle2,
  Fingerprint,
  Lock,
  Mic,
  ShieldCheck,
  Sparkles,
  Square,
  Upload,
  Volume2,
} from "lucide-react";
import {
  enrollConsentLockedVoice,
  REQUIRED_CONSENT_SCRIPT,
} from "@/lib/api";
import { VaultProfile, VoiceEnrollmentResult } from "@/lib/types";
import { createDemoVoiceSampleWav, Wav24kRecorder } from "@/lib/wavEncoder";

interface Props {
  vault: VaultProfile;
  onEnrolled: (result: VoiceEnrollmentResult) => void;
}

export default function VoiceEnrollmentWizard({ vault, onEnrolled }: Props) {
  const [sourceBlob, setSourceBlob] = useState<Blob | null>(null);
  const [consentBlob, setConsentBlob] = useState<Blob | null>(null);
  const [recordingSlot, setRecordingSlot] = useState<
    "source" | "consent" | null
  >(null);
  const [liveBars, setLiveBars] = useState<number[]>(new Array(20).fill(0.08));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VoiceEnrollmentResult | null>(null);

  const recorderRef = useRef<Wav24kRecorder | null>(null);

  const startRecording = async (slot: "source" | "consent") => {
    setError(null);
    try {
      const rec = new Wav24kRecorder();
      recorderRef.current = rec;
      await rec.start((bars) => setLiveBars(bars));
      setRecordingSlot(slot);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Microphone access denied. You can upload a WAV file or load the 24kHz demo voice sample."
      );
    }
  };

  const stopRecording = async () => {
    if (!recorderRef.current || !recordingSlot) return;
    const slot = recordingSlot;
    const wavBlob = await recorderRef.current.stop();
    recorderRef.current = null;
    setRecordingSlot(null);
    setLiveBars(new Array(20).fill(0.08));
    if (slot === "source") setSourceBlob(wavBlob);
    else setConsentBlob(wavBlob);
  };

  const handleLoadDemoSamples = () => {
    setError(null);
    setSourceBlob(createDemoVoiceSampleWav(3.2, 168));
    setConsentBlob(createDemoVoiceSampleWav(2.6, 168));
  };

  const handleEnrollSubmit = async () => {
    if (!sourceBlob || !consentBlob) return;
    setSubmitting(true);
    setError(null);
    try {
      const enrolled = await enrollConsentLockedVoice(
        vault.vault_id,
        sourceBlob,
        consentBlob
      );
      setResult(enrolled);
      onEnrolled(enrolled);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Voice consent enrollment failed."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const isLocked =
    result?.status === "CONSENT_LOCKED" ||
    vault.voice_profile.status === "CONSENT_LOCKED";
  const activeStyle = result?.speaking_style ?? vault.speaking_style;
  const activeVoice = result?.voice_profile ?? vault.voice_profile;

  return (
    <section className="rounded-2xl border border-ambervault-400/20 bg-obsidian-800/90 p-6 shadow-heirloom">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-white/10 pb-5">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-ambervault-400/30 bg-ambervault-400/10 px-3 py-1 text-xs font-medium tracking-wide text-ambervault-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            STEP 1 • CRYPTOGRAPHIC & MULTIMODAL VOCAL CONSENT
          </div>
          <h2 className="mt-2 font-serif text-2xl text-[#FAF6EE]">
            Consent-Locked Voice & Speaking Style Enrollment
          </h2>
          <p className="mt-1 text-sm text-zinc-400">
            Gemini 2.5 Flash verifies live speaker match and verbatim consent
            recitation before unlocking acoustic synthesis.
          </p>
        </div>

        <button
          type="button"
          onClick={handleLoadDemoSamples}
          className="rounded-lg border border-ambervault-400/30 bg-obsidian-700 px-3.5 py-2 text-xs font-medium text-ambervault-300 transition hover:bg-ambervault-400/15"
        >
          Load 24kHz Demo Voice Samples
        </button>
      </div>

      {/* Real-time Verification Badges */}
      {isLocked && (
        <div className="mt-5 rounded-xl border border-emerald-500/25 bg-emerald-950/25 p-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/40 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              24kHz PCM Sanitized
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/40 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
              <Fingerprint className="h-3.5 w-3.5" />
              Speaker Identity Matched
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-ambervault-400/40 bg-ambervault-400/15 px-3 py-1 text-xs font-semibold text-ambervault-300">
              <Lock className="h-3.5 w-3.5" />
              {activeVoice.synth_id_watermarked
                ? "SynthID Key Locked"
                : `Consent Locked (${activeVoice.primary_provider})`}
            </span>
            {activeVoice.consent_audio_sha256 && (
              <span className="font-mono text-[11px] text-zinc-400">
                SHA-256: {activeVoice.consent_audio_sha256.slice(0, 16)}…
              </span>
            )}
          </div>

          {activeStyle.lexical_quirks.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                Extracted Speaking Style Quirks:
              </span>
              {activeStyle.lexical_quirks.map((quirk) => (
                <span
                  key={quirk}
                  className="rounded-md border border-ambervault-400/25 bg-obsidian-900/80 px-2.5 py-0.5 text-xs text-ambervault-300"
                >
                  “{quirk}”
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Dual Recording Cards */}
      <div className="mt-6 grid gap-5 lg:grid-cols-2">
        {/* Card 1: Natural Speech Story */}
        <div className="rounded-xl border border-white/10 bg-obsidian-900/80 p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-ambervault-400">
              1. Natural Speech Sample (30–60s)
            </span>
            {sourceBlob && (
              <span className="text-xs text-emerald-400">
                ✓ Ready ({(sourceBlob.size / 1024).toFixed(0)} KB WAV)
              </span>
            )}
          </div>
          <p className="mt-2 text-xs leading-relaxed text-zinc-300">
            Speak warmly as if sending a WhatsApp voice note to{" "}
            <strong className="text-white">{vault.recipient_name}</strong> about
            your favorite evening spot in Singapore — keep your natural breath,
            pauses, and Singlish rhythm.
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-2.5">
            {recordingSlot === "source" ? (
              <button
                type="button"
                onClick={stopRecording}
                className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-rose-500"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                Stop Recording
              </button>
            ) : (
              <button
                type="button"
                disabled={recordingSlot !== null}
                onClick={() => startRecording("source")}
                className="inline-flex items-center gap-2 rounded-lg bg-ambervault-400 px-4 py-2 text-xs font-semibold text-obsidian-950 transition hover:bg-ambervault-300 disabled:opacity-40"
              >
                <Mic className="h-3.5 w-3.5" />
                Record Story (24kHz)
              </button>
            )}

            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/15 bg-obsidian-800 px-3 py-2 text-xs text-zinc-300 transition hover:border-ambervault-400/40">
              <Upload className="h-3.5 w-3.5" />
              Upload Audio
              <input
                type="file"
                accept="audio/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) setSourceBlob(f);
                }}
              />
            </label>
          </div>
        </div>

        {/* Card 2: Exact Verification Script */}
        <div className="rounded-xl border border-white/10 bg-obsidian-900/80 p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-ambervault-400">
              2. Verbatim Vocal Consent Script
            </span>
            {consentBlob && (
              <span className="text-xs text-emerald-400">
                ✓ Ready ({(consentBlob.size / 1024).toFixed(0)} KB WAV)
              </span>
            )}
          </div>
          <blockquote className="mt-2 rounded-lg border border-ambervault-400/25 bg-ambervault-400/5 p-3 font-serif text-sm italic leading-relaxed text-[#FAF6EE]">
            “{REQUIRED_CONSENT_SCRIPT}”
          </blockquote>

          <div className="mt-4 flex flex-wrap items-center gap-2.5">
            {recordingSlot === "consent" ? (
              <button
                type="button"
                onClick={stopRecording}
                className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-rose-500"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                Stop Consent Recording
              </button>
            ) : (
              <button
                type="button"
                disabled={recordingSlot !== null}
                onClick={() => startRecording("consent")}
                className="inline-flex items-center gap-2 rounded-lg bg-ambervault-400 px-4 py-2 text-xs font-semibold text-obsidian-950 transition hover:bg-ambervault-300 disabled:opacity-40"
              >
                <Volume2 className="h-3.5 w-3.5" />
                Recite Consent Script
              </button>
            )}

            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/15 bg-obsidian-800 px-3 py-2 text-xs text-zinc-300 transition hover:border-ambervault-400/40">
              <Upload className="h-3.5 w-3.5" />
              Upload Audio
              <input
                type="file"
                accept="audio/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) setConsentBlob(f);
                }}
              />
            </label>
          </div>
        </div>
      </div>

      {/* Live Waveform Strip While Recording */}
      {recordingSlot && (
        <div className="mt-4 flex items-center gap-3 rounded-xl border border-rose-500/30 bg-rose-950/20 px-4 py-3">
          <span className="h-2.5 w-2.5 animate-ping rounded-full bg-rose-500" />
          <span className="text-xs font-medium text-rose-200">
            Recording {recordingSlot === "source" ? "Natural Story" : "Consent Script"} (24 kHz LINEAR16)…
          </span>
          <div className="ml-auto flex h-7 items-center gap-1">
            {liveBars.map((lvl, idx) => (
              <span
                key={idx}
                className="w-1 rounded-full bg-ambervault-400 transition-all duration-75"
                style={{ height: `${Math.max(15, Math.round(lvl * 100))}%` }}
              />
            ))}
          </div>
        </div>
      )}

      {error && (
        <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="mt-5 flex items-center justify-end">
        <button
          type="button"
          disabled={!sourceBlob || !consentBlob || submitting}
          onClick={handleEnrollSubmit}
          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-ambervault-400 to-ambervault-500 px-5 py-2.5 text-sm font-semibold text-obsidian-950 shadow-lg transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Sparkles className="h-4 w-4" />
          {submitting
            ? "Verifying Speaker & Locking SynthID Consent…"
            : "Verify Live Speaker & Lock Voice Identity"}
        </button>
      </div>
    </section>
  );
}
