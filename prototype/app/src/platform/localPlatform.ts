import { CoreApiClient } from "../services/apiClient";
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
  RuntimeStatus,
  SceneValidationResult,
  ScriptAnalysis,
  ScriptDocument,
  SemanticSceneData,
  ShotItem,
  ShotProductionDecision,
} from "../types/avfs";
import type { PlatformAdapter } from "./types";

export class LocalPlatform implements PlatformAdapter {
  readonly mode = "local" as const;
  readonly isMock = false;
  private client: CoreApiClient;

  constructor(baseUrl = "", authToken: string | null = null) {
    this.client = new CoreApiClient(baseUrl, authToken);
  }

  async init(): Promise<void> {
    if (typeof window !== "undefined" && window.avfsDesktop) {
      const info = await window.avfsDesktop.getConnectionInfo();
      this.client.setConnection(info.baseUrl, info.authToken);
    }
  }

  async restartLocalCore(): Promise<void> {
    if (typeof window !== "undefined" && window.avfsDesktop) {
      const info = await window.avfsDesktop.restartCore();
      this.client.setConnection(info.baseUrl, info.authToken);
    }
  }

  getHealth(): Promise<HealthStatus> {
    return this.client.getHealth();
  }

  getRuntimeStatus(): Promise<RuntimeStatus> {
    return this.client.getRuntimeStatus();
  }

  listProjects(query?: string): Promise<ProjectSummary[]> {
    return this.client.listProjects(query);
  }

  createProject(projectId: string, title: string, kind: "film" | "series" = "film"): Promise<ProjectSummary> {
    return this.client.createProject(projectId, title, kind);
  }

  updateProject(
    projectId: string,
    payload: { title?: string; description?: string; expected_revision?: number }
  ): Promise<Record<string, unknown>> {
    return this.client.updateProject(projectId, payload);
  }

  deleteProject(projectId: string): Promise<{ deleted: boolean; project_id: string }> {
    return this.client.deleteProject(projectId);
  }

  getProjectDetail(projectId: string): Promise<ProjectDetail> {
    return this.client.getProjectDetail(projectId);
  }

  getScript(projectId: string): Promise<ScriptDocument> {
    return this.client.getScript(projectId);
  }

  saveScript(projectId: string, script: string, expectedRevision?: number): Promise<ScriptDocument> {
    return this.client.saveScript(projectId, script, expectedRevision);
  }

  analyzeScript(projectId: string, script?: string): Promise<JobRecord> {
    return this.client.analyzeScript(projectId, script);
  }

  getAnalysis(projectId: string): Promise<ScriptAnalysis | null> {
    return this.client.getAnalysis(projectId);
  }

  saveAnalysis(projectId: string, analysis: ScriptAnalysis): Promise<ScriptAnalysis> {
    return this.client.saveAnalysis(projectId, analysis);
  }

  getCast(projectId: string): Promise<CastResponse> {
    return this.client.getCast(projectId);
  }

  saveCast(
    projectId: string,
    payload: { characters: CastCharacter[]; scenes: CastScene[]; confirmed: boolean }
  ): Promise<{ saved: boolean; confirmed: boolean }> {
    return this.client.saveCast(projectId, payload);
  }

  registerProjectAsset(
    projectId: string,
    payload: { name: string; asset_type?: string; description?: string; source_path?: string }
  ): Promise<{ asset: AssetItem }> {
    return this.client.registerProjectAsset(projectId, payload);
  }

  generateShots(projectId: string): Promise<{ project_id: string; revision: number; shots: number }> {
    return this.client.generateShots(projectId);
  }

  listShots(projectId: string): Promise<{ revision: number; shots: ShotItem[] }> {
    return this.client.listShots(projectId);
  }

  updateShot(
    projectId: string,
    shotId: string,
    payload: { description?: string; production_status?: string; expected_revision?: number }
  ): Promise<{ project_id: string; shot_id: string; revision: number }> {
    return this.client.updateShot(projectId, shotId, payload);
  }

