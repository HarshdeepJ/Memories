import { API_BASE_URL } from "./api";
import {
  AudioChunkEventPayload,
  StreamDoneEventPayload,
  UISyncEventPayload,
} from "./types";

export interface SSEStreamCallbacks {
  onUISync?: (payload: UISyncEventPayload) => void;
  onAudioChunk?: (payload: AudioChunkEventPayload) => void;
  onDone?: (payload: StreamDoneEventPayload) => void;
  onError?: (message: string) => void;
}

/**
 * Streams bifurcated SSE frames (`ui_sync`, `audio_chunk`, `done`, `error`)
 * from POST `/api/v1/vaults/{vaultId}/chat/stream`.
 * Supports both JSON text queries and multipart spoken audio queries.
 */
export async function streamGroundedChat(
  vaultId: string,
  options: {
    queryText?: string;
    queryAudioBlob?: Blob;
    recipientAgeOverride?: number;
    signal?: AbortSignal;
  },
  callbacks: SSEStreamCallbacks
): Promise<void> {
  const url = `${API_BASE_URL}/api/v1/vaults/${vaultId}/chat/stream`;

  let body: BodyInit;
  const headers: Record<string, string> = {
    Accept: "text/event-stream",
  };

  if (options.queryAudioBlob) {
    const form = new FormData();
    form.append("query_audio", options.queryAudioBlob, "query_24khz.wav");
    if (options.queryText) form.append("query_text", options.queryText);
    if (options.recipientAgeOverride !== undefined) {
      form.append(
        "recipient_age_override",
        String(options.recipientAgeOverride)
      );
    }
    body = form;
  } else {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify({
      query_text: options.queryText ?? "",
      recipient_age_override: options.recipientAgeOverride,
    });
  }

  const response = await fetch(url, {
    method: "POST",
    headers,
    body,
    signal: options.signal,
  });

  if (!response.ok || !response.body) {
    const errBody = await response.text().catch(() => "");
    throw new Error(
      errBody || `Chat stream failed with HTTP ${response.status}`
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const rawFrames = buffer.split(/\r?\n\r?\n/);
    buffer = rawFrames.pop() ?? "";

    for (const rawFrame of rawFrames) {
      if (!rawFrame.trim()) continue;
      let eventType = "message";
      const dataLines: string[] = [];

      for (const line of rawFrame.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      const dataStr = dataLines.join("\n");
      if (!dataStr) continue;

      try {
        const parsed = JSON.parse(dataStr);
        if (eventType === "ui_sync") {
          callbacks.onUISync?.(parsed as UISyncEventPayload);
        } else if (eventType === "audio_chunk") {
          callbacks.onAudioChunk?.(parsed as AudioChunkEventPayload);
        } else if (eventType === "done") {
          callbacks.onDone?.(parsed as StreamDoneEventPayload);
        } else if (eventType === "error") {
          callbacks.onError?.(parsed.detail || "Stream error");
        }
      } catch (parseErr) {
        console.warn("Failed to parse SSE frame:", eventType, parseErr);
      }
    }
  }
}
