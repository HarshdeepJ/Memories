export type GroundingMode = "EXACT_GROUNDED" | "BOUNDARY_PIVOT" | "LOCKED_TEASER";
export type LockType = "NONE" | "HARD_AGE" | "HARD_MANUAL" | "SOFT_INTENT";

export interface SpeakingStyleFingerprint {
  pace_wpm: number;
  cadence_pattern: string;
  lexical_quirks: string[];
  forbidden_ai_isms: string[];
  verbatim_few_shot_samples: string[];
}

export interface VoiceProfile {
  status: "UNENROLLED" | "CONSENT_LOCKED" | "REVOKED";
  consent_script_version: string;
  source_audio_uri?: string | null;
  consent_audio_uri?: string | null;
  consent_audio_sha256?: string | null;
  consent_transcript?: string | null;
  primary_provider: "google_chirp_custom" | "elevenlabs_fallback" | "gemini_preview";
  google_voice_key?: string | null;
  elevenlabs_voice_id?: string | null;
  synth_id_watermarked: boolean;
  enrolled_at?: string | null;
}

export interface VaultProfile {
  vault_id: string;
  creator_name: string;
  recipient_name: string;
  recipient_dob: string;
  voice_profile: VoiceProfile;
  speaking_style: SpeakingStyleFingerprint;
}

export interface PlaceStream {
  place_id?: string | null;
  name: string;
  formatted_address?: string | null;
  lat: number;
  lng: number;
  spatial_significance: string;
}

export interface MilestoneLock {
  lock_type: LockType;
  unlock_age?: number | null;
  milestone_label?: string | null;
  soft_intent_tag?: string | null;
  topic_hint?: string | null;
  is_manually_unlocked: boolean;
}

export interface ResolvedMediaItem {
  url: string;
  media_type: "image" | "video";
}

export interface MaskedMemorySummary {
  memory_id: string;
  vault_id: string;
  created_at: string;
  chronological_decade: string;
  is_locked: boolean;
  milestone_lock: MilestoneLock;
  title?: string | null;
  captured_date?: string | null;
  photo_url?: string | null;
  media_type?: "image" | "video";
  media_items?: ResolvedMediaItem[];
  place?: PlaceStream | null;
  companions: string[];
  core_life_lesson?: string | null;
  core_values: string[];
  verbatim_transcript?: string | null;
}

export interface VaultHydratedResponse {
  vault: VaultProfile;
  computed_recipient_age: number;
  memories: MaskedMemorySummary[];
}

export interface CitedMemoryPayload {
  memory_id: string;
  title: string;
  captured_date: string;
  photo_url: string;
  media_type?: "image" | "video";
  media_items?: ResolvedMediaItem[];
  companions: string[];
  verbatim_transcript: string;
  core_life_lesson: string;
  place: PlaceStream;
  provenance_label: string;
  cosine_distance?: number | null;
  was_soft_unlocked: boolean;
}

export interface LockedTeaserPayload {
  memory_id: string;
  lock_type: string;
  milestone_label?: string | null;
  unlock_age?: number | null;
  topic_hint?: string | null;
}

export interface UISyncEventPayload {
  mode: GroundingMode;
  spoken_script: string;
  query_transcript: string;
  detected_soft_intents: string[];
  cited_memory?: CitedMemoryPayload | null;
  related_photo_urls?: string[];
  locked_teaser?: LockedTeaserPayload | null;
}

export interface AudioChunkEventPayload {
  seq: number;
  text_segment: string;
  mime_type: string;
  audio_base64: string;
}

export interface StreamDoneEventPayload {
  total_chunks: number;
  provider_used: string;
  synth_id_watermarked: boolean;
  latency_ui_sync_ms?: number | null;
}

export interface VoiceEnrollmentResult {
  vault_id: string;
  status: "CONSENT_LOCKED" | "REJECTED";
  consent_audio_sha256: string;
  consent_transcript: string;
  speaker_verified: boolean;
  script_verified: boolean;
  sanitized_format: string;
  primary_provider: string;
  synth_id_watermarked: boolean;
  voice_profile: VoiceProfile;
  speaking_style: SpeakingStyleFingerprint;
}