  regenerateShot(projectId: string, shotId: string): Promise<JobRecord> {
    return this.client.regenerateShot(projectId, shotId);
  }

  createProductionPlan(projectId: string): Promise<ProductionPlan> {
    return this.client.createProductionPlan(projectId);
  }

  getProductionPlan(projectId: string): Promise<ProductionPlan | null> {
    return this.client.getProductionPlan(projectId);
  }

  overrideShotDecision(
    projectId: string,
    shotId: string,
    payload: { user_override?: string | null; confirmed?: boolean }
  ): Promise<{ decision: ShotProductionDecision; plan: ProductionPlan }> {
    return this.client.overrideShotDecision(projectId, shotId, payload);
  }

  executeProductionPlan(projectId: string): Promise<JobRecord> {
    return this.client.executeProductionPlan(projectId);
  }

  listProviders(): Promise<ProviderSummary[]> {
    return this.client.listProviders();
  }

  listGenerationAttempts(projectId: string): Promise<GenerationAttemptItem[]> {
    return this.client.listGenerationAttempts(projectId);
  }

  getShotKeyframes(projectId: string, shotId: string) {
    return this.client.getShotKeyframes(projectId, shotId);
  }

  planShotKeyframes(
    projectId: string,
    shotId: string,
    payload?: { strategy?: string; count?: number; timestamps?: number[] }
  ) {
    return this.client.planShotKeyframes(projectId, shotId, payload);
  }

  saveShotKeyframes(projectId: string, shotId: string, plan: KeyframePlan) {
    return this.client.saveShotKeyframes(projectId, shotId, plan);
  }

  renderShotKeyframes(
    projectId: string,
    shotId: string,
    payload?: { keyframe_id?: string; build_preview?: boolean }
  ) {
    return this.client.renderShotKeyframes(projectId, shotId, payload);
  }

  generateVideoFromKeyframes(
    projectId: string,
    shotId: string,
    payload?: { provider_id?: string; prompt?: string }
  ) {
    return this.client.generateVideoFromKeyframes(projectId, shotId, payload);
  }

  importScript(projectId: string, script: string, expectedRevision?: number): Promise<Record<string, unknown>> {
    return this.client.importScript(projectId, script, expectedRevision);
  }

  listAssets(assetType?: string): Promise<AssetItem[]> {
    return this.client.listAssets(assetType);
  }

  listJobs(projectId?: string): Promise<JobRecord[]> {
    return this.client.listJobs(projectId);
  }

  getJob(jobId: string): Promise<JobRecord> {
    return this.client.getJob(jobId);
  }

  submitPreview(projectId: string): Promise<JobRecord> {
    return this.client.submitPreview(projectId);
  }

  submitFinalRender(projectId: string): Promise<JobRecord> {
    return this.client.submitFinalRender(projectId);
  }

  cancelJob(jobId: string): Promise<JobRecord> {
    return this.client.cancelJob(jobId);
  }

  retryJob(jobId: string): Promise<JobRecord> {
    return this.client.retryJob(jobId);
  }

  resolveMediaUrl(relativePath: string): string {
    return this.client.mediaUrl(relativePath);
  }

  getBible(projectId: string): Promise<{ bible: ProjectBible | null; readiness: BibleReadiness }> {
    return this.client.getBible(projectId);
  }

  extractBible(projectId: string, screenplayText?: string): Promise<{ bible: ProjectBible; readiness: BibleReadiness }> {
    return this.client.extractBible(projectId, screenplayText);
  }

  generateBibleReferences(
    projectId: string,
    payload?: { provider_id?: string; target_ids?: string[]; slots?: string[] }
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; generated: unknown[]; failed: unknown[] }> {
    return this.client.generateBibleReferences(projectId, payload);
  }

