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

/**
 * CloudPlatform adapter:
 * - When `cloudBaseUrl` is configured, communicates with the Cloud AVFS HTTPS API.
 * - In Phase 1 (when no live cloud endpoint is provided), runs a deterministic Mock Cloud API
 *   to verify UI switching and interface contracts without claiming live cloud deployment.
 */
export class CloudPlatform implements PlatformAdapter {
  readonly mode = "cloud" as const;
  readonly isMock: boolean;
  private client: CoreApiClient | null;
  private mockProjects: ProjectSummary[] = [
    { id: "cloud_demo_short", title: "云端示例短剧：重逢", kind: "film", revision: 1 },
  ];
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

  async init(): Promise<void> {
    // Cloud mode never touches Electron IPC.
  }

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

  async listProjects(): Promise<ProjectSummary[]> {
    if (this.client) return this.client.listProjects();
    return [...this.mockProjects];
  }

  async createProject(projectId: string, title: string, kind: "film" | "series" = "film"): Promise<ProjectSummary> {
    if (this.client) return this.client.createProject(projectId, title, kind);
    const created: ProjectSummary = { id: projectId, title: title || projectId, kind, revision: 1 };
    this.mockProjects = [created, ...this.mockProjects];
    return created;
  }

  async getProjectDetail(projectId: string): Promise<ProjectDetail> {
    if (this.client) return this.client.getProjectDetail(projectId);
    const p = this.mockProjects.find((x) => x.id === projectId);
    return {
      project_id: projectId,
      revision: p?.revision ?? 1,
      title: p?.title ?? projectId,
      fps: 24,
      duration: 12,
      scene_count: 1,
      shot_count: 3,
      actor_count: 2,
      film: { id: projectId, title: p?.title ?? projectId, scenes: [] },
    };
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
}
