import { API_BASE_URL } from "./api";

export interface VaultMemorySurfacePayload {
  mode: "EXACT_GROUNDED" | "BOUNDARY_PIVOT" | "LOCKED_TEASER";
  media_urls: string[];
  memory_title: string;
  place_name: string;
}

export interface LiveVaultCallbacks {
  onStatusChange?: (status: "connecting" | "live" | "disconnected") => void;
  onAudioLevel?: (source: "user" | "assistant", level: number) => void;
  onMemorySurface?: (payload: VaultMemorySurfacePayload) => void;
  onError?: (message: string) => void;
}

/**
 * Full-duplex WebSocket + Web Audio client for Mode B (Descendant Vault) Hybrid Gemini Live.
 * - Streams microphone audio -> 16 kHz mono Int16LE PCM -> binary WebSocket frames for continuous hands-free VAD & barge-in.
 * - Plays sentence-chunked cloned-voice audio (WAV/MP3 from Chirp 3 / ElevenLabs / Gemini TTS) gaplessly via Web Audio API.
 * - Supports instant barge-in cancellation, live memory photo/video surfacing, and inline text queries.
 */
export class LiveVaultClient {
  private ws: WebSocket | null = null;
  private micStream: MediaStream | null = null;
  private micCtx: AudioContext | null = null;
  private micSource: MediaStreamAudioSourceNode | null = null;
  private micProcessor: ScriptProcessorNode | null = null;

  private playCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private levelRafId: number | null = null;
  private nextPlayTime = 0;
  private activeSources = new Set<AudioBufferSourceNode>();
  private decodeChain: Promise<void> = Promise.resolve();
  private playEpoch = 0;
  private muted = false;

  constructor(private callbacks: LiveVaultCallbacks) {}

  async connect(vaultId: string): Promise<void> {
    this.callbacks.onStatusChange?.("connecting");

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext })
        .webkitAudioContext;
    this.playCtx = new AudioCtx();
    this.analyser = this.playCtx.createAnalyser();
    this.analyser.fftSize = 256;
    this.analyser.connect(this.playCtx.destination);
    if (this.playCtx.state === "suspended") {
      await this.playCtx.resume();
    }

    this.micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    const wsBase = API_BASE_URL.replace(/^http:/i, "ws:").replace(
      /^https:/i,
      "wss:"
    );
    const ws = new WebSocket(`${wsBase}/api/v1/vaults/${vaultId}/live/vault`);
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
          case "audio_chunk":
            if (msg.data_base64) {
              this.enqueueEncodedAudio(msg.data_base64);
            }
            break;
          case "audio":
            if (msg.data_base64) {
              this.enqueuePcm24k(msg.data_base64, msg.sample_rate || 24000);
            }
            break;
          case "interrupted":
            this.stopPlaybackQueue();
            break;
          case "memory_surface":
            this.callbacks.onMemorySurface?.({
              mode: msg.mode || "EXACT_GROUNDED",
              media_urls: Array.isArray(msg.media_urls) ? msg.media_urls : [],
              memory_title: msg.memory_title || "",
              place_name: msg.place_name || "",
            });
            break;
          case "session_ended":
            this.disconnect();
            break;
          case "error":
            this.callbacks.onError?.(msg.detail || "Gemini Live error");
            break;
        }
      } catch (err) {
        console.warn("Vault Live WS message parse error:", err);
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

  private startLevelMonitor(): void {
    if (this.levelRafId !== null || !this.analyser) return;
    const data = new Uint8Array(this.analyser.frequencyBinCount);
    const tick = () => {
      if (!this.analyser || this.activeSources.size === 0) {
        this.levelRafId = null;
        this.callbacks.onAudioLevel?.("assistant", 0);
        return;
      }
      this.analyser.getByteTimeDomainData(data);
      let sumSq = 0;
      for (let i = 0; i < data.length; i++) {
        const v = (data[i] - 128) / 128;
        sumSq += v * v;
      }
      const rms = Math.min(1, Math.sqrt(sumSq / data.length) * 4.5);
      this.callbacks.onAudioLevel?.("assistant", rms);
      this.levelRafId = requestAnimationFrame(tick);
    };
    this.levelRafId = requestAnimationFrame(tick);
  }

  private stopLevelMonitor(): void {
    if (this.levelRafId !== null) {
      cancelAnimationFrame(this.levelRafId);
      this.levelRafId = null;
    }
    this.callbacks.onAudioLevel?.("assistant", 0);
  }

  private scheduleAudioBuffer(buffer: AudioBuffer, epoch: number): void {
    if (!this.playCtx || !this.analyser || epoch !== this.playEpoch) return;
    if (this.playCtx.state === "suspended") {
      void this.playCtx.resume();
    }

    const source = this.playCtx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.analyser);

    const now = this.playCtx.currentTime;
    const startAt = Math.max(now + 0.02, this.nextPlayTime);
    this.nextPlayTime = startAt + buffer.duration;

    this.activeSources.add(source);
    this.startLevelMonitor();

    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.stopLevelMonitor();
      }
    };
    source.start(startAt);
  }

  private enqueueEncodedAudio(base64Audio: string): void {
    const epoch = this.playEpoch;
    this.decodeChain = this.decodeChain.then(async () => {
      if (!this.playCtx || epoch !== this.playEpoch) return;
      try {
        const binary = atob(base64Audio);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) {
          bytes[i] = binary.charCodeAt(i);
        }
        const decoded = await this.playCtx.decodeAudioData(
          bytes.buffer.slice(0)
        );
        this.scheduleAudioBuffer(decoded, epoch);
      } catch (err) {
        console.warn("Cloned audio chunk decode error:", err);
      }
    });
  }

  private enqueuePcm24k(base64Pcm: string, sampleRate: number): void {
    if (!this.playCtx) return;
    const epoch = this.playEpoch;
    const binary = atob(base64Pcm);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    const sampleCount = Math.floor(bytes.byteLength / 2);
    if (sampleCount === 0) return;

    const view = new DataView(bytes.buffer);
    const floatData = new Float32Array(sampleCount);
    for (let i = 0; i < sampleCount; i++) {
      floatData[i] = view.getInt16(i * 2, true) / 32768;
    }

    const buffer = this.playCtx.createBuffer(1, sampleCount, sampleRate);
    buffer.copyToChannel(floatData, 0);
    this.scheduleAudioBuffer(buffer, epoch);
  }

  private stopPlaybackQueue(): void {
    this.playEpoch += 1;
    for (const src of this.activeSources) {
      try {
        src.stop();
      } catch {
        // already stopped
      }
    }
    this.activeSources.clear();
    this.nextPlayTime = 0;
    this.stopLevelMonitor();
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
  }

  sendText(text: string): void {
    const trimmed = text.trim();
    if (!trimmed || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.stopPlaybackQueue();
    this.ws.send(JSON.stringify({ type: "text_query", text: trimmed }));
  }

  disconnect(): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      try {
        this.ws.send(JSON.stringify({ type: "end" }));
      } catch {
        // ignore
      }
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
    if (this.analyser) {
      this.analyser.disconnect();
      this.analyser = null;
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