  updateBibleCharacter(
    projectId: string,
    characterId: string,
    updates: Partial<CharacterProfile>
  ): Promise<{ character: CharacterProfile; impacted_shots: string[]; bible: ProjectBible }> {
    return this.client.updateBibleCharacter(projectId, characterId, updates);
  }

  updateBibleEnvironment(
    projectId: string,
    environmentId: string,
    updates: Partial<EnvironmentProfile>
  ): Promise<{ environment: EnvironmentProfile; impacted_shots: string[]; bible: ProjectBible }> {
    return this.client.updateBibleEnvironment(projectId, environmentId, updates);
  }

  updateBibleProp(
    projectId: string,
    propId: string,
    updates: Partial<PropProfile>
  ): Promise<{ prop: PropProfile; bible: ProjectBible }> {
    return this.client.updateBibleProp(projectId, propId, updates);
  }

  lockBibleAssets(
    projectId: string,
    targetIds?: string[]
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; locked_ids: string[] }> {
    return this.client.lockBibleAssets(projectId, targetIds);
  }

  planStoryboardWithBibles(
    projectId: string,
    payload?: { screenplay_text?: string; allow_skip_review?: boolean }
  ): Promise<{ revision: number; audit: ContinuityAuditResult }> {
    return this.client.planStoryboardWithBibles(projectId, payload);
  }

  auditBibleContinuity(projectId: string): Promise<ContinuityAuditResult> {
    return this.client.auditBibleContinuity(projectId);
  }

  listGlobalAssets(params?: { q?: string; asset_type?: string; tags?: string; sort_by?: string }): Promise<GlobalAssetItem[]> {
    return this.client.listGlobalAssets(params);
  }

  getGlobalAssetDetail(globalAssetId: string): Promise<{ asset: GlobalAssetItem; versions: GlobalAssetItem[] }> {
    return this.client.getGlobalAssetDetail(globalAssetId);
  }

  publishToGlobalLibrary(projectId: string, localAssetId: string, tags?: string[]): Promise<{ global_version: GlobalAssetItem }> {
    return this.client.publishToGlobalLibrary(projectId, localAssetId, tags);
  }

  importGlobalAsset(
    projectId: string,
    payload: { global_asset_id: string; version_id?: string; mode: "REFERENCE" | "FORK"; project_role?: string }
  ): Promise<{ local_asset_id: string; bible: ProjectBible }> {
    return this.client.importGlobalAsset(projectId, payload);
  }

  listProjectGlobalRefs(projectId: string): Promise<ProjectGlobalRef[]> {
    return this.client.listProjectGlobalRefs(projectId);
  }

  listImageProviders(): Promise<ImageProviderSummary[]> {
    return this.client.listImageProviders();
  }

  selectBibleSlotVersion(
    projectId: string,
    payload: { owner_id: string; slot: string; version: number }
  ): Promise<{ bible: ProjectBible }> {
    return this.client.selectBibleSlotVersion(projectId, payload);
  }

  getSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData | null }> {
    return this.client.getSemanticScene(projectId);
  }

  composeSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }> {
    return this.client.composeSemanticScene(projectId);
  }

  renderSemanticSceneReferences(projectId: string): Promise<{ scene: SemanticSceneData; reference_assets: Record<string, string>; validation: SceneValidationResult }> {
    return this.client.renderSemanticSceneReferences(projectId);
  }

  updateSemanticObject(
    projectId: string,
    objectId: string,
    updates: { position?: number[]; rotation?: number[]; dimensions?: number[] }
  ): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }> {
    return this.client.updateSemanticObject(projectId, objectId, updates);
  }

  lockSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData }> {
    return this.client.lockSemanticScene(projectId);
  }

  newSemanticSceneVersion(projectId: string): Promise<{ scene: SemanticSceneData }> {
    return this.client.newSemanticSceneVersion(projectId);
  }

  validateSemanticScene(projectId: string): Promise<SceneValidationResult> {
    return this.client.validateSemanticScene(projectId);
  }
}
