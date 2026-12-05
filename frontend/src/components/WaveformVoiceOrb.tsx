"use client";

import React, { useEffect, useRef, useState } from "react";
import { Mic, Square, Volume2 } from "lucide-react";
import { GaplessAudioQueue } from "@/lib/audioQueue";
import { Wav24kRecorder } from "@/lib/wavEncoder";

interface Props {
  audioQueue: GaplessAudioQueue | null;
  isStreaming: boolean;
  isPlayingAudio: boolean;
  disabled?: boolean;
  onVoiceQueryCaptured: (wavBlob: Blob) => void;
}

export default function WaveformVoiceOrb({
  audioQueue,
  isStreaming,
  isPlayingAudio,
  disabled,
  onVoiceQueryCaptured,
}: Props) {
  const [recordingMic, setRecordingMic] = useState(false);
  const [levels, setLevels] = useState<number[]>(new Array(24).fill(0.08));
  const recorderRef = useRef<Wav24kRecorder | null>(null);

  useEffect(() => {
    if (!isPlayingAudio || !audioQueue) {
      if (!recordingMic) {
        setLevels(new Array(24).fill(0.08));
      }
      return;
    }

    let rafId = 0;
    const tick = () => {
      setLevels(audioQueue.getVisualizerLevels(24));
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [isPlayingAudio, audioQueue, recordingMic]);

  const handleOrbClick = async () => {
    if (disabled) return;
    if (recordingMic && recorderRef.current) {
      const wavBlob = await recorderRef.current.stop();
      recorderRef.current = null;
      setRecordingMic(false);
      setLevels(new Array(24).fill(0.08));
      onVoiceQueryCaptured(wavBlob);
      return;
    }

    try {
      audioQueue?.stopAll();
      const rec = new Wav24kRecorder();
      recorderRef.current = rec;
      await rec.start((micBars) => {
        const padded = [...micBars, ...micBars].slice(0, 24);
        setLevels(padded);
      });
      setRecordingMic(true);
    } catch {
      // Ignore if mic unavailable in headless browser
    }
  };

  return (
    <div className="flex items-center gap-3">
      {/* Live Output / Input Waveform Equalizer */}
      <div className="hidden h-10 items-center gap-[3px] rounded-full border border-ambervault-400/20 bg-obsidian-950/90 px-4 sm:flex">
        {levels.map((lvl, idx) => (
          <span
            key={idx}
            className={`w-1 rounded-full transition-all duration-75 ${
              recordingMic
                ? "bg-rose-400"
                : isPlayingAudio || isStreaming
                ? "bg-ambervault-400"
                : "bg-zinc-700"
            }`}
            style={{
              height: `${Math.max(16, Math.min(100, Math.round(lvl * 100)))}%`,
            }}
          />
        ))}
      </div>

      {/* Tactile Push-to-Talk Voice Orb */}
      <button
        type="button"
        disabled={disabled}
        onClick={handleOrbClick}
        title={
          recordingMic
            ? "Stop & Send Spoken Question"
            : "Speak Question via Microphone (24kHz)"
        }
        className={`relative flex h-12 w-12 shrink-0 items-center justify-center rounded-full border transition-all ${
          recordingMic
            ? "border-rose-400 bg-rose-600 text-white shadow-[0_0_25px_rgba(244,63,94,0.65)]"
            : isPlayingAudio
            ? "border-ambervault-300 bg-ambervault-400/20 text-ambervault-300 shadow-[0_0_28px_rgba(229,169,60,0.45)]"
            : "border-ambervault-400/35 bg-obsidian-800 text-ambervault-300 hover:border-ambervault-400 hover:bg-ambervault-400/15"
        } disabled:opacity-40`}
      >
        {(recordingMic || isPlayingAudio) && (
          <span className="absolute inset-0 animate-ping rounded-full border border-ambervault-400/40" />
        )}
        {recordingMic ? (
          <Square className="h-4 w-4 fill-current" />
        ) : isPlayingAudio ? (
          <Volume2 className="h-5 w-5" />
        ) : (
          <Mic className="h-5 w-5" />
        )}
      </button>
    </div>
  );
}
