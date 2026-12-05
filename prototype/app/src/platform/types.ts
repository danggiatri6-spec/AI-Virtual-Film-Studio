import type {
  AssetItem,
  HealthStatus,
  JobRecord,
  ProjectDetail,
  ProjectSummary,
  RuntimeEnvironment,
  RuntimeStatus,
} from "../types/avfs";

export interface PlatformAdapter {
  readonly mode: RuntimeEnvironment;
  readonly isMock: boolean;
  init(): Promise<void>;
  getHealth(): Promise<HealthStatus>;
  getRuntimeStatus(): Promise<RuntimeStatus>;
  listProjects(): Promise<ProjectSummary[]>;
  createProject(projectId: string, title: string, kind?: "film" | "series"): Promise<ProjectSummary>;
  getProjectDetail(projectId: string): Promise<ProjectDetail>;
  importScript(projectId: string, script: string, expectedRevision?: number): Promise<Record<string, unknown>>;
  listAssets(assetType?: string): Promise<AssetItem[]>;
  listJobs(projectId?: string): Promise<JobRecord[]>;
  getJob(jobId: string): Promise<JobRecord>;
  submitPreview(projectId: string): Promise<JobRecord>;
  submitFinalRender(projectId: string): Promise<JobRecord>;
  cancelJob(jobId: string): Promise<JobRecord>;
  retryJob(jobId: string): Promise<JobRecord>;
  resolveMediaUrl(relativePath: string): string;
  restartLocalCore?(): Promise<void>;
}
