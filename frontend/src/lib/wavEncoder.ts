/**
 * Captures live microphone audio and encodes directly to 24 kHz, 16-bit,
 * mono LINEAR16 PCM WAV right in the browser, while streaming real-time
 * waveform level arrays for UI visualizers.
 */
export class Wav24kRecorder {
  private audioCtx: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private processor: ScriptProcessorNode | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private chunks: Float32Array[] = [];
  private inputSampleRate = 48000;
  private onLevelCallback?: (bars: number[]) => void;

  async start(onLevel?: (bars: number[]) => void): Promise<void> {
    this.onLevelCallback = onLevel;
    this.chunks = [];
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: false, // Preserve natural breath warmth
      },
    });
    this.mediaStream = stream;

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext })
        .webkitAudioContext;
    const ctx = new AudioCtx();
    this.audioCtx = ctx;
    this.inputSampleRate = ctx.sampleRate;

    const src = ctx.createMediaStreamSource(stream);
    this.sourceNode = src;
    const proc = ctx.createScriptProcessor(2048, 1, 1);
    this.processor = proc;

    proc.onaudioprocess = (ev) => {
      const input = ev.inputBuffer.getChannelData(0);
      const copy = new Float32Array(input.length);
      copy.set(input);
      this.chunks.push(copy);

      if (this.onLevelCallback) {
        const bars = computeWaveformBars(copy, 20);
        this.onLevelCallback(bars);
      }
    };

    src.connect(proc);
    proc.connect(ctx.destination);
  }

  async stop(): Promise<Blob> {
    if (this.processor) {
      this.processor.disconnect();
      this.processor.onaudioprocess = null;
    }
    if (this.sourceNode) {
      this.sourceNode.disconnect();
    }
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop());
    }
    if (this.audioCtx && this.audioCtx.state !== "closed") {
      await this.audioCtx.close();
    }

    const merged = mergeFloat32Chunks(this.chunks);
    const resampled = resampleLinear(merged, this.inputSampleRate, 24000);
    return encodeLinear16Wav(resampled, 24000);
  }
}

function mergeFloat32Chunks(chunks: Float32Array[]): Float32Array {
  const total = chunks.reduce((acc, c) => acc + c.length, 0);
  const out = new Float32Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.length;
  }
  return out;
}

function resampleLinear(
  samples: Float32Array,
  fromRate: number,
  toRate: number
): Float32Array {
  if (fromRate === toRate || samples.length === 0) return samples;
  const ratio = fromRate / toRate;
  const outLength = Math.max(1, Math.round(samples.length / ratio));
  const out = new Float32Array(outLength);
  for (let i = 0; i < outLength; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = samples[Math.min(idx, samples.length - 1)];
    const s1 = samples[Math.min(idx + 1, samples.length - 1)];
    out[i] = s0 + (s1 - s0) * frac;
  }
  return out;
}

export function encodeLinear16Wav(
  samples: Float32Array,
  sampleRate = 24000
): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  const writeStr = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeStr(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // LINEAR16 PCM
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true); // Block align
  view.setUint16(34, 16, true); // 16-bit
  writeStr(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(
      offset,
      clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff,
      true
    );
  }

  return new Blob([buffer], { type: "audio/wav" });
}

/**
 * Generates a realistic synthetic human-register 24kHz WAV blob for quick demo
 * testing in environments without a physical microphone attached.
 */
export function createDemoVoiceSampleWav(durationSec = 2.4, freqHz = 168): Blob {
  const sr = 24000;
  const total = Math.floor(sr * durationSec);
  const samples = new Float32Array(total);
  for (let i = 0; i < total; i++) {
    const t = i / sr;
    const syllableEnv = 0.4 + 0.6 * Math.max(0, Math.sin(2 * Math.PI * 3.4 * t));
    samples[i] =
      0.22 *
      syllableEnv *
      (0.65 * Math.sin(2 * Math.PI * freqHz * t) +
        0.25 * Math.sin(4 * Math.PI * freqHz * t));
  }
  return encodeLinear16Wav(samples, sr);
}

function computeWaveformBars(samples: Float32Array, barCount: number): number[] {
  const step = Math.max(1, Math.floor(samples.length / barCount));
  const bars: number[] = [];
  for (let b = 0; b < barCount; b++) {
    let sumSq = 0;
    let count = 0;
    for (let j = b * step; j < Math.min(samples.length, (b + 1) * step); j++) {
      sumSq += samples[j] * samples[j];
      count++;
    }
    const rms = count > 0 ? Math.sqrt(sumSq / count) : 0;
    bars.push(Math.min(1, rms * 5.5));
  }
  return bars;
}
