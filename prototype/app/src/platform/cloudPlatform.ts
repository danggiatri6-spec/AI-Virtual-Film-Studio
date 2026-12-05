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

/**
 * CloudPlatform adapter:
 * - Connects to Cloud AVFS HTTPS API when `cloudBaseUrl` is configured.
 * - Uses deterministic Mock data in Phase 1 when no live cloud endpoint is provided.
 */
export class CloudPlatform implements PlatformAdapter {
  readonly mode = "cloud" as const;
  readonly isMock: boolean;
  private client: CoreApiClient | null;
  private mockProjects: ProjectSummary[] = [
    {
      id: "cloud_demo_short",
      title: "云端示例短剧：重逢",
      description: "示例项目（Cloud Mock）",
      kind: "film",
      revision: 1,
      updated_at: "2026-12-05T10:00:00Z",
    },
  ];
  private mockScripts: Record<string, string> = {};
  private mockAnalyses: Record<string, ScriptAnalysis> = {};
  private mockJobs: JobRecord[] = [
    {
      job_id: "cloud-job-001",
      project_id: "cloud_demo_short",
      episode_id: null,
      job_type: "blender_render",
      status: "succeeded",
      progress: 1.0,
      input_revision: 1,
      input_parameters: { mode: "final" },
      output_assets: ["cloud_demo_short_mp4"],
      error: null,
      attempt_count: 1,
      created_at: "2026-12-05T10:00:00Z",
      started_at: "2026-12-05T10:00:01Z",
      completed_at: "2026-12-05T10:00:05Z",
      result: { mode: "final" },
    },
  ];

  constructor(cloudBaseUrl?: string, authToken: string | null = null) {
    this.isMock = !cloudBaseUrl;
    this.client = cloudBaseUrl ? new CoreApiClient(cloudBaseUrl, authToken) : null;
  }

  async init(): Promise<void> {}

  async getHealth(): Promise<HealthStatus> {
    if (this.client) return this.client.getHealth();
    return { status: "ok", service: "avfs-cloud-mock", mode: "cloud", auth_required: true };
  }

  async getRuntimeStatus(): Promise<RuntimeStatus> {
    if (this.client) return this.client.getRuntimeStatus();
    return {
      mode: "cloud",
      projects_root: "cloud://workspace/default",
      blender_available: true,
      blender_path: "cloud-worker://blender-4.4",
      job_counts: {
        total: this.mockJobs.length,
        running: this.mockJobs.filter((j) => j.status === "running").length,
        queued: this.mockJobs.filter((j) => j.status === "queued").length,
        failed: this.mockJobs.filter((j) => j.status === "failed").length,
      },
      is_mock: true,
    };
  }

  async listProjects(query?: string): Promise<ProjectSummary[]> {
    if (this.client) return this.client.listProjects(query);
    const q = (query || "").trim().toLowerCase();
    return q
      ? this.mockProjects.filter((p) => p.id.toLowerCase().includes(q) || (p.title || "").toLowerCase().includes(q))
      : [...this.mockProjects];
  }

  async createProject(projectId: string, title: string, kind: "film" | "series" = "film"): Promise<ProjectSummary> {
    if (this.client) return this.client.createProject(projectId, title, kind);
    const created: ProjectSummary = {
      id: projectId,
      title: title || projectId,
      description: "",
      kind,
      revision: 1,
      updated_at: new Date().toISOString(),
    };
    this.mockProjects = [created, ...this.mockProjects];
    return created;
  }

  async updateProject(
    projectId: string,
    payload: { title?: string; description?: string; expected_revision?: number }
  ): Promise<Record<string, unknown>> {
    if (this.client) return this.client.updateProject(projectId, payload);
    this.mockProjects = this.mockProjects.map((p) =>
      p.id === projectId ? { ...p, ...payload, updated_at: new Date().toISOString() } : p
    );
    return { project_id: projectId, ...payload };
  }

  async deleteProject(projectId: string): Promise<{ deleted: boolean; project_id: string }> {
    if (this.client) return this.client.deleteProject(projectId);
    this.mockProjects = this.mockProjects.filter((p) => p.id !== projectId);
    return { deleted: true, project_id: projectId };
  }

  async getProjectDetail(projectId: string): Promise<ProjectDetail> {
    if (this.client) return this.client.getProjectDetail(projectId);
    const p = this.mockProjects.find((x) => x.id === projectId);
    return {
      project_id: projectId,
      revision: p?.revision ?? 1,
      title: p?.title ?? projectId,
      description: p?.description ?? "",
      updated_at: p?.updated_at ?? null,
      fps: 24,
      duration: 12,
      scene_count: 1,
      shot_count: 3,
      actor_count: 2,
      film: { id: projectId, title: p?.title ?? projectId, scenes: [] },
    };
  }

