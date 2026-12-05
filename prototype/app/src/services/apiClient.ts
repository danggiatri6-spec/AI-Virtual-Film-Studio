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

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status = 500, code = "API_ERROR") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export class CoreApiClient {
  private baseUrl: string;
  private authToken: string | null;

  constructor(baseUrl = "", authToken: string | null = null) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.authToken = authToken;
  }

  setConnection(baseUrl: string, authToken: string | null = null): void {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.authToken = authToken;
  }

  getBaseUrl(): string {
    return this.baseUrl;
  }

  mediaUrl(relativePath: string): string {
    const clean = relativePath.startsWith("/") ? relativePath : `/${relativePath}`;
    const url = `${this.baseUrl}${clean}`;
    if (!this.authToken) return url;
    const sep = url.includes("?") ? "&" : "?";
    return `${url}${sep}token=${encodeURIComponent(this.authToken)}`;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...(init.headers as Record<string, string> | undefined),
    };
    if (this.authToken) {
      headers["Authorization"] = `Bearer ${this.authToken}`;
    }

    const res = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    const text = await res.text();
    let data: Record<string, unknown> = {};
    try {
      data = text ? (JSON.parse(text) as Record<string, unknown>) : {};
    } catch {
      data = { error: text || res.statusText };
    }
    if (!res.ok) {
      const msg = typeof data.error === "string" ? data.error : `请求失败 (${res.status})`;
      const code = typeof data.code === "string" ? data.code : `HTTP_${res.status}`;
      throw new ApiError(msg, res.status, code);
    }
    return data as T;
  }

  getHealth(): Promise<HealthStatus> {
    return this.request<HealthStatus>("/api/health");
  }

  getRuntimeStatus(): Promise<RuntimeStatus> {
    return this.request<RuntimeStatus>("/api/runtime");
  }

  async listProjects(query?: string): Promise<ProjectSummary[]> {
    const qs = query?.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
    const res = await this.request<{ projects: ProjectSummary[] }>(`/api/projects${qs}`);
    return res.projects ?? [];
  }

  createProject(projectId: string, title: string, kind: "film" | "series" = "film"): Promise<ProjectSummary> {
    return this.request<ProjectSummary>("/api/projects", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, title, kind }),
    });
  }

  updateProject(
    projectId: string,
    payload: { title?: string; description?: string; expected_revision?: number }
  ): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  deleteProject(projectId: string): Promise<{ deleted: boolean; project_id: string }> {
    return this.request<{ deleted: boolean; project_id: string }>(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: "DELETE",
    });
  }

  getProjectDetail(projectId: string): Promise<ProjectDetail> {
    return this.request<ProjectDetail>(`/api/projects/${encodeURIComponent(projectId)}`);
  }

  getScript(projectId: string): Promise<ScriptDocument> {
    return this.request<ScriptDocument>(`/api/projects/${encodeURIComponent(projectId)}/script`);
  }

  saveScript(projectId: string, script: string, expectedRevision?: number): Promise<ScriptDocument> {
    return this.request<ScriptDocument>(`/api/projects/${encodeURIComponent(projectId)}/script`, {
      method: "PUT",
      body: JSON.stringify({ script, expected_revision: expectedRevision }),
    });
  }

  analyzeScript(projectId: string, script?: string): Promise<JobRecord> {
    return this.request<JobRecord>(`/api/projects/${encodeURIComponent(projectId)}/analyze`, {
      method: "POST",
      body: JSON.stringify({ script }),
    });
  }

  async getAnalysis(projectId: string): Promise<ScriptAnalysis | null> {
    const res = await this.request<{ analysis: ScriptAnalysis | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/analysis`
    );
    return res.analysis;
  }

  async saveAnalysis(projectId: string, analysis: ScriptAnalysis): Promise<ScriptAnalysis> {
    const res = await this.request<{ analysis: ScriptAnalysis }>(
      `/api/projects/${encodeURIComponent(projectId)}/analysis`,
      {
        method: "PUT",
        body: JSON.stringify(analysis),
      }
    );
    return res.analysis;
  }

  getCast(projectId: string): Promise<CastResponse> {
    return this.request<CastResponse>(`/api/projects/${encodeURIComponent(projectId)}/cast`);
  }

  saveCast(
    projectId: string,
    payload: { characters: CastCharacter[]; scenes: CastScene[]; confirmed: boolean }
  ): Promise<{ saved: boolean; confirmed: boolean }> {
    return this.request<{ saved: boolean; confirmed: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/cast`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    );
  }

  registerProjectAsset(
    projectId: string,
    payload: { name: string; asset_type?: string; description?: string; source_path?: string }
  ): Promise<{ asset: AssetItem }> {
    return this.request<{ asset: AssetItem }>(`/api/projects/${encodeURIComponent(projectId)}/assets`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  generateShots(projectId: string): Promise<{ project_id: string; revision: number; shots: number }> {
    return this.request<{ project_id: string; revision: number; shots: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/generate`,
      {
        method: "POST",
        body: "{}",
      }
    );
  }

  async listShots(projectId: string): Promise<{ revision: number; shots: ShotItem[] }> {
    return this.request<{ revision: number; shots: ShotItem[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots`
    );
  }

  updateShot(
    projectId: string,
    shotId: string,
    payload: { description?: string; production_status?: string; expected_revision?: number }
  ): Promise<{ project_id: string; shot_id: string; revision: number }> {
    return this.request<{ project_id: string; shot_id: string; revision: number }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    );
  }

  regenerateShot(projectId: string, shotId: string): Promise<JobRecord> {
    return this.request<JobRecord>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}/regenerate`,
      {
        method: "POST",
        body: JSON.stringify({ backend: "auto" }),
      }
    );
  }

  async createProductionPlan(projectId: string): Promise<ProductionPlan> {
    const res = await this.request<{ plan: ProductionPlan }>(
      `/api/projects/${encodeURIComponent(projectId)}/director/plan`,
      { method: "POST", body: "{}" }
    );
    return res.plan;
  }

  async getProductionPlan(projectId: string): Promise<ProductionPlan | null> {
    const res = await this.request<{ plan: ProductionPlan | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/director/plan`
    );
    return res.plan;
  }

  overrideShotDecision(
    projectId: string,
    shotId: string,
    payload: { user_override?: string | null; confirmed?: boolean }
  ): Promise<{ decision: ShotProductionDecision; plan: ProductionPlan }> {
    return this.request<{ decision: ShotProductionDecision; plan: ProductionPlan }>(
      `/api/projects/${encodeURIComponent(projectId)}/director/plan/shots/${encodeURIComponent(shotId)}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    );
  }

  executeProductionPlan(projectId: string): Promise<JobRecord> {
    return this.request<JobRecord>(
      `/api/projects/${encodeURIComponent(projectId)}/director/execute`,
      { method: "POST", body: JSON.stringify({ backend: "auto", mode: "final" }) }
    );
  }

  async listProviders(): Promise<ProviderSummary[]> {
    const res = await this.request<{ providers: ProviderSummary[] }>("/api/providers");
    return res.providers ?? [];
  }

  async listGenerationAttempts(projectId: string): Promise<GenerationAttemptItem[]> {
    const res = await this.request<{ attempts: GenerationAttemptItem[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/generation-attempts`
    );
    return res.attempts ?? [];
  }

  getShotKeyframes(
    projectId: string,
    shotId: string
  ): Promise<{ plan: KeyframePlan | null; recommendation: KeyframeRecommendation }> {
    return this.request<{ plan: KeyframePlan | null; recommendation: KeyframeRecommendation }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}/keyframes`
    );
  }

  async planShotKeyframes(
    projectId: string,
    shotId: string,
    payload: { strategy?: string; count?: number; timestamps?: number[] } = {}
  ): Promise<KeyframePlan> {
    const res = await this.request<{ plan: KeyframePlan }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}/keyframes/plan`,
      { method: "POST", body: JSON.stringify(payload) }
    );
    return res.plan;
  }

  async saveShotKeyframes(projectId: string, shotId: string, plan: KeyframePlan): Promise<KeyframePlan> {
    const res = await this.request<{ plan: KeyframePlan }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}/keyframes`,
      { method: "PUT", body: JSON.stringify(plan) }
    );
    return res.plan;
  }

  async renderShotKeyframes(
    projectId: string,
    shotId: string,
    payload: { keyframe_id?: string; build_preview?: boolean } = {}
  ): Promise<{ plan: KeyframePlan; preview?: Record<string, unknown> | null }> {
    return this.request<{ plan: KeyframePlan; preview?: Record<string, unknown> | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}/keyframes/render`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  generateVideoFromKeyframes(
    projectId: string,
    shotId: string,
    payload: { provider_id?: string; prompt?: string } = {}
  ): Promise<{ job: JobRecord; adapted: Record<string, unknown> }> {
    return this.request<{ job: JobRecord; adapted: Record<string, unknown> }>(
      `/api/projects/${encodeURIComponent(projectId)}/shots/${encodeURIComponent(shotId)}/keyframes/generate-video`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  importScript(projectId: string, script: string, expectedRevision?: number): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>(`/api/projects/${encodeURIComponent(projectId)}/script`, {
      method: "POST",
      body: JSON.stringify({ script, expected_revision: expectedRevision }),
    });
  }

  async listAssets(assetType?: string): Promise<AssetItem[]> {
    const qs = assetType ? `?asset_type=${encodeURIComponent(assetType)}` : "";
    const res = await this.request<{ assets: AssetItem[] }>(`/api/assets${qs}`);
    return res.assets ?? [];
  }

  async listJobs(projectId?: string): Promise<JobRecord[]> {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    const res = await this.request<{ jobs: JobRecord[] }>(`/api/jobs${qs}`);
    return res.jobs ?? [];
  }

  getJob(jobId: string): Promise<JobRecord> {
    return this.request<JobRecord>(`/api/jobs/${encodeURIComponent(jobId)}`);
  }

  submitPreview(projectId: string): Promise<JobRecord> {
    return this.request<JobRecord>(`/api/projects/${encodeURIComponent(projectId)}/preview`, {
      method: "POST",
      body: JSON.stringify({ backend: "auto" }),
    });
  }

  submitFinalRender(projectId: string): Promise<JobRecord> {
    return this.request<JobRecord>(`/api/projects/${encodeURIComponent(projectId)}/final`, {
      method: "POST",
      body: JSON.stringify({ backend: "auto" }),
    });
  }

  cancelJob(jobId: string): Promise<JobRecord> {
    return this.request<JobRecord>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
      body: "{}",
    });
  }

  retryJob(jobId: string, forceReconcile = false): Promise<JobRecord> {
    return this.request<JobRecord>(`/api/jobs/${encodeURIComponent(jobId)}/retry`, {
      method: "POST",
      body: JSON.stringify({ force_reconcile: forceReconcile }),
    });
  }

  getBible(projectId: string): Promise<{ bible: ProjectBible | null; readiness: BibleReadiness }> {
    return this.request<{ bible: ProjectBible | null; readiness: BibleReadiness }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible`
    );
  }

  extractBible(projectId: string, screenplayText?: string): Promise<{ bible: ProjectBible; readiness: BibleReadiness }> {
    return this.request<{ bible: ProjectBible; readiness: BibleReadiness }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/extract`,
      { method: "POST", body: JSON.stringify({ screenplay_text: screenplayText || "" }) }
    );
  }

  generateBibleReferences(
    projectId: string,
    payload: { provider_id?: string; target_ids?: string[]; slots?: string[] } = {}
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; generated: unknown[]; failed: unknown[] }> {
    return this.request<{ bible: ProjectBible; readiness: BibleReadiness; generated: unknown[]; failed: unknown[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/generate-references`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  updateBibleCharacter(
    projectId: string,
    characterId: string,
    updates: Partial<CharacterProfile>
  ): Promise<{ character: CharacterProfile; impacted_shots: string[]; bible: ProjectBible }> {
    return this.request<{ character: CharacterProfile; impacted_shots: string[]; bible: ProjectBible }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/characters/${encodeURIComponent(characterId)}`,
      { method: "PUT", body: JSON.stringify(updates) }
    );
  }

  updateBibleEnvironment(
    projectId: string,
    environmentId: string,
    updates: Partial<EnvironmentProfile>
  ): Promise<{ environment: EnvironmentProfile; impacted_shots: string[]; bible: ProjectBible }> {
    return this.request<{ environment: EnvironmentProfile; impacted_shots: string[]; bible: ProjectBible }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/environments/${encodeURIComponent(environmentId)}`,
      { method: "PUT", body: JSON.stringify(updates) }
    );
  }

  updateBibleProp(
    projectId: string,
    propId: string,
    updates: Partial<PropProfile>
  ): Promise<{ prop: PropProfile; bible: ProjectBible }> {
    return this.request<{ prop: PropProfile; bible: ProjectBible }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/props/${encodeURIComponent(propId)}`,
      { method: "PUT", body: JSON.stringify(updates) }
    );
  }

  lockBibleAssets(
    projectId: string,
    targetIds?: string[]
  ): Promise<{ bible: ProjectBible; readiness: BibleReadiness; locked_ids: string[] }> {
    return this.request<{ bible: ProjectBible; readiness: BibleReadiness; locked_ids: string[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/lock`,
      { method: "POST", body: JSON.stringify({ target_ids: targetIds || null }) }
    );
  }

  planStoryboardWithBibles(
    projectId: string,
    payload: { screenplay_text?: string; allow_skip_review?: boolean } = {}
  ): Promise<{ revision: number; audit: ContinuityAuditResult }> {
    return this.request<{ revision: number; audit: ContinuityAuditResult }>(
      `/api/projects/${encodeURIComponent(projectId)}/storyboard/plan`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  auditBibleContinuity(projectId: string): Promise<ContinuityAuditResult> {
    return this.request<ContinuityAuditResult>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/audit`
    );
  }

  async listGlobalAssets(params: { q?: string; asset_type?: string; tags?: string; sort_by?: string } = {}): Promise<GlobalAssetItem[]> {
    const sp = new URLSearchParams();
    if (params.q) sp.set("q", params.q);
    if (params.asset_type) sp.set("asset_type", params.asset_type);
    if (params.tags) sp.set("tags", params.tags);
    if (params.sort_by) sp.set("sort_by", params.sort_by);
    const qs = sp.toString() ? `?${sp.toString()}` : "";
    const res = await this.request<{ assets: GlobalAssetItem[] }>(`/api/global-assets${qs}`);
    return res.assets ?? [];
  }

  getGlobalAssetDetail(globalAssetId: string): Promise<{ asset: GlobalAssetItem; versions: GlobalAssetItem[] }> {
    return this.request<{ asset: GlobalAssetItem; versions: GlobalAssetItem[] }>(
      `/api/global-assets/${encodeURIComponent(globalAssetId)}`
    );
  }

  publishToGlobalLibrary(projectId: string, localAssetId: string, tags?: string[]): Promise<{ global_version: GlobalAssetItem }> {
    return this.request<{ global_version: GlobalAssetItem }>(
      `/api/projects/${encodeURIComponent(projectId)}/global-assets/publish`,
      { method: "POST", body: JSON.stringify({ local_asset_id: localAssetId, tags }) }
    );
  }

  importGlobalAsset(
    projectId: string,
    payload: { global_asset_id: string; version_id?: string; mode: "REFERENCE" | "FORK"; project_role?: string }
  ): Promise<{ local_asset_id: string; bible: ProjectBible }> {
    return this.request<{ local_asset_id: string; bible: ProjectBible }>(
      `/api/projects/${encodeURIComponent(projectId)}/global-assets/import`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  async listProjectGlobalRefs(projectId: string): Promise<ProjectGlobalRef[]> {
    const res = await this.request<{ refs: ProjectGlobalRef[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/global-assets`
    );
    return res.refs ?? [];
  }

  async listImageProviders(): Promise<ImageProviderSummary[]> {
    const res = await this.request<{ providers: ImageProviderSummary[] }>("/api/image-providers");
    return res.providers ?? [];
  }

  selectBibleSlotVersion(
    projectId: string,
    payload: { owner_id: string; slot: string; version: number }
  ): Promise<{ bible: ProjectBible }> {
    return this.request<{ bible: ProjectBible }>(
      `/api/projects/${encodeURIComponent(projectId)}/bible/select-version`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  getSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData | null }> {
    return this.request<{ scene: SemanticSceneData | null }>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene`
    );
  }

  composeSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }> {
    return this.request<{ scene: SemanticSceneData; validation: SceneValidationResult }>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene/compose`,
      { method: "POST", body: "{}" }
    );
  }

  renderSemanticSceneReferences(projectId: string): Promise<{ scene: SemanticSceneData; reference_assets: Record<string, string>; validation: SceneValidationResult }> {
    return this.request<{ scene: SemanticSceneData; reference_assets: Record<string, string>; validation: SceneValidationResult }>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene/render-references`,
      { method: "POST", body: "{}" }
    );
  }

  updateSemanticObject(
    projectId: string,
    objectId: string,
    updates: { position?: number[]; rotation?: number[]; dimensions?: number[] }
  ): Promise<{ scene: SemanticSceneData; validation: SceneValidationResult }> {
    return this.request<{ scene: SemanticSceneData; validation: SceneValidationResult }>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene/objects/${encodeURIComponent(objectId)}`,
      { method: "PUT", body: JSON.stringify(updates) }
    );
  }

  lockSemanticScene(projectId: string): Promise<{ scene: SemanticSceneData }> {
    return this.request<{ scene: SemanticSceneData }>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene/lock`,
      { method: "POST", body: "{}" }
    );
  }

  newSemanticSceneVersion(projectId: string): Promise<{ scene: SemanticSceneData }> {
    return this.request<{ scene: SemanticSceneData }>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene/new-version`,
      { method: "POST", body: "{}" }
    );
  }

  validateSemanticScene(projectId: string): Promise<SceneValidationResult> {
    return this.request<SceneValidationResult>(
      `/api/projects/${encodeURIComponent(projectId)}/semantic-scene/validate`
    );
  }
}
