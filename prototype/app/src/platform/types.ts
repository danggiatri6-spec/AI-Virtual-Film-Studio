import type {
  AssetItem,
  CastCharacter,
  CastResponse,
  CastScene,
  GenerationAttemptItem,
  HealthStatus,
  JobRecord,
  KeyframePlan,
  KeyframeRecommendation,
  ProjectDetail,
  ProjectSummary,
  ProductionPlan,
  ProviderSummary,
  RuntimeEnvironment,
  RuntimeStatus,
  ScriptAnalysis,
  ScriptDocument,
  ShotItem,
  ShotProductionDecision,
} from "../types/avfs";

export interface PlatformAdapter {
  readonly mode: RuntimeEnvironment;
  readonly isMock: boolean;
  init(): Promise<void>;
  getHealth(): Promise<HealthStatus>;
  getRuntimeStatus(): Promise<RuntimeStatus>;
  listProjects(query?: string): Promise<ProjectSummary[]>;
  createProject(projectId: string, title: string, kind?: "film" | "series"): Promise<ProjectSummary>;
  updateProject(
    projectId: string,
    payload: { title?: string; description?: string; expected_revision?: number }
  ): Promise<Record<string, unknown>>;
  deleteProject(projectId: string): Promise<{ deleted: boolean; project_id: string }>;
  getProjectDetail(projectId: string): Promise<ProjectDetail>;
  getScript(projectId: string): Promise<ScriptDocument>;
  saveScript(projectId: string, script: string, expectedRevision?: number): Promise<ScriptDocument>;
  analyzeScript(projectId: string, script?: string): Promise<JobRecord>;
  getAnalysis(projectId: string): Promise<ScriptAnalysis | null>;
  saveAnalysis(projectId: string, analysis: ScriptAnalysis): Promise<ScriptAnalysis>;
  getCast(projectId: string): Promise<CastResponse>;
  saveCast(
    projectId: string,
    payload: { characters: CastCharacter[]; scenes: CastScene[]; confirmed: boolean }
  ): Promise<{ saved: boolean; confirmed: boolean }>;
  registerProjectAsset(
    projectId: string,
    payload: { name: string; asset_type?: string; description?: string; source_path?: string }
  ): Promise<{ asset: AssetItem }>;
  generateShots(projectId: string): Promise<{ project_id: string; revision: number; shots: number }>;
  listShots(projectId: string): Promise<{ revision: number; shots: ShotItem[] }>;
  updateShot(
    projectId: string,
    shotId: string,
    payload: { description?: string; production_status?: string; expected_revision?: number }
  ): Promise<{ project_id: string; shot_id: string; revision: number }>;
  regenerateShot(projectId: string, shotId: string): Promise<JobRecord>;
  createProductionPlan(projectId: string): Promise<ProductionPlan>;
  getProductionPlan(projectId: string): Promise<ProductionPlan | null>;
  overrideShotDecision(
    projectId: string,
    shotId: string,
    payload: { user_override?: string | null; confirmed?: boolean }
  ): Promise<{ decision: ShotProductionDecision; plan: ProductionPlan }>;
  executeProductionPlan(projectId: string): Promise<JobRecord>;
  listProviders(): Promise<ProviderSummary[]>;
  listGenerationAttempts(projectId: string): Promise<GenerationAttemptItem[]>;
  getShotKeyframes(
    projectId: string,
    shotId: string
  ): Promise<{ plan: KeyframePlan | null; recommendation: KeyframeRecommendation }>;
  planShotKeyframes(
    projectId: string,
    shotId: string,
    payload?: { strategy?: string; count?: number; timestamps?: number[] }
  ): Promise<KeyframePlan>;
  saveShotKeyframes(projectId: string, shotId: string, plan: KeyframePlan): Promise<KeyframePlan>;
  renderShotKeyframes(
    projectId: string,
    shotId: string,
    payload?: { keyframe_id?: string; build_preview?: boolean }
  ): Promise<{ plan: KeyframePlan; preview?: Record<string, unknown> | null }>;
  generateVideoFromKeyframes(
    projectId: string,
    shotId: string,
    payload?: { provider_id?: string; prompt?: string }
  ): Promise<{ job: JobRecord; adapted: Record<string, unknown> }>;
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
