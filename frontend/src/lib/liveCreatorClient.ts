import { API_BASE_URL, uploadVaultMedia } from "./api";

export interface AttachedMediaItem {
  uri: string;
  url: string;
  media_type: "image" | "video";
}

export interface LiveMemorySavedPayload {
  memory: {
    memory_id: string;
    moment: {
      title: string;
      captured_date: string;
      companions: string[];
      media_type?: "image" | "video";
    };
    place: { name: string; lat: number; lng: number; spatial_significance: string };
    mindset: { core_life_lesson: string; verbatim_transcript: string };
    milestone_lock: { lock_type: string; milestone_label?: string | null };
  };
  photo_url: string;
  media_type?: "image" | "video";
  media_items?: AttachedMediaItem[];
}

export interface LiveCreatorCallbacks {
  onStatusChange?: (
    status: "connecting" | "live" | "saving" | "disconnected"
  ) => void;
  onAudioLevel?: (source: "user" | "assistant", level: number) => void;
  onTranscript?: (role: "user" | "assistant", text: string) => void;
  onPhotoRequested?: (promptMessage: string) => void;
  onMediaListChange?: (items: AttachedMediaItem[]) => void;
  onMemorySaved?: (payload: LiveMemorySavedPayload) => void;
  onError?: (message: string) => void;
}

/**
 * Full-duplex WebSocket + Web Audio client for Gemini Live Creator Mode.
 * - Captures microphone audio -> 16 kHz mono Int16LE PCM -> binary WebSocket frames.
 * - Plays Gemini Live 24 kHz mono Int16LE PCM audio frames gaplessly via AudioContext.
 * - Handles instant barge-in interruption and live photo uploads into the session.
 */
export class LiveCreatorClient {
  private ws: WebSocket | null = null;
  private micStream: MediaStream | null = null;
  private micCtx: AudioContext | null = null;
  private micSource: MediaStreamAudioSourceNode | null = null;
  private micProcessor: ScriptProcessorNode | null = null;

  private playCtx: AudioContext | null = null;
  private nextPlayTime = 0;
  private activeSources = new Set<AudioBufferSourceNode>();
  private muted = false;

  constructor(private callbacks: LiveCreatorCallbacks) {}

