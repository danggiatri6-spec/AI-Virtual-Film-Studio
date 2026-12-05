import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { JobStatusBanner } from "../components/JobStatusBanner";
import { CreateProjectModal } from "../features/projects/CreateProjectModal";
import { useStudioStore } from "../stores/studioStore";

export function MyWorksPage() {
  const { adapter, mode, selectedProjectId, setSelectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);

  const projectsQuery = useQuery({
    queryKey: ["projects", mode],
    queryFn: () => adapter.listProjects(),
  });

  const detailQuery = useQuery({
    queryKey: ["project-detail", mode, selectedProjectId],
    queryFn: () => adapter.getProjectDetail(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const jobsQuery = useQuery({
    queryKey: ["jobs", mode, selectedProjectId],
    queryFn: () => adapter.listJobs(selectedProjectId || undefined),
    refetchInterval: 1500,
  });

  const createMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => adapter.createProject(id, title, "film"),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["projects", mode] });
      setSelectedProjectId(created.id);
      setModalOpen(false);
    },
  });

  const renderMutation = useMutation({
    mutationFn: (pid: string) => adapter.submitFinalRender(pid),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs", mode] }),
  });

  const retryMutation = useMutation({
    mutationFn: (jid: string) => adapter.retryJob(jid),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs", mode] }),
  });

  const cancelMutation = useMutation({
    mutationFn: (jid: string) => adapter.cancelJob(jid),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs", mode] }),
  });

  const projects = projectsQuery.data ?? [];
  const jobs = jobsQuery.data ?? [];
  const detail = detailQuery.data;

  const latestVideoUrl = (() => {
    const succeeded = jobs.find((j) => j.status === "succeeded" && j.result);
    const inner = (succeeded?.result?.result as Record<string, unknown> | undefined) ?? succeeded?.result;
    const mp4 = typeof inner?.mp4 === "string" ? inner.mp4 : null;
    if (!mp4 || !selectedProjectId) return null;
    const filename = mp4.split(/[\\/]/).pop();
    return filename ? adapter.resolveMediaUrl(`/api/projects/${selectedProjectId}/renders/final/${filename}`) : null;
  })();

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>我的作品</h1>
          <p className="avfs-muted">创建、打开并管理你的 AI 短剧项目。</p>
        </div>
        <button type="button" className="avfs-btn avfs-btn-primary" onClick={() => setModalOpen(true)}>
          + 新建作品
        </button>
      </header>

      <div className="avfs-works-grid">
        <section className="avfs-card">
          <h2>项目列表</h2>
          {projectsQuery.isLoading && <p>正在加载项目...</p>}
          {projectsQuery.isError && <p className="avfs-error-text">无法读取项目列表，请检查后端连接。</p>}
          {!projectsQuery.isLoading && projects.length === 0 && (
            <p className="avfs-muted">还没有作品，点击右上角「新建作品」开始创作。</p>
          )}
          <ul className="avfs-project-list">
            {projects.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  className={`avfs-project-item ${selectedProjectId === p.id ? "selected" : ""}`}
                  onClick={() => setSelectedProjectId(p.id)}
                >
                  <span className="avfs-project-title">{p.title || p.id}</span>
                  <span className="avfs-badge">{p.kind === "series" ? "剧集" : "短剧"}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="avfs-card">
          {!selectedProjectId ? (
            <div className="avfs-empty-stage">
              <h3>选择一个作品查看详情</h3>
              <p className="avfs-muted">打开项目后可以查看分场概览、视频预览以及生成任务进度。</p>
            </div>
          ) : (
            <div className="avfs-detail-stage">
              <div className="avfs-detail-head">
                <div>
                  <h2>{detail?.title || selectedProjectId}</h2>
                  <p className="avfs-muted">
                    版本 rev {detail?.revision ?? "-"} · {detail?.scene_count ?? 0} 场 · {detail?.shot_count ?? 0} 个镜头 ·{" "}
                    {detail?.duration ?? 0} 秒
                  </p>
                </div>
                <div className="avfs-detail-actions">
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-secondary"
                    onClick={() => setActiveTab("shots")}
                  >
                    进入镜头与成片
                  </button>
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-primary"
                    disabled={renderMutation.isPending}
                    onClick={() => renderMutation.mutate(selectedProjectId)}
                  >
                    {renderMutation.isPending ? "提交中..." : "生成成片"}
                  </button>
                </div>
              </div>

              <div className="avfs-preview-box">
                {latestVideoUrl ? (
                  <video src={latestVideoUrl} controls className="avfs-video-player" />
                ) : (
                  <div className="avfs-video-placeholder">暂无成片视频，点击「生成成片」开始渲染</div>
                )}
              </div>

              <h3>任务进度</h3>
              <div className="avfs-job-list">
                {jobs.length === 0 ? (
                  <p className="avfs-muted">当前项目暂无制作任务。</p>
                ) : (
                  jobs.slice(0, 5).map((job) => (
                    <JobStatusBanner
                      key={job.job_id}
                      job={job}
                      onRetry={(jid) => retryMutation.mutate(jid)}
                      onCancel={(jid) => cancelMutation.mutate(jid)}
                    />
                  ))
                )}
              </div>
            </div>
          )}
        </section>
      </div>

      <CreateProjectModal
        open={modalOpen}
        isSubmitting={createMutation.isPending}
        errorMessage={createMutation.error instanceof Error ? createMutation.error.message : null}
        onClose={() => setModalOpen(false)}
        onCreate={(id, title) => createMutation.mutate({ id, title })}
      />
    </div>
  );
}
