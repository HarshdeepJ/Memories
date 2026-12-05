import {
  MaskedMemorySummary,
  VaultHydratedResponse,
  VaultProfile,
  VoiceEnrollmentResult,
} from "./types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ||
  "http://localhost:8000";

export const REQUIRED_CONSENT_SCRIPT =
  "I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.";

export async function fetchVaultList(): Promise<VaultProfile[]> {
  const res = await fetch(`${API_BASE_URL}/api/v1/vaults`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Failed to fetch vaults (${res.status})`);
  const data = await res.json();
  return data.vaults ?? [];
}

export async function fetchVaultDetail(
  vaultId: string,
  recipientAgeOverride?: number
): Promise<VaultHydratedResponse> {
  const qs =
    recipientAgeOverride !== undefined
      ? `?recipient_age_override=${encodeURIComponent(recipientAgeOverride)}`
      : "";
  const res = await fetch(`${API_BASE_URL}/api/v1/vaults/${vaultId}${qs}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`Vault '${vaultId}' not found (${res.status})`);
  }
  return res.json();
}

export async function createVault(payload: {
  creator_name: string;
  recipient_name?: string;
  recipient_dob?: string;
  vault_id?: string;
}): Promise<VaultHydratedResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/vaults`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to create vault (${res.status})`);
  }
  return res.json();
}

export async function seedSingaporeDemoVault(): Promise<VaultHydratedResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/demo/seed`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(`Failed to seed Singapore demo vault (${res.status})`);
  }
  return res.json();
}

export async function enrollConsentLockedVoice(
  vaultId: string,
  sourceAudioBlob: Blob | null,
  consentAudioBlob: Blob
): Promise<VoiceEnrollmentResult> {
  const form = new FormData();
  if (sourceAudioBlob) {
    form.append("source_audio", sourceAudioBlob, "source_24khz.wav");
  }
  form.append("consent_audio", consentAudioBlob, "consent_24khz.wav");

  const res = await fetch(`${API_BASE_URL}/api/v1/vaults/${vaultId}/voice/enroll`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(
      err.detail || `Voice consent verification failed (${res.status})`
    );
  }
  return res.json();
}

export async function ingestMultimodalMemory(
  vaultId: string,
  formData: FormData
): Promise<{
  memory: Record<string, unknown>;
  photo_url: string;
  updated_speaking_style: VaultProfile["speaking_style"];
}> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/vaults/${vaultId}/memories/ingest`,
    {
      method: "POST",
      body: formData,
    }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Memory ingestion failed (${res.status})`);
  }
  return res.json();
}

export async function unlockMilestoneCapsule(
  vaultId: string,
  memoryId: string
): Promise<{ status: string; memory: MaskedMemorySummary }> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/vaults/${vaultId}/memories/${memoryId}/unlock`,
    {
      method: "POST",
    }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to unlock capsule (${res.status})`);
  }
  return res.json();
}

export async function uploadVaultMedia(
  vaultId: string,
  file: File
): Promise<{
  media_uri: string;
  media_url: string;
  media_type: "image" | "video";
  mime_type: string;
  filename: string;
}> {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await fetch(`${API_BASE_URL}/api/v1/vaults/${vaultId}/media/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Media upload failed (${res.status})`);
  }
  return res.json();
}
