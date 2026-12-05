import type { JobRecord } from "../types/avfs";

const STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  running: "制作中",
  succeeded: "已完成",
  failed: "制作失败",
  cancelled: "已取消",
};

interface JobStatusBannerProps {
  job: JobRecord;
  onRetry?: (jobId: string) => void;
  onCancel?: (jobId: string) => void;
}

export function JobStatusBanner({ job, onRetry, onCancel }: JobStatusBannerProps) {
  const pct = Math.round((job.progress || 0) * 100);
  const label = STATUS_LABELS[job.status] || job.status;

  return (
    <div className={`avfs-job-card status-${job.status}`} data-testid={`job-card-${job.job_id}`}>
      <div className="avfs-job-head">
        <strong>
          {job.job_type === "blender_render"
            ? "视频生成"
            : job.job_type === "script_analysis"
            ? "剧本分析"
            : job.job_type === "ai_video_generation"
            ? "AI 视频生成"
            : job.job_type}
        </strong>
        <span className="avfs-badge">{label}</span>
      </div>
      <div className="avfs-progress-track">
        <div className="avfs-progress-fill" style={{ width: `${pct}%` }} />
      </div>
      <div className="avfs-job-meta">
        <span>进度：{pct}%</span>
        <span>任务号：{job.job_id}</span>
      </div>
      {job.status === "failed" && job.error && (
        <div className="avfs-error-box">
          <span>失败原因：{job.error.message}</span>
          {onRetry && (
            <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => onRetry(job.job_id)}>
              重试任务
            </button>
          )}
        </div>
      )}
      {(job.status === "queued" || job.status === "running") && onCancel && (
        <div className="avfs-job-actions">
          <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => onCancel(job.job_id)}>
            取消
          </button>
        </div>
      )}
    </div>
  );
}
