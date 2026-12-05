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

export interface ActorBlocking {
  actor_id: string;
  position: [number, number, number];
  rotation?: [number, number, number];
  facing_target?: string | null;
  gaze_target?: string | null;
  action?: string;
  action_target?: string | null;
  left_hand_intent?: string | null;
  right_hand_intent?: string | null;
  screen_side?: "left" | "center" | "right" | null;
  notes?: string;
}

export interface InteractionBlocking {
  interaction_id: string;
  initiator_id: string;
  receiver_id: string;
  intent: string;
  response?: string;
  contact_point?: string | null;
  emotional_subtext?: string;
}

export interface CameraBlocking {
  shot_type?: string;
  camera_id?: string | null;
  position?: [number, number, number] | null;
  target?: [number, number, number] | null;
  lens_mm?: number | null;
  axis_id?: string | null;
  axis_side?: "A" | "B" | "neutral" | null;
  movement?: string;
}

export interface BlockingBeat {
  beat_id: string;
  start_s: number;
  end_s: number;
  actors: ActorBlocking[];
  interactions?: InteractionBlocking[];
  camera?: CameraBlocking;
  environment_state?: Record<string, unknown>;
  dramatic_intent?: string;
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
  blocking_beats?: BlockingBeat[];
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

export type AssetBibleStatus = "DRAFT" | "GENERATING" | "REVIEW" | "APPROVED" | "LOCKED" | "FAILED";

export interface ReferenceImageSlot {
  slot: string;
  label: string;
  asset_id: string | null;
  version: number;
  status: AssetBibleStatus;
  provider_id?: string | null;
  model?: string;
  job_id?: string | null;
  is_mock?: boolean;
  is_real_generated?: boolean;
  error?: string | null;
  prompt_used?: string;
  history?: {
    version: number;
    asset_id: string;
    provider_id?: string;
    model?: string;
    job_id?: string | null;
    is_mock?: boolean;
    is_real_generated?: boolean;
    created_at?: string;
  }[];
}

export interface ImageProviderSummary {
  provider_id: string;
  label: string;
  model: string;
  configured: boolean;
  is_mock: boolean;
  capabilities: Record<string, unknown>;
}

export interface CharacterProfile {
  character_id: string;
  actor_id: string;
  name: string;
  age: string;
  gender: string;
  height: string;
  build: string;
  proportions: string;
  face_shape: string;
  skin_tone: string;
  facial_features: string;
  eyes: string;
  eyebrows: string;
  nose: string;
  mouth: string;
  hairstyle: string;
  hair_color: string;
  outfit: string;
  shoes: string;
  accessories: string;
  primary_colors: string[];
  personality: string;
  temperament: string;
  signature_features: string[];
  immutable_identity_features: string[];
  costume_variants: Record<string, string>;
  current_outfit_state: string;
  temporary_state: string;
  system_marker_color: string;
  system_marker_color_name: string;
  reference_sheets: Record<string, ReferenceImageSlot>;
  status: AssetBibleStatus;
  version: number;
  updated_at: string;
}

export interface EnvironmentProfile {
  environment_id: string;
  scene_id: string;
  name: string;
  indoor_outdoor: string;
  time_and_weather: string;
  dimensions_and_layout: string;
  walls_floor_ceiling: string;
  doors_and_windows: string;
  furniture_positions: Record<string, number[]>;
  lighting_and_sources: string;
  key_prop_positions: Record<string, number[]>;
  color_palette_and_materials: string;
  camera_directions: string[];
  actor_movement_zones: string[];
  immutable_spatial_features: string[];
  reference_views: Record<string, ReferenceImageSlot>;
  status: AssetBibleStatus;
  version: number;
  updated_at: string;
}

export interface PropProfile {
  prop_id: string;
  object_id: string;
  name: string;
  description: string;
  dimensions: number[];
  material: string;
  environment_id: string;
  initial_position: number[];
  state_history: Record<string, unknown>[];
  reference_image: ReferenceImageSlot;
  status: AssetBibleStatus;
  version: number;
  updated_at: string;
}

export interface ProjectBible {
  project_id: string;
  characters: CharacterProfile[];
  environments: EnvironmentProfile[];
  props: PropProfile[];
  revision_log: Record<string, unknown>[];
}

export interface BibleReadiness {
  has_bible: boolean;
  ready_for_storyboard: boolean;
  characters_total: number;
  characters_with_refs: number;
  characters_locked: number;
  environments_total: number;
  environments_with_refs: number;
  environments_locked: number;
  props_total: number;
  props_locked: number;
  missing: string[];
}

export interface ContinuityAuditResult {
  summary: { PASS: number; WARNING: number; FAIL: number; UNKNOWN: number };
  findings: {
    shot_id: string | null;
    asset_id: string | null;
    check: string;
    status: "PASS" | "WARNING" | "FAIL" | "UNKNOWN";
    message: string;
  }[];
}

export interface GlobalAssetItem {
  global_asset_id: string;
  version_id: string;
  version_number: number;
  asset_type: string;
  name: string;
  description: string;
  metadata: Record<string, unknown>;
  reference_images: string[];
  files: string[];
  tags: string[];
  created_at: string;
  updated_at: string;
  source_project_id: string | null;
  parent_version_id: string | null;
  content_hash: string;
  usage_count?: number;
}

export interface ProjectGlobalRef {
  ref_id: string;
  project_id: string;
  local_asset_id: string;
  global_asset_id: string;
  version_id: string;
  version_number: number;
  mode: "REFERENCE" | "FORK";
  project_role: string | null;
}

export interface SemanticObjectItem {
  object_id: string;
  semantic_type: string;
  display_name: string;
  category: string;
  position: number[];
  rotation: number[];
  dimensions: number[];
  lock_status: string;
  debug_color: string;
}

export interface SemanticCameraItem {
  camera_id: string;
  label: string;
  position: number[];
  target: number[];
  lens_mm: number;
  shot_type: string;
  orthographic?: boolean;
}

export interface SemanticSceneData {
  scene_id: string;
  project_id: string;
  environment_id: string;
  version: number;
  locked: boolean;
  objects: SemanticObjectItem[];
  cameras: SemanticCameraItem[];
  reference_assets: Record<string, string>;
  scene_manifest: Record<string, unknown>;
}

export interface SceneValidationResult {
  summary: { PASS: number; WARNING: number; FAIL: number; UNKNOWN: number };
  checks: { check: string; status: string; message: string }[];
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
