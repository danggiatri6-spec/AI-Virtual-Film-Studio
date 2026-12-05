export type RuntimeEnvironment = "local" | "cloud";

export type NavTab = "works" | "script" | "cast" | "shots" | "settings";

export interface HealthStatus {
  status: string;
  service: string;
  mode: RuntimeEnvironment;
  auth_required: boolean;
}

export interface RuntimeStatus {
  mode: RuntimeEnvironment;
  projects_root: string;
  blender_available: boolean;
  blender_path: string | null;
  job_counts: {
    total: number;
    running: number;
    queued: number;
    failed: number;
  };
  is_mock?: boolean;
}

export interface ProjectSummary {
  id: string;
  title?: string;
  description?: string;
  kind: "film" | "series" | "episode";
  revision?: number;
  updated_at?: string;
}

export interface ProjectDetail {
  project_id: string;
  revision: number;
  title: string;
  description?: string;
  updated_at?: string | null;
  fps: number;
  duration: number;
  scene_count: number;
  shot_count: number;
  actor_count: number;
  film: Record<string, unknown>;
}

export interface ScriptDocument {
  project_id: string;
  script: string;
  updated_at: string | null;
  revision: number;
}

export interface AnalysisSegment {
  segment_id: string;
  beat_index: number;
  summary: string;
  scene_id: string;
  actors: string[];
  action_intent: string;
  emotion: string;
  shot_intent: string;
  duration_s: number;
  dialogue: string | null;
  reaction_mode: string;
}

export interface CastCharacter {
  id: string;
  name: string;
  description: string;
  reference_asset_ids: string[];
}

export interface CastScene {
  id: string;
  name: string;
  description: string;
  duration?: number;
}

export interface ScriptAnalysis {
  project_id: string;
  analysis_source: string;
  confirmed: boolean;
  updated_at?: string;
  segments: AnalysisSegment[];
  characters: CastCharacter[];
  scenes: CastScene[];
  character_appearances: { segment_id: string; actors: string[]; relationship: string }[];
  scene_transitions: { from_scene: string | null; to_scene: string; at_segment: string }[];
  shot_requirements: { segment_id: string; scene_id: string; actors: string[]; shot_intent: string; duration_s: number }[];
}

export interface CastResponse {
  project_id: string;
  revision: number;
  characters: CastCharacter[];
  scenes: CastScene[];
  project_assets: AssetItem[];
  confirmed: boolean;
}

export interface ShotItem {
  shot_id: string;
  scene_id: string;
  start: number;
  end: number;
  actors: string[];
  description: string;
  story_beat?: string | null;
  production_mode: string;
  production_status: string;
}

export type DirectorMode = "blender" | "ai_video" | "hybrid" | "external_import" | "manual_review";

export interface ShotProductionDecision {
  shot_id: string;
  scene_id: string;
  dimensions: Record<string, { level: string; reason: string }>;
  selected_mode: DirectorMode;
  decision_reason: string;
  required_capabilities: string[];
  available_capabilities: string[];
  unsupported_capabilities: string[];
  degraded_constraints: string[];
  fallback_plan: string;
  confidence: number;
  user_override: string | null;
  requires_confirmation: boolean;
  confirmed: boolean;
}

export interface ProductionPlan {
  project_id: string;
  revision: number;
  decisions: ShotProductionDecision[];
  created_at: string;
  updated_at: string;
  planner_source: string;
}

export interface JobErrorInfo {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface JobRecord {
  job_id: string;
  id?: string;
  project_id: string;
  episode_id: string | null;
  job_type: string;
  kind?: string;
  status: JobStatus;
  progress: number;
  input_revision: number | null;
  input_parameters: Record<string, unknown>;
  output_assets: string[];
  error: JobErrorInfo | null;
  attempt_count: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  result: Record<string, unknown> | null;
  executor_metadata?: Record<string, unknown>;
  completion_metadata?: Record<string, unknown>;
  retry_safe?: boolean;
}

export interface AssetItem {
  asset_id: string;
  asset_type: string;
  name: string;
  media_type?: string | null;
  source?: string;
}

export interface ProviderSummary {
  provider_id: string;
  label: string;
  model_id: string;
  configured: boolean;
  is_mock: boolean;
  capabilities: Record<string, "supported" | "unsupported" | "unknown">;
}

export interface GenerationAttemptItem {
  attempt_id: string;
  shot_id: string | null;
  provider_id: string;
  model_id: string;
  estimated_cost: number | null;
  actual_cost: number | null;
  duration: number | null;
  resolution: number[] | null;
  input_asset_ids: string[];
  output_asset_ids: string[];
  failure_reason: string | null;
  retry_count: number;
  status: string;
  created_at: string;
}

export interface KeyframeSpec {
  keyframe_id: string;
  timestamp: number;
  characters: {
    actor_id: string;
    role_id: string;
    world_position: number[];
    action_stage: string;
    semantic_description: string;
  }[];
  scene_state: Record<string, unknown>;
  camera: Record<string, unknown>;
  asset_id: string | null;
}

export interface KeyframePlan {
  project_id: string;
  shot_id: string;
  scene_id: string;
  duration: number;
  fps: number;
  strategy: string;
  keyframes: KeyframeSpec[];
  confirmed: boolean;
  preview_video_asset_id: string | null;
  updated_at: string;
}

export interface KeyframeRecommendation {
  shot_id: string;
  recommended_count: number;
  recommended_strategy: string;
  reason: string;
  user_overridden: boolean;
}

export interface DesktopBridge {
  getConnectionInfo: () => Promise<{ baseUrl: string; authToken: string | null; mode: "local" }>;
  restartCore: () => Promise<{ baseUrl: string; authToken: string | null }>;
  getCoreStatus: () => Promise<{ running: boolean; baseUrl: string | null }>;
  pickMediaFile: () => Promise<string | null>;
}

declare global {
  interface Window {
    avfsDesktop?: DesktopBridge;
  }
}
