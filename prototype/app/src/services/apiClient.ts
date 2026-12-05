import type {
  AssetItem,
  HealthStatus,
  JobRecord,
  ProjectDetail,
  ProjectSummary,
  RuntimeStatus,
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

  async listProjects(): Promise<ProjectSummary[]> {
    const res = await this.request<{ projects: ProjectSummary[] }>("/api/projects");
    return res.projects ?? [];
  }

  createProject(projectId: string, title: string, kind: "film" | "series" = "film"): Promise<ProjectSummary> {
    return this.request<ProjectSummary>("/api/projects", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, title, kind }),
    });
  }

  getProjectDetail(projectId: string): Promise<ProjectDetail> {
    return this.request<ProjectDetail>(`/api/projects/${encodeURIComponent(projectId)}`);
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
}
