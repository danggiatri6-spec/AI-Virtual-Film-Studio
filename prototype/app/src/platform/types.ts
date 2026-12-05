import type {
  AssetItem,
  BibleReadiness,
  CastCharacter,
  CastResponse,
  CastScene,
  CharacterProfile,
  ContinuityAuditResult,
  EnvironmentProfile,
  GenerationAttemptItem,
  GlobalAssetItem,
  HealthStatus,
  ImageProviderSummary,
  JobRecord,
  KeyframePlan,
  KeyframeRecommendation,
  ProjectBible,
  ProjectDetail,
  ProjectGlobalRef,
  ProjectSummary,
  ProductionPlan,
  PropProfile,
  ProviderSummary,
  RuntimeEnvironment,
  RuntimeStatus,
  SceneValidationResult,
  ScriptAnalysis,
  ScriptDocument,
  SemanticSceneData,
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
  getBible(projectId: string): Promise<{ bible: ProjectBible | null; readiness: BibleReadiness }>;
  extractBible(projectId: string, screenplayText?: string): Promise<{ bible: ProjectBible; readiness: BibleReadiness }>;
  generateBibleReferences(
    projectId: string,
    payload?: { provider_id?: string; target_ids?: string[]; slots?: string[] }
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; generated: unknown[]; failed: unknown[] }>;
  updateBibleCharacter(
    projectId: string,
    characterId: string,
    updates: Partial<CharacterProfile>
  ): Promise<{ character: CharacterProfile; impacted_shots: string[]; bible: ProjectBible }>;
  updateBibleEnvironment(
    projectId: string,
    environmentId: string,
    updates: Partial<EnvironmentProfile>
  ): Promise<{ environment: EnvironmentProfile; impacted_shots: string[]; bible: ProjectBible }>;
  updateBibleProp(
    projectId: string,
    propId: string,
    updates: Partial<PropProfile>
  ): Promise<{ prop: PropProfile; bible: ProjectBible }>;
  lockBibleAssets(
    projectId: string,
    targetIds?: string[]
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; locked_ids: string[] }>;
  planStoryboardWithBibles(
    projectId: string,
    payload?: { screenplay_text?: string; allow_skip_review?: boolean }
  ): Promise<{ revision: number; audit: ContinuityAuditResult }>;
  auditBibleContinuity(projectId: string): Promise<ContinuityAuditResult>;
  listGlobalAssets(params?: { q?: string; asset_type?: string; tags?: string; sort_by?: string }): Promise<GlobalAssetItem[]>;
  getGlobalAssetDetail(globalAssetId: string): Promise<{ asset: GlobalAssetItem; versions: GlobalAssetItem[] }>;
  publishToGlobalLibrary(projectId: string, localAssetId: string, tags?: string[]): Promise<{ global_version: GlobalAssetItem }>;
  importGlobalAsset(
    projectId: string,
    payload: { global_asset_id: string; version_id?: string; mode: "REFERENCE" | "FORK"; project_role?: string }
  ): Promise<{ local_asset_id: string; bible: ProjectBible }>;
  listProjectGlobalRefs(projectId: string): Promise<ProjectGlobalRef[]>;
  listImageProviders(): Promise<ImageProviderSummary[]>;
  selectBibleSlotVersion(
    projectId: string,
    payload: { owner_id: string; slot: string; version: number }
  ): Promise<{ bible: ProjectBible }>;
  getSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData | null }>;
  composeSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }>;
  renderSemanticSceneReferences(projectId: string): Promise<{ scene: SemanticSceneData; reference_assets: Record<string, string>; validation: SceneValidationResult }>;
  updateSemanticObject(
    projectId: string,
    objectId: string,
    updates: { position?: number[]; rotation?: number[]; dimensions?: number[] }
  ): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }>;
  lockSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData }>;
  newSemanticSceneVersion(projectId: string): Promise<{ scene: SemanticSceneData }>;
  validateSemanticScene(projectId: string): Promise<SceneValidationResult>;
}
