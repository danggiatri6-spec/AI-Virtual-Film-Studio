import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { JobStatusBanner } from "../components/JobStatusBanner";
import { useStudioStore } from "../stores/studioStore";

export function ShotsAndFilmPage() {
  const { adapter, mode, selectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [editingShotId, setEditingShotId] = useState<string | null>(null);
  const [editDesc, setEditDesc] = useState("");

  const shotsQuery = useQuery({
    queryKey: ["shots", mode, selectedProjectId],
    queryFn: () => adapter.listShots(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const jobsQuery = useQuery({
    queryKey: ["jobs", mode, selectedProjectId],
    queryFn: () => adapter.listJobs(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
    refetchInterval: 1500,
  });

  const generateShotsMutation = useMutation({
    mutationFn: () => adapter.generateShots(selectedProjectId!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["shots", mode, selectedProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["project-detail", mode, selectedProjectId] });
    },
  });

  const updateShotMutation = useMutation({
    mutationFn: ({ shotId, description }: { shotId: string; description: string }) =>
      adapter.updateShot(selectedProjectId!, shotId, {
        description,
        expected_revision: shotsQuery.data?.revision,
      }),
    onSuccess: () => {
      setEditingShotId(null);
      void queryClient.invalidateQueries({ queryKey: ["shots", mode, selectedProjectId] });
    },
  });

  const regenShotMutation = useMutation({
    mutationFn: (shotId: string) => adapter.regenerateShot(selectedProjectId!, shotId),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const renderFinalMutation = useMutation({
    mutationFn: () => adapter.submitFinalRender(selectedProjectId!),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["jobs"] }),
  });

  if (!selectedProjectId) {
    return (
      <div className="avfs-page">
        <header className="avfs-page-header">
          <div>
            <h1>镜头与成片</h1>
            <p className="avfs-muted">请先在「我的作品」中选择一个项目。</p>
          </div>
        </header>
        <div className="avfs-card">
          <button type="button" className="avfs-btn avfs-btn-primary" onClick={() => setActiveTab("works")}>
            前往我的作品
          </button>
        </div>
      </div>
    );
  }

  const shots = shotsQuery.data?.shots ?? [];
  const jobs = jobsQuery.data ?? [];

  const latestVideoUrl = (() => {
    const succeeded = jobs.find((j) => j.status === "succeeded" && j.result);
    const inner = (succeeded?.result?.result as Record<string, unknown> | undefined) ?? succeeded?.result;
    const mp4 = typeof inner?.mp4 === "string" ? inner.mp4 : null;
    if (!mp4) return null;
    const filename = mp4.split(/[\\/]/).pop();
    return filename ? adapter.resolveMediaUrl(`/api/projects/${selectedProjectId}/renders/final/${filename}`) : null;
  })();

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>镜头与成片</h1>
          <p className="avfs-muted">将已确认的剧本转化为结构化镜头清单，可编辑镜头描述并生成成片视频。</p>
        </div>
        <div className="avfs-detail-actions">
          <button
            type="button"
            className="avfs-btn avfs-btn-secondary"
            disabled={generateShotsMutation.isPending}
            onClick={() => generateShotsMutation.mutate()}
          >
            {generateShotsMutation.isPending ? "生成中..." : "从剧本生成镜头"}
          </button>
          <button
            type="button"
            className="avfs-btn avfs-btn-primary"
            disabled={renderFinalMutation.isPending}
            onClick={() => renderFinalMutation.mutate()}
          >
            {renderFinalMutation.isPending ? "提交中..." : "生成成片"}
          </button>
        </div>
      </header>

      {generateShotsMutation.isError && (
        <div className="avfs-error-box" style={{ marginBottom: 12 }}>
          <span>
            {generateShotsMutation.error instanceof Error
              ? generateShotsMutation.error.message
              : "生成镜头失败"}
          </span>
        </div>
      )}

      <div className="avfs-works-grid">
        <section className="avfs-card">
          <h2>镜头清单 ({shots.length})</h2>
          <div className="avfs-job-list">
            {shots.map((sh) => (
              <div key={sh.shot_id} className="avfs-job-card">
                <div className="avfs-job-head">
                  <strong>{sh.shot_id}</strong>
                  <span className="avfs-badge">
                    {sh.scene_id} · {sh.start}s–{sh.end}s
                  </span>
                </div>
                <div className="avfs-item-sub" style={{ margin: "4px 0" }}>
                  出场人物：{sh.actors.join("、") || "无"} · 状态：{sh.production_status}
                  {sh.story_beat ? ` · 来源段落：${sh.story_beat}` : ""}
                </div>
                {editingShotId === sh.shot_id ? (
                  <div className="avfs-detail-actions" style={{ marginTop: 6 }}>
                    <input
                      type="text"
                      className="avfs-inline-input"
                      value={editDesc}
                      onChange={(e) => setEditDesc(e.target.value)}
                    />
                    <button
                      type="button"
                      className="avfs-btn avfs-btn-primary"
                      onClick={() => updateShotMutation.mutate({ shotId: sh.shot_id, description: editDesc })}
                    >
                      保存
                    </button>
                    <button
                      type="button"
                      className="avfs-btn avfs-btn-secondary"
                      onClick={() => setEditingShotId(null)}
                    >
                      取消
                    </button>
                  </div>
                ) : (
                  <div className="avfs-job-head" style={{ marginTop: 6, alignItems: "center" }}>
                    <span>{sh.description}</span>
                    <div className="avfs-detail-actions">
                      <button
                        type="button"
                        className="avfs-btn avfs-btn-secondary"
                        onClick={() => {
                          setEditingShotId(sh.shot_id);
                          setEditDesc(sh.description);
                        }}
                      >
                        编辑描述
                      </button>
                      <button
                        type="button"
                        className="avfs-btn avfs-btn-secondary"
                        onClick={() => regenShotMutation.mutate(sh.shot_id)}
                      >
                        重新生成
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>

        <section className="avfs-card">
          <h2>成片预览与任务进度</h2>
          <div className="avfs-preview-box">
            {latestVideoUrl ? (
              <video src={latestVideoUrl} controls className="avfs-video-player" />
            ) : (
              <div className="avfs-video-placeholder">点击右上角「生成成片」后在此播放视频</div>
            )}
          </div>
          <div className="avfs-job-list">
            {jobs.slice(0, 5).map((job) => (
              <JobStatusBanner
                key={job.job_id}
                job={job}
                onRetry={(jid) => void adapter.retryJob(jid)}
                onCancel={(jid) => void adapter.cancelJob(jid)}
              />
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
