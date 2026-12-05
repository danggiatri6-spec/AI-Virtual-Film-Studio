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
  kind: "film" | "series" | "episode";
  revision?: number;
}

export interface ProjectDetail {
  project_id: string;
  revision: number;
  title: string;
  fps: number;
  duration: number;
  scene_count: number;
  shot_count: number;
  actor_count: number;
  film: Record<string, unknown>;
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
