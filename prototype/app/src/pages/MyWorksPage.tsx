import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { JobStatusBanner } from "../components/JobStatusBanner";
import { CreateProjectModal } from "../features/projects/CreateProjectModal";
import { useStudioStore } from "../stores/studioStore";

export function MyWorksPage() {
  const { adapter, mode, selectedProjectId, setSelectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects", mode, searchQuery],
    queryFn: () => adapter.listProjects(searchQuery),
  });

  const detailQuery = useQuery({
    queryKey: ["project-detail", mode, selectedProjectId],
    queryFn: () => adapter.getProjectDetail(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  useEffect(() => {
    if (detailQuery.data) {
      setEditTitle(detailQuery.data.title || "");
      setEditDescription(detailQuery.data.description || "");
    }
  }, [detailQuery.data]);

  const jobsQuery = useQuery({
    queryKey: ["jobs", mode, selectedProjectId],
    queryFn: () => adapter.listJobs(selectedProjectId || undefined),
    refetchInterval: 1500,
    enabled: Boolean(selectedProjectId),
  });

  const createMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => adapter.createProject(id, title, "film"),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      setSelectedProjectId(created.id);
      setModalOpen(false);
    },
  });

  const updateMetaMutation = useMutation({
    mutationFn: () =>
      adapter.updateProject(selectedProjectId!, {
        title: editTitle,
        description: editDescription,
        expected_revision: detailQuery.data?.revision,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      queryClient.invalidateQueries({ queryKey: ["project-detail", mode, selectedProjectId] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (pid: string) => adapter.deleteProject(pid),
    onSuccess: (_, pid) => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      if (selectedProjectId === pid) setSelectedProjectId(null);
      setConfirmDeleteId(null);
    },
  });

  const renderMutation = useMutation({
    mutationFn: (pid: string) => adapter.submitFinalRender(pid),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const retryMutation = useMutation({
    mutationFn: (jid: string) => adapter.retryJob(jid),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const cancelMutation = useMutation({
    mutationFn: (jid: string) => adapter.cancelJob(jid),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs"] }),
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
          <p className="avfs-muted">创建或打开短剧项目。下一步：打开作品后前往「剧本创作」。</p>
        </div>
        <button type="button" className="avfs-btn avfs-btn-primary" onClick={() => setModalOpen(true)}>
          + 新建作品
        </button>
      </header>

      <div className="avfs-works-grid">
        <section className="avfs-card">
          <h2>项目列表</h2>
          <input
            type="search"
            className="avfs-search"
            placeholder="搜索作品名称或简介..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          {projectsQuery.isLoading && <p>正在加载项目...</p>}
          {projectsQuery.isError && <p className="avfs-error-text">无法读取项目列表，请检查后端连接。</p>}
          {!projectsQuery.isLoading && projects.length === 0 && (
            <p className="avfs-muted">没有匹配的作品，点击右上角「新建作品」开始创作。</p>
          )}
          <ul className="avfs-project-list">
            {projects.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  className={`avfs-project-item ${selectedProjectId === p.id ? "selected" : ""}`}
                  onClick={() => setSelectedProjectId(p.id)}
                >
                  <div>
                    <div className="avfs-project-title">{p.title || p.id}</div>
                    {p.updated_at && <div className="avfs-item-sub">最近编辑：{p.updated_at.slice(0, 16).replace("T", " ")}</div>}
                  </div>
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
              <p className="avfs-muted">打开项目后可编辑名称简介、编写剧本、管理角色场景并生成镜头。</p>
            </div>
          ) : (
            <div className="avfs-detail-stage">
              <div className="avfs-detail-head">
                <div>
                  <h2>{detail?.title || selectedProjectId}</h2>
                  <p className="avfs-muted">
                    版本 rev {detail?.revision ?? "-"} · {detail?.scene_count ?? 0} 场 · {detail?.shot_count ?? 0} 个镜头 ·{" "}
                    {detail?.duration ?? 0} 秒
                    {detail?.updated_at ? ` · 最近编辑 ${detail.updated_at.slice(0, 16).replace("T", " ")}` : ""}
                  </p>
                </div>
                <div className="avfs-detail-actions">
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-primary"
                    onClick={() => setActiveTab("script")}
                  >
                    下一步：编写剧本
                  </button>
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-secondary"
                    disabled={renderMutation.isPending}
                    onClick={() => renderMutation.mutate(selectedProjectId)}
                  >
                    {renderMutation.isPending ? "提交中..." : "生成成片"}
                  </button>
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-danger"
                    onClick={() => setConfirmDeleteId(selectedProjectId)}
                  >
                    删除
                  </button>
                </div>
              </div>

              <div className="avfs-meta-edit">
                <label className="avfs-field">
                  <span>作品名称</span>
                  <input type="text" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                </label>
                <label className="avfs-field">
                  <span>作品简介</span>
                  <input
                    type="text"
                    placeholder="一句话描述故事梗概..."
                    value={editDescription}
                    onChange={(e) => setEditDescription(e.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="avfs-btn avfs-btn-secondary"
                  disabled={updateMetaMutation.isPending}
                  onClick={() => updateMetaMutation.mutate()}
                >
                  {updateMetaMutation.isPending ? "保存中..." : "保存作品信息"}
                </button>
                {updateMetaMutation.isSuccess && <span className="avfs-success-text">已保存</span>}
                {updateMetaMutation.isError && (
                  <span className="avfs-error-text">
                    {updateMetaMutation.error instanceof Error ? updateMetaMutation.error.message : "保存失败"}
                  </span>
                )}
              </div>

              <div className="avfs-preview-box">
                {latestVideoUrl ? (
                  <video src={latestVideoUrl} controls className="avfs-video-player" />
                ) : (
                  <div className="avfs-video-placeholder">暂无成片视频，完成剧本与镜头后可在此预览成片</div>
                )}
              </div>

              <h3>制作进度</h3>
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

      {confirmDeleteId && (
        <div className="avfs-modal-backdrop" role="dialog" aria-modal="true" aria-label="确认删除作品">
          <div className="avfs-modal">
            <h3>确认删除作品？</h3>
            <p className="avfs-muted">删除「{confirmDeleteId}」后将无法恢复项目文件。</p>
            <div className="avfs-modal-actions">
              <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => setConfirmDeleteId(null)}>
                取消
              </button>
              <button
                type="button"
                className="avfs-btn avfs-btn-danger"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(confirmDeleteId)}
              >
                {deleteMutation.isPending ? "删除中..." : "确认删除"}
              </button>
            </div>
          </div>
        </div>
      )}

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