  async connect(vaultId: string): Promise<void> {
    this.callbacks.onStatusChange?.("connecting");

    // 1. Prepare playback AudioContext immediately during user gesture
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext })
        .webkitAudioContext;
    this.playCtx = new AudioCtx({ sampleRate: 24000 });
    if (this.playCtx.state === "suspended") {
      await this.playCtx.resume();
    }

    // 2. Request microphone with echo cancellation so Gemini doesn't hear itself
    this.micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    // 3. Open WebSocket to FastAPI Gemini Live proxy
    const wsBase = API_BASE_URL.replace(/^http:/i, "ws:").replace(
      /^https:/i,
      "wss:"
    );
    const ws = new WebSocket(`${wsBase}/api/v1/vaults/${vaultId}/live/creator`);
    ws.binaryType = "arraybuffer";
    this.ws = ws;

    ws.onmessage = (event) => {
      if (typeof event.data !== "string") return;
      try {
        const msg = JSON.parse(event.data);
        switch (msg.type) {
          case "ready":
            this.callbacks.onStatusChange?.("live");
            this.startMicStreaming();
            break;
          case "audio":
            if (msg.data_base64) {
              this.enqueuePcm24k(msg.data_base64, msg.sample_rate || 24000);
            }
            break;
          case "interrupted":
            this.stopPlaybackQueue();
            break;
          case "transcript":
            if (msg.text) {
              this.callbacks.onTranscript?.(msg.role, msg.text);
            }
            break;
          case "request_photo":
            this.callbacks.onPhotoRequested?.(
              msg.prompt_message || "Add a photo from this memory if you have one."
            );
            break;
          case "photo_attached":
          case "media_list_updated":
            if (Array.isArray(msg.media_items)) {
              this.callbacks.onMediaListChange?.(
                msg.media_items as AttachedMediaItem[]
              );
            }
            break;
          case "memory_saved":
            this.callbacks.onMemorySaved?.(msg as LiveMemorySavedPayload);
            break;
          case "saving":
            this.callbacks.onStatusChange?.("saving");
            break;
          case "session_ended":
            this.disconnect();
            break;
          case "error":
            this.callbacks.onError?.(msg.detail || "Gemini Live error");
            break;
        }
      } catch (err) {
        console.warn("Live WS message parse error:", err);
      }
    };

    ws.onerror = () => {
      this.callbacks.onError?.("Could not connect to Gemini Live session.");
    };

    ws.onclose = () => {
      this.cleanupResources();
      this.callbacks.onStatusChange?.("disconnected");
    };
  }

  private startMicStreaming(): void {
    if (!this.micStream || !this.ws) return;
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext })
        .webkitAudioContext;
    const ctx = new AudioCtx();
    this.micCtx = ctx;

    const src = ctx.createMediaStreamSource(this.micStream);
    this.micSource = src;
    const proc = ctx.createScriptProcessor(2048, 1, 1);
    this.micProcessor = proc;

    const inputRate = ctx.sampleRate;
    proc.onaudioprocess = (ev) => {
      if (this.muted || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
        this.callbacks.onAudioLevel?.("user", 0);
        return;
      }
      const floatSamples = ev.inputBuffer.getChannelData(0);

      // Compute RMS level for subtle breathing ring
      let sumSq = 0;
      for (let i = 0; i < floatSamples.length; i++) {
        sumSq += floatSamples[i] * floatSamples[i];
      }
      const rms = Math.min(1, Math.sqrt(sumSq / floatSamples.length) * 6);
      this.callbacks.onAudioLevel?.("user", rms);

      const resampled = resampleTo16k(floatSamples, inputRate);
      const pcm16 = floatToInt16LE(resampled);
      this.ws.send(pcm16.buffer);
    };

    src.connect(proc);
    proc.connect(ctx.destination);
  }

  private enqueuePcm24k(base64Pcm: string, sampleRate: number): void {
    if (!this.playCtx) return;
    const binary = atob(base64Pcm);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    const sampleCount = Math.floor(bytes.byteLength / 2);
    if (sampleCount === 0) return;

    const view = new DataView(bytes.buffer);
    const floatData = new Float32Array(sampleCount);
    let sumSq = 0;
    for (let i = 0; i < sampleCount; i++) {
      const s = view.getInt16(i * 2, true) / 32768;
      floatData[i] = s;
      sumSq += s * s;
    }
    const rms = Math.min(1, Math.sqrt(sumSq / sampleCount) * 4.5);
    this.callbacks.onAudioLevel?.("assistant", rms);

    const buffer = this.playCtx.createBuffer(1, sampleCount, sampleRate);
    buffer.copyToChannel(floatData, 0);

    const source = this.playCtx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.playCtx.destination);

    const now = this.playCtx.currentTime;
    const startAt = Math.max(now + 0.02, this.nextPlayTime);
    this.nextPlayTime = startAt + buffer.duration;

    this.activeSources.add(source);
    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.callbacks.onAudioLevel?.("assistant", 0);
      }
    };
    source.start(startAt);
  }

  private stopPlaybackQueue(): void {
    for (const src of this.activeSources) {
      try {
        src.stop();
      } catch {
        // already stopped
      }
    }
    this.activeSources.clear();
    this.nextPlayTime = 0;
    this.callbacks.onAudioLevel?.("assistant", 0);
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
  }

  async sendMediaFiles(vaultId: string, files: File[]): Promise<void> {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      throw new Error("Start a live voice session before attaching media.");
    }
    for (const file of files) {
      const uploaded = await uploadVaultMedia(vaultId, file);
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(
          JSON.stringify({
            type: "media_uploaded",
            media_uri: uploaded.media_uri,
            media_type: uploaded.media_type,
            filename: uploaded.filename,
          })
        );
      }
    }
  }

  removeMedia(mediaUri: string): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "remove_media", media_uri: mediaUri }));
    }
  }

  /**
   * Gracefully ends the voice interview: stops mic & playback immediately,
   * asks backend to auto-preserve any unsaved conversation/photo, then closes.
   */
  endSession(): void {
    this.stopMicOnly();
    this.stopPlaybackQueue();
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.callbacks.onStatusChange?.("saving");
      this.ws.send(JSON.stringify({ type: "finish" }));
      setTimeout(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.disconnect();
        }
      }, 12000);
    } else {
      this.disconnect();
    }
  }

  private stopMicOnly(): void {
    if (this.micProcessor) {
      this.micProcessor.disconnect();
      this.micProcessor.onaudioprocess = null;
      this.micProcessor = null;
    }
    if (this.micSource) {
      this.micSource.disconnect();
      this.micSource = null;
    }
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
    if (this.micCtx && this.micCtx.state !== "closed") {
      void this.micCtx.close();
      this.micCtx = null;
    }
    this.callbacks.onAudioLevel?.("user", 0);
  }

  disconnect(): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.close();
    }
    this.cleanupResources();
  }

  private cleanupResources(): void {
    this.stopPlaybackQueue();
    if (this.micProcessor) {
      this.micProcessor.disconnect();
      this.micProcessor.onaudioprocess = null;
      this.micProcessor = null;
    }
    if (this.micSource) {
      this.micSource.disconnect();
      this.micSource = null;
    }
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
    if (this.micCtx && this.micCtx.state !== "closed") {
      void this.micCtx.close();
      this.micCtx = null;
    }
    if (this.playCtx && this.playCtx.state !== "closed") {
      void this.playCtx.close();
      this.playCtx = null;
    }
    this.ws = null;
  }
}

function resampleTo16k(samples: Float32Array, fromRate: number): Float32Array {
  const toRate = 16000;
  if (fromRate === toRate) return samples;
  const ratio = fromRate / toRate;
  const outLen = Math.max(1, Math.round(samples.length / ratio));
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = samples[Math.min(idx, samples.length - 1)];
    const s1 = samples[Math.min(idx + 1, samples.length - 1)];
    out[i] = s0 + (s1 - s0) * frac;
  }
  return out;
}

function floatToInt16LE(samples: Float32Array): Int16Array {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    const c = Math.max(-1, Math.min(1, samples[i]));
    out[i] = c < 0 ? c * 0x8000 : c * 0x7fff;
  }
  return out;
}
