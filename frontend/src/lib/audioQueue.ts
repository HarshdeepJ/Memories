/**
 * Gapless Web Audio Player (`audioQueue.ts`)
 * Decodes incoming base64 `audio_chunk` frames (MP3 or 24kHz WAV) and schedules
 * sample-accurate sequential playback on `AudioContext.currentTime` while exposing
 * real-time `AnalyserNode` frequency/amplitude data to drive `WaveformVoiceOrb`.
 */
export class GaplessAudioQueue {
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private nextStartTime = 0;
  private activeSources = new Set<AudioBufferSourceNode>();
  private decodeChain: Promise<void> = Promise.resolve();
  private onStateChange?: (playing: boolean) => void;

  constructor(onStateChange?: (playing: boolean) => void) {
    this.onStateChange = onStateChange;
  }

  private ensureContext(): AudioContext {
    if (!this.ctx || this.ctx.state === "closed") {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext })
          .webkitAudioContext;
      this.ctx = new AudioCtx();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 64;
      this.analyser.smoothingTimeConstant = 0.78;
      this.analyser.connect(this.ctx.destination);
      this.nextStartTime = 0;
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  /** Call inside a user click/submit handler so browser autoplay policy unlocks AudioContext. */
  unlock(): void {
    this.ensureContext();
  }

  enqueueBase64Chunk(base64Audio: string): void {
    const ctx = this.ensureContext();
    this.decodeChain = this.decodeChain
      .then(async () => {
        const binary = atob(base64Audio);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) {
          bytes[i] = binary.charCodeAt(i);
        }
        const audioBuffer = await ctx.decodeAudioData(bytes.buffer.slice(0));
        this.scheduleBuffer(ctx, audioBuffer);
      })
      .catch((err) => {
        console.warn("Audio chunk decode skipped:", err);
      });
  }

  private scheduleBuffer(ctx: AudioContext, buffer: AudioBuffer): void {
    if (!this.analyser) return;
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.analyser);

    const now = ctx.currentTime;
    const startAt = Math.max(now + 0.015, this.nextStartTime);
    this.nextStartTime = startAt + buffer.duration;

    const wasIdle = this.activeSources.size === 0;
    this.activeSources.add(source);
    if (wasIdle) {
      this.onStateChange?.(true);
    }

    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.onStateChange?.(false);
      }
    };

    source.start(startAt);
  }

  stopAll(): void {
    for (const src of this.activeSources) {
      try {
        src.stop();
      } catch {
        // Ignore already stopped sources
      }
    }
    this.activeSources.clear();
    this.nextStartTime = 0;
    this.onStateChange?.(false);
  }

  isPlaying(): boolean {
    return this.activeSources.size > 0;
  }

  getVisualizerLevels(barCount = 24): number[] {
    if (!this.analyser || this.activeSources.size === 0) {
      return new Array(barCount).fill(0.06);
    }
    const freqData = new Uint8Array(this.analyser.frequencyBinCount);
    this.analyser.getByteFrequencyData(freqData);
    const out: number[] = [];
    for (let i = 0; i < barCount; i++) {
      const bin = Math.min(
        freqData.length - 1,
        Math.floor((i / barCount) * (freqData.length * 0.75))
      );
      out.push(Math.max(0.08, freqData[bin] / 255));
    }
    return out;
  }
}