  async getScript(projectId: string): Promise<ScriptDocument> {
    if (this.client) return this.client.getScript(projectId);
    return { project_id: projectId, script: this.mockScripts[projectId] ?? "", updated_at: null, revision: 1 };
  }

  async saveScript(projectId: string, script: string, expectedRevision?: number): Promise<ScriptDocument> {
    if (this.client) return this.client.saveScript(projectId, script, expectedRevision);
    this.mockScripts[projectId] = script;
    return { project_id: projectId, script, updated_at: new Date().toISOString(), revision: 1 };
  }

  async analyzeScript(projectId: string, script?: string): Promise<JobRecord> {
    if (this.client) return this.client.analyzeScript(projectId, script);
    const j: JobRecord = {
      job_id: `cloud-ana-${Date.now()}`,
      project_id: projectId,
      episode_id: null,
      job_type: "script_analysis",
      status: "succeeded",
      progress: 1.0,
      input_revision: 1,
      input_parameters: {},
      output_assets: [],
      error: null,
      attempt_count: 1,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      completed_at: new Date().toISOString(),
      result: {},
    };
    this.mockJobs = [j, ...this.mockJobs];
    return j;
  }

  async getAnalysis(projectId: string): Promise<ScriptAnalysis | null> {
    if (this.client) return this.client.getAnalysis(projectId);
    return this.mockAnalyses[projectId] ?? null;
  }

  async saveAnalysis(projectId: string, analysis: ScriptAnalysis): Promise<ScriptAnalysis> {
    if (this.client) return this.client.saveAnalysis(projectId, analysis);
    this.mockAnalyses[projectId] = analysis;
    return analysis;
  }

  async getCast(projectId: string): Promise<CastResponse> {
    if (this.client) return this.client.getCast(projectId);
    return { project_id: projectId, revision: 1, characters: [], scenes: [], project_assets: [], confirmed: false };
  }

  async saveCast(
    projectId: string,
    payload: { characters: CastCharacter[]; scenes: CastScene[]; confirmed: boolean }
  ): Promise<{ saved: boolean; confirmed: boolean }> {
    if (this.client) return this.client.saveCast(projectId, payload);
    return { saved: true, confirmed: payload.confirmed };
  }

  async registerProjectAsset(
    projectId: string,
    payload: { name: string; asset_type?: string; description?: string; source_path?: string }
  ): Promise<{ asset: AssetItem }> {
    if (this.client) return this.client.registerProjectAsset(projectId, payload);
    return { asset: { asset_id: `mock_${Date.now()}`, asset_type: payload.asset_type || "character_reference", name: payload.name } };
  }

  async generateShots(projectId: string): Promise<{ project_id: string; revision: number; shots: number }> {
    if (this.client) return this.client.generateShots(projectId);
    return { project_id: projectId, revision: 2, shots: 1 };
  }

  async listShots(projectId: string): Promise<{ revision: number; shots: ShotItem[] }> {
    if (this.client) return this.client.listShots(projectId);
    return { revision: 1, shots: [] };
  }

  async updateShot(
    projectId: string,
    shotId: string,
    payload: { description?: string; production_status?: string; expected_revision?: number }
  ): Promise<{ project_id: string; shot_id: string; revision: number }> {
    if (this.client) return this.client.updateShot(projectId, shotId, payload);
    return { project_id: projectId, shot_id: shotId, revision: 2 };
  }

  async regenerateShot(projectId: string, shotId: string): Promise<JobRecord> {
    if (this.client) return this.client.regenerateShot(projectId, shotId);
    return this.submitPreview(projectId);
  }

  async createProductionPlan(projectId: string): Promise<ProductionPlan> {
    if (this.client) return this.client.createProductionPlan(projectId);
    return {
      project_id: projectId,
      revision: 1,
      decisions: [],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      planner_source: "cloud_mock",
    };
  }

  async getProductionPlan(projectId: string): Promise<ProductionPlan | null> {
    if (this.client) return this.client.getProductionPlan(projectId);
    return null;
  }

