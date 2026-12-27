/**
 * The HTTP contract. Mirrors `apps/api/studio_api/views.py` and the models it exposes by hand:
 * change both together.
 */

export type Language = "en" | "es" | "fr" | "hi" | "it" | "pt";
export type PresetId = "cinematic" | "immersive-pov" | "horror-mystery" | "anime" | "product-ugc";
export type CaptionStyle = "pop" | "clean" | "off";
export type VoiceEngineId = "kokoro" | "qwen3-tts";
export type ImageModel = "flux2-klein-4b" | "qwen-image-2512";
export type ImageModelChoice = "recommended" | ImageModel;
export type VideoModel = "wan2.2-i2v-14b" | "ltx-2.5";
export type AssetState = "pending" | "queued" | "running" | "done" | "failed";
export type Review = "pending" | "approved" | "rejected";
export type Gpu = "L4" | "A100";
export type RenderKind = "keyframes" | "videos";
export type JobKind = "voice" | RenderKind | "assemble";
export type JobState = "running" | "done" | "failed" | "cancelled" | "interrupted";

export interface VoiceConfig {
  engine: VoiceEngineId;
  voice: string;
  speed: number;
}

export interface Music {
  path: string;
  gain_db: number;
}

export interface Asset {
  state: AssetState;
  path: string | null;
  fingerprint: string | null;
  attempts: number;
  error: string | null;
  compute_seconds: number;
  units: number;
  /** A placeholder made without a GPU. */
  simulated: boolean;
}

export interface TimedAsset extends Asset {
  media_seconds: number | null;
}

export interface ImageAsset extends Asset {
  review: Review;
}

export interface Scene {
  id: string;
  order: number;
  narration: string;
  image_prompt: string;
  motion_prompt: string;
  duration_seconds: number | null;
  video_model: VideoModel;
  seed: number;
  voice: TimedAsset;
  image: ImageAsset;
  video: TimedAsset;
}

export interface Project {
  schema_version: 1;
  revision: number;
  id: string;
  title: string;
  topic: string;
  language: Language;
  format: { width: number; height: number; fps: number };
  preset: PresetId;
  image_model: ImageModelChoice;
  voice: VoiceConfig;
  music: Music | null;
  captions: CaptionStyle;
  created_at: string;
  updated_at: string;
  scenes: Scene[];
  export: TimedAsset;
}

export interface SceneTiming {
  /** Null until the narration is recorded. */
  seconds: number | null;
  max_seconds: number;
  too_long: boolean;
}

export interface ProjectView {
  project: Project;
  etag: string;
  warnings: string[];
  /** By scene id. */
  timing: Record<string, SceneTiming>;
}

export interface ProjectSummary {
  id: string;
  title: string;
  preset: PresetId;
  language: Language;
  updated_at: string;
  scene_count: number;
  clips_done: number;
  exported: boolean;
  /** Path of the first finished keyframe. */
  cover: string | null;
}

export interface NewProject {
  title: string;
  topic: string;
  language: Language;
  preset: PresetId;
}

export interface SceneDraft {
  id: string;
  narration: string;
  image_prompt: string;
  motion_prompt: string;
  duration_seconds: number | null;
  video_model: VideoModel;
}

/** Fields left out keep their value. */
export interface ProjectSettings {
  title?: string;
  topic?: string;
  language?: Language;
  preset?: PresetId;
  image_model?: ImageModelChoice;
  voice?: VoiceConfig;
  captions?: CaptionStyle;
}

export interface ProjectEdit {
  etag: string;
  settings?: ProjectSettings;
  scenes?: SceneDraft[];
}

export interface ReviewRequest {
  /** By scene id: the fingerprint of the keyframe the user is looking at. */
  keyframes: Record<string, string>;
  decision: Exclude<Review, "pending">;
}

export interface Estimate {
  gpu: Gpu;
  minutes: number;
  units: number;
  units_per_hour: number;
  /** True when based on earlier sessions of this account, false for reference values. */
  measured: boolean;
  simulated: boolean;
  notes: string[];
}

export interface Quote {
  id: string;
  kind: RenderKind;
  gpu: Gpu;
  scene_ids: string[];
  estimate: Estimate;
  suggested_max_units: number;
}

export interface RenderRequest {
  kind: RenderKind;
  quote_id: string;
  gpu: Gpu;
  max_units: number;
  max_minutes: number;
  allow_fallback: boolean;
}

export interface SessionReport {
  gpu: Gpu;
  simulated: boolean;
  units_used: number;
  units_per_hour: number;
  max_units: number;
  /** From the request for a machine to its release. Unknown for older runs. */
  expected_minutes: number | null;
  stopped: boolean;
}

export interface Job {
  id: string;
  project_id: string;
  kind: JobKind;
  state: JobState;
  total: number;
  completed: number;
  progress: number;
  message: string;
  error: string | null;
  session: SessionReport | null;
  started_at: string;
  finished_at: string | null;
}

/** A whole video made in one go, usually by an assistant. It runs the jobs one after the other. */
export interface Production {
  state: JobState;
  message: string;
  max_units: number;
  /** By the machines already released. */
  units_used: number;
  /** Set while it waits for a GPU. */
  next_try_at: string | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

/** How an assistant on this computer starts the MCP server of this studio. */
export interface AssistantServer {
  command: string;
  args: string[];
}

export interface Compute {
  provider: string;
  simulated: boolean;
  account: {
    connected: boolean;
    balance: number | null;
    /** Every session of the account, including notebooks opened elsewhere. */
    active_sessions: string[];
    /** Whether one of them was started by this studio, which Colab does not always tell. */
    machine: "none" | "running" | "unconfirmed";
    problem: string | null;
  };
  /** Finished video the balance covers, per GPU for the clips. Empty when unknown or simulated. */
  capacities: { clips_gpu: Gpu; units_per_short: number; video_seconds: number }[];
}

export interface Preset {
  id: PresetId;
  name: string;
  summary: string;
  captions: CaptionStyle;
  voice: string;
  /** The picture model recommended for this look. */
  image_model: ImageModel;
}

export interface ImageModelInfo {
  id: ImageModel;
  label: string;
  license: string;
  summary: string;
}

export interface BuiltInVoice {
  id: string;
  name: string;
  language: Language;
  description: string;
}

export interface VideoModelInfo {
  id: VideoModel;
  label: string;
  license: string;
  max_scene_seconds: number;
}

export interface Catalogue {
  presets: Preset[];
  voices: BuiltInVoice[];
  image_models: ImageModelInfo[];
  video_models: VideoModelInfo[];
  consent_statement: string;
}

export interface ClonedVoice {
  id: string;
  name: string;
  language: Language;
  created_at: string;
}

export type StudioEvent =
  | { type: "project"; project_id: string; etag: string }
  | { type: "job"; job: Job }
  | { type: "video"; project_id: string; video: Production };
