import { CoreApiClient } from "../services/apiClient";
import type {
  AssetItem,
  HealthStatus,
  JobRecord,
  ProjectDetail,
  ProjectSummary,
  RuntimeStatus,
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

  listProjects(): Promise<ProjectSummary[]> {
    return this.client.listProjects();
  }

  createProject(projectId: string, title: string, kind: "film" | "series" = "film"): Promise<ProjectSummary> {
    return this.client.createProject(projectId, title, kind);
  }

  getProjectDetail(projectId: string): Promise<ProjectDetail> {
    return this.client.getProjectDetail(projectId);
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
}