  async overrideShotDecision(
    projectId: string,
    shotId: string,
    payload: { user_override?: string | null; confirmed?: boolean }
  ): Promise<{ decision: ShotProductionDecision; plan: ProductionPlan }> {
    if (this.client) return this.client.overrideShotDecision(projectId, shotId, payload);
    throw new Error(`Cloud mock override not implemented for ${projectId}/${shotId} (${payload.user_override || ""})`);
  }

  async executeProductionPlan(projectId: string): Promise<JobRecord> {
    if (this.client) return this.client.executeProductionPlan(projectId);
    return this.submitFinalRender(projectId);
  }

  async listProviders(): Promise<ProviderSummary[]> {
    if (this.client) return this.client.listProviders();
    return [
      {
        provider_id: "mock",
        label: "云端模拟生成器",
        model_id: "mock-gen-v1",
        configured: true,
        is_mock: true,
        capabilities: { image_reference: "supported", character_reference: "unknown" },
      },
    ];
  }

  async listGenerationAttempts(projectId: string): Promise<GenerationAttemptItem[]> {
    if (this.client) return this.client.listGenerationAttempts(projectId);
    void projectId;
    return [];
  }

  async getShotKeyframes(
    projectId: string,
    shotId: string
  ): Promise<{ plan: KeyframePlan | null; recommendation: KeyframeRecommendation }> {
    if (this.client) return this.client.getShotKeyframes(projectId, shotId);
    return {
      plan: null,
      recommendation: {
        shot_id: shotId,
        recommended_count: 9,
        recommended_strategy: "uniform",
        reason: `Cloud Mock 推荐（${projectId}）`,
        user_overridden: false,
      },
    };
  }

  async planShotKeyframes(
    projectId: string,
    shotId: string,
    payload?: { strategy?: string; count?: number; timestamps?: number[] }
  ): Promise<KeyframePlan> {
    if (this.client) return this.client.planShotKeyframes(projectId, shotId, payload);
    throw new Error("Cloud mock keyframe planning not implemented");
  }

  async saveShotKeyframes(projectId: string, shotId: string, plan: KeyframePlan): Promise<KeyframePlan> {
    if (this.client) return this.client.saveShotKeyframes(projectId, shotId, plan);
    return plan;
  }

  async renderShotKeyframes(
    projectId: string,
    shotId: string,
    payload?: { keyframe_id?: string; build_preview?: boolean }
  ): Promise<{ plan: KeyframePlan; preview?: Record<string, unknown> | null }> {
    if (this.client) return this.client.renderShotKeyframes(projectId, shotId, payload);
    throw new Error("Cloud mock keyframe rendering not implemented");
  }

  async generateVideoFromKeyframes(
    projectId: string,
    shotId: string,
    payload?: { provider_id?: string; prompt?: string }
  ): Promise<{ job: JobRecord; adapted: Record<string, unknown> }> {
    if (this.client) return this.client.generateVideoFromKeyframes(projectId, shotId, payload);
    void shotId;
    void payload;
    return { job: await this.submitFinalRender(projectId), adapted: { selected_input_mode: "first_frame" } };
  }

  async importScript(projectId: string, script: string, expectedRevision?: number): Promise<Record<string, unknown>> {
    if (this.client) return this.client.importScript(projectId, script, expectedRevision);
    return { project_id: projectId, imported: true, line_count: script.split("\n").length, is_mock: true };
  }

  async listAssets(assetType?: string): Promise<AssetItem[]> {
    if (this.client) return this.client.listAssets(assetType);
    return [
      { asset_id: "cloud_demo_short_mp4", asset_type: "video", name: "云端示例成片", media_type: "video", source: "cloud_mock" },
    ];
  }

  async listJobs(projectId?: string): Promise<JobRecord[]> {
    if (this.client) return this.client.listJobs(projectId);
    return projectId ? this.mockJobs.filter((j) => j.project_id === projectId) : [...this.mockJobs];
  }

  async getJob(jobId: string): Promise<JobRecord> {
    if (this.client) return this.client.getJob(jobId);
    const found = this.mockJobs.find((j) => j.job_id === jobId);
    if (!found) throw new Error(`Cloud mock job '${jobId}' not found`);
    return found;
  }

  async submitPreview(projectId: string): Promise<JobRecord> {
    if (this.client) return this.client.submitPreview(projectId);
    const j: JobRecord = {
      job_id: `cloud-prev-${Date.now()}`,
      project_id: projectId,
      episode_id: null,
      job_type: "blender_render",
      status: "succeeded",
      progress: 1.0,
      input_revision: 1,
      input_parameters: { mode: "preview" },
      output_assets: [],
      error: null,
      attempt_count: 1,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      completed_at: new Date().toISOString(),
      result: { mode: "preview" },
    };
    this.mockJobs = [j, ...this.mockJobs];
    return j;
  }

  async submitFinalRender(projectId: string): Promise<JobRecord> {
    if (this.client) return this.client.submitFinalRender(projectId);
    const j: JobRecord = {
      job_id: `cloud-final-${Date.now()}`,
      project_id: projectId,
      episode_id: null,
      job_type: "blender_render",
      status: "succeeded",
      progress: 1.0,
      input_revision: 1,
      input_parameters: { mode: "final" },
      output_assets: ["cloud_demo_short_mp4"],
      error: null,
      attempt_count: 1,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      completed_at: new Date().toISOString(),
      result: { mode: "final" },
    };
    this.mockJobs = [j, ...this.mockJobs];
    return j;
  }

  async cancelJob(jobId: string): Promise<JobRecord> {
    if (this.client) return this.client.cancelJob(jobId);
    const j = await this.getJob(jobId);
    j.status = "cancelled";
    return { ...j };
  }

  async retryJob(jobId: string): Promise<JobRecord> {
    if (this.client) return this.client.retryJob(jobId);
    const j = await this.getJob(jobId);
    j.status = "succeeded";
    j.attempt_count += 1;
    return { ...j };
  }

  resolveMediaUrl(relativePath: string): string {
    return this.client ? this.client.mediaUrl(relativePath) : relativePath;
  }

  async getBible(projectId: string): Promise<{ bible: ProjectBible | null; readiness: BibleReadiness }> {
    if (this.client) return this.client.getBible(projectId);
    return {
      bible: null,
      readiness: {
        has_bible: false,
        ready_for_storyboard: false,
        characters_total: 0,
        characters_with_refs: 0,
        characters_locked: 0,
        environments_total: 0,
        environments_with_refs: 0,
        environments_locked: 0,
        props_total: 0,
        props_locked: 0,
        missing: ["Character Bible", "Environment Bible"],
      },
    };
  }

  async extractBible(projectId: string, screenplayText?: string): Promise<{ bible: ProjectBible; readiness: BibleReadiness }> {
    if (this.client) return this.client.extractBible(projectId, screenplayText);
    throw new Error("Cloud mock extractBible requires backend connection.");
  }

  async generateBibleReferences(
    projectId: string,
    payload?: { provider_id?: string; target_ids?: string[]; slots?: string[] }
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; generated: unknown[]; failed: unknown[] }> {
    if (this.client) return this.client.generateBibleReferences(projectId, payload);
    throw new Error("Cloud mock generateBibleReferences requires backend connection.");
  }

  async updateBibleCharacter(
    projectId: string,
    characterId: string,
    updates: Partial<CharacterProfile>
  ): Promise<{ character: CharacterProfile; impacted_shots: string[]; bible: ProjectBible }> {
    if (this.client) return this.client.updateBibleCharacter(projectId, characterId, updates);
    throw new Error("Cloud mock updateBibleCharacter requires backend connection.");
  }

  async updateBibleEnvironment(
    projectId: string,
    environmentId: string,
    updates: Partial<EnvironmentProfile>
  ): Promise<{ environment: EnvironmentProfile; impacted_shots: string[]; bible: ProjectBible }> {
    if (this.client) return this.client.updateBibleEnvironment(projectId, environmentId, updates);
    throw new Error("Cloud mock updateBibleEnvironment requires backend connection.");
  }

  async updateBibleProp(
    projectId: string,
    propId: string,
    updates: Partial<PropProfile>
  ): Promise<{ prop: PropProfile; bible: ProjectBible }> {
    if (this.client) return this.client.updateBibleProp(projectId, propId, updates);
    throw new Error("Cloud mock updateBibleProp requires backend connection.");
  }

  async lockBibleAssets(
    projectId: string,
    targetIds?: string[]
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; locked_ids: string[] }> {
    if (this.client) return this.client.lockBibleAssets(projectId, targetIds);
    throw new Error("Cloud mock lockBibleAssets requires backend connection.");
  }

  async planStoryboardWithBibles(
    projectId: string,
    payload?: { screenplay_text?: string; allow_skip_review?: boolean }
  ): Promise<{ revision: number; audit: ContinuityAuditResult }> {
    if (this.client) return this.client.planStoryboardWithBibles(projectId, payload);
    throw new Error("Cloud mock planStoryboardWithBibles requires backend connection.");
  }

  async auditBibleContinuity(projectId: string): Promise<ContinuityAuditResult> {
    if (this.client) return this.client.auditBibleContinuity(projectId);
    return { summary: { PASS: 0, WARNING: 0, FAIL: 0, UNKNOWN: 1 }, findings: [] };
  }

  async listGlobalAssets(params?: { q?: string; asset_type?: string; tags?: string; sort_by?: string }): Promise<GlobalAssetItem[]> {
    if (this.client) return this.client.listGlobalAssets(params);
    return [];
  }

  async getGlobalAssetDetail(globalAssetId: string): Promise<{ asset: GlobalAssetItem; versions: GlobalAssetItem[] }> {
    if (this.client) return this.client.getGlobalAssetDetail(globalAssetId);
    throw new Error("Cloud mock getGlobalAssetDetail requires backend connection.");
  }

  async publishToGlobalLibrary(projectId: string, localAssetId: string, tags?: string[]): Promise<{ global_version: GlobalAssetItem }> {
    if (this.client) return this.client.publishToGlobalLibrary(projectId, localAssetId, tags);
    throw new Error("Cloud mock publishToGlobalLibrary requires backend connection.");
  }

  async importGlobalAsset(
    projectId: string,
    payload: { global_asset_id: string; version_id?: string; mode: "REFERENCE" | "FORK"; project_role?: string }
  ): Promise<{ local_asset_id: string; bible: ProjectBible }> {
    if (this.client) return this.client.importGlobalAsset(projectId, payload);
    throw new Error("Cloud mock importGlobalAsset requires backend connection.");
  }

  async listProjectGlobalRefs(projectId: string): Promise<ProjectGlobalRef[]> {
    if (this.client) return this.client.listProjectGlobalRefs(projectId);
    return [];
  }

  async listImageProviders(): Promise<ImageProviderSummary[]> {
    if (this.client) return this.client.listImageProviders();
    return [
      { provider_id: "seedream", label: "火山方舟 Seedream", model: "doubao-seedream-4-0-250828", configured: false, is_mock: false, capabilities: {} },
      { provider_id: "qwen_image", label: "阿里云百炼 Qwen-Image", model: "qwen-image-3.0", configured: false, is_mock: false, capabilities: {} },
      { provider_id: "gemini", label: "Gemini Imagen", model: "gemini-2.5-flash-image", configured: false, is_mock: false, capabilities: {} },
      { provider_id: "mock", label: "Mock（仅测试占位）", model: "mock-image-v1", configured: true, is_mock: true, capabilities: {} },
    ];
  }

  async selectBibleSlotVersion(
    projectId: string,
    payload: { owner_id: string; slot: string; version: number }
  ): Promise<{ bible: ProjectBible }> {
    if (this.client) return this.client.selectBibleSlotVersion(projectId, payload);
    throw new Error("Cloud mock selectBibleSlotVersion requires backend connection.");
  }

  async getSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData | null }> {
    if (this.client) return this.client.getSemanticScene(projectId);
    return { scene: null };
  }

  async composeSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }> {
    if (this.client) return this.client.composeSemanticScene(projectId);
    throw new Error("Cloud mock composeSemanticScene requires backend connection.");
  }

  async renderSemanticSceneReferences(projectId: string): Promise<{ scene: SemanticSceneData; reference_assets: Record<string, string>; validation: SceneValidationResult }> {
    if (this.client) return this.client.renderSemanticSceneReferences(projectId);
    throw new Error("Cloud mock renderSemanticSceneReferences requires backend connection.");
  }

  async updateSemanticObject(
    projectId: string,
    objectId: string,
    updates: { position?: number[]; rotation?: number[]; dimensions?: number[] }
  ): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }> {
    if (this.client) return this.client.updateSemanticObject(projectId, objectId, updates);
    throw new Error("Cloud mock updateSemanticObject requires backend connection.");
  }

  async lockSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData }> {
    if (this.client) return this.client.lockSemanticScene(projectId);
    throw new Error("Cloud mock lockSemanticScene requires backend connection.");
  }

  async newSemanticSceneVersion(projectId: string): Promise<{ scene: SemanticSceneData }> {
    if (this.client) return this.client.newSemanticSceneVersion(projectId);
    throw new Error("Cloud mock newSemanticSceneVersion requires backend connection.");
  }

  async validateSemanticScene(projectId: string): Promise<SceneValidationResult> {
    if (this.client) return this.client.validateSemanticScene(projectId);
    return { summary: { PASS: 0, WARNING: 0, FAIL: 0, UNKNOWN: 1 }, checks: [] };
  }
}
