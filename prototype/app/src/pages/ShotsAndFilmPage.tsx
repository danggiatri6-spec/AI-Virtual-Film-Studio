import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { JobStatusBanner } from "../components/JobStatusBanner";
import { KeyframeWorkspace } from "../components/KeyframeWorkspace";
import { useStudioStore } from "../stores/studioStore";
import type { DirectorMode } from "../types/avfs";

const MODE_LABELS: Record<DirectorMode, string> = {
  blender: "3D 精确制作",
  ai_video: "AI 视频生成",
  hybrid: "混合制作",
  external_import: "外部素材",
  manual_review: "需人工确认",
};

export function ShotsAndFilmPage() {
  const { adapter, mode, selectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [editingShotId, setEditingShotId] = useState<string | null>(null);
  const [editDesc, setEditDesc] = useState("");
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);

  const shotsQuery = useQuery({
    queryKey: ["shots", mode, selectedProjectId],
    queryFn: () => adapter.listShots(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const planQuery = useQuery({
    queryKey: ["production-plan", mode, selectedProjectId],
    queryFn: () => adapter.getProductionPlan(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const jobsQuery = useQuery({
    queryKey: ["jobs", mode, selectedProjectId],
    queryFn: () => adapter.listJobs(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
    refetchInterval: 1500,
  });

  const castQuery = useQuery({
    queryKey: ["cast", mode, selectedProjectId],
    queryFn: () => adapter.getCast(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const attemptsQuery = useQuery({
    queryKey: ["generation-attempts", mode, selectedProjectId],
    queryFn: () => adapter.listGenerationAttempts(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
    refetchInterval: 2500,
  });

  const bibleQuery = useQuery({
    queryKey: ["bible", mode, selectedProjectId],
    queryFn: () => adapter.getBible(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const auditQuery = useQuery({
    queryKey: ["bible-audit", mode, selectedProjectId],
    queryFn: () => adapter.auditBibleContinuity(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const generateShotsMutation = useMutation({
    mutationFn: () => adapter.generateShots(selectedProjectId!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["shots", mode, selectedProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["project-detail", mode, selectedProjectId] });
    },
  });

  const createPlanMutation = useMutation({
    mutationFn: () => adapter.createProductionPlan(selectedProjectId!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["production-plan", mode, selectedProjectId] });
    },
  });

  const overrideMutation = useMutation({
    mutationFn: ({ shotId, userOverride, confirmed }: { shotId: string; userOverride?: string; confirmed?: boolean }) =>
      adapter.overrideShotDecision(selectedProjectId!, shotId, {
        user_override: userOverride,
        confirmed,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["production-plan", mode, selectedProjectId] });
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

  const executePlanMutation = useMutation({
    mutationFn: () => adapter.executeProductionPlan(selectedProjectId!),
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
  const decisionsById = Object.fromEntries((planQuery.data?.decisions ?? []).map((d) => [d.shot_id, d]));

  const latestVideoUrl = (() => {
    const succeeded = jobs.find((j) => j.status === "succeeded" && j.result);
    const inner = (succeeded?.result?.result as Record<string, unknown> | undefined) ?? succeeded?.result;
    const mp4 = typeof inner?.mp4 === "string" ? inner.mp4 : null;
    if (!mp4) return null;
    const filename = mp4.split(/[\\/]/).pop();
    if (!filename) return null;
    const folder = succeeded?.job_type === "film_assembly" ? "assembly" : "final";
    return adapter.resolveMediaUrl(`/api/projects/${selectedProjectId}/renders/${folder}/${filename}`);
  })();

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>镜头与成片</h1>
          <p className="avfs-muted">
            生成镜头清单并由 AI 导演制定制作方案，确认后即可一键生成成片视频。
          </p>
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
            className="avfs-btn avfs-btn-secondary"
            disabled={createPlanMutation.isPending || shots.length === 0}
            onClick={() => createPlanMutation.mutate()}
          >
            {createPlanMutation.isPending ? "规划中..." : "AI 导演规划"}
          </button>
          <button
            type="button"
            className="avfs-btn avfs-btn-primary"
            disabled={executePlanMutation.isPending || shots.length === 0}
            onClick={() => executePlanMutation.mutate()}
          >
            {executePlanMutation.isPending ? "提交中..." : "生成成片"}
          </button>
        </div>
      </header>

      {executePlanMutation.isError && (
        <div className="avfs-error-box" style={{ marginBottom: 12 }}>
          <span>
            {executePlanMutation.error instanceof Error ? executePlanMutation.error.message : "提交制作失败"}
          </span>
        </div>
      )}

      {auditQuery.data && (
        <div className="avfs-card" style={{ marginBottom: 12 }}>
          <strong>资产连续性审计：</strong>
          <span className="avfs-muted" style={{ marginLeft: 8 }}>
            PASS {auditQuery.data.summary.PASS} · WARNING {auditQuery.data.summary.WARNING} · FAIL {auditQuery.data.summary.FAIL} · UNKNOWN {auditQuery.data.summary.UNKNOWN}
          </span>
        </div>
      )}

      <div className="avfs-works-grid">
        <section className="avfs-card">
          <h2>镜头与导演方案 ({shots.length})</h2>
          <div className="avfs-job-list">
            {shots.map((sh) => {
              const dec = decisionsById[sh.shot_id];
              return (
                <div key={sh.shot_id} className="avfs-job-card">
                  <div className="avfs-job-head">
                    <strong>{sh.shot_id}</strong>
                    <span className="avfs-badge">
                      {dec ? MODE_LABELS[dec.selected_mode] || dec.selected_mode : `${sh.start}s–${sh.end}s`}
                    </span>
                  </div>
                  <div className="avfs-item-sub" style={{ margin: "4px 0", display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                    <span>场景：{sh.scene_id} · 状态：{sh.production_status} · 人物：</span>
                    {sh.actors.length === 0 ? (
                      <span>无</span>
                    ) : (
                      sh.actors.map((aid) => {
                        const prof = bibleQuery.data?.bible?.characters.find(
                          (c) => c.actor_id.toLowerCase() === aid.toLowerCase() || c.character_id.toLowerCase() === aid.toLowerCase()
                        );
                        return (
                          <span
                            key={aid}
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 4,
                              padding: "1px 6px",
                              borderRadius: 4,
                              border: `1px solid ${prof?.system_marker_color || "#cbd5e1"}`,
                              fontSize: 12,
                            }}
                          >
                            <span
                              style={{
                                width: 8,
                                height: 8,
                                borderRadius: "50%",
                                background: prof?.system_marker_color || "#94a3b8",
                              }}
                            />
                            {prof ? `${prof.character_id} ${prof.name}` : aid}
                          </span>
                        );
                      })
                    )}
                  </div>
                  {dec && (
                    <div className="avfs-item-sub" style={{ marginBottom: 6 }}>
                      导演建议：{dec.decision_reason}
                      {dec.degraded_constraints.length > 0 && `（限制：${dec.degraded_constraints.join("；")}）`}
                    </div>
                  )}
                  {dec && (
                    <div className="avfs-detail-actions" style={{ marginBottom: 6 }}>
                      <select
                        className="avfs-inline-input"
                        style={{ width: "auto", marginTop: 0 }}
                        value={dec.selected_mode}
                        onChange={(e) =>
                          overrideMutation.mutate({
                            shotId: sh.shot_id,
                            userOverride: e.target.value,
                            confirmed: true,
                          })
                        }
                      >
                        <option value="blender">3D 精确制作</option>
                        <option value="ai_video">AI 视频生成</option>
                        <option value="hybrid">混合制作</option>
                        <option value="external_import">外部素材</option>
                        <option value="manual_review">需人工确认</option>
                      </select>
                      {dec.requires_confirmation && !dec.confirmed && (
                        <button
                          type="button"
                          className="avfs-btn avfs-btn-primary"
                          onClick={() => overrideMutation.mutate({ shotId: sh.shot_id, confirmed: true })}
                        >
                          确认方案
                        </button>
                      )}
                    </div>
                  )}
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
                          onClick={() => setSelectedShotId(sh.shot_id)}
                        >
                          关键帧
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
              );
            })}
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

          <h3 style={{ marginTop: 18 }}>角色参考信息</h3>
          {(castQuery.data?.characters ?? []).length === 0 ? (
            <p className="avfs-muted">暂无角色参考绑定。</p>
          ) : (
            <ul className="avfs-kv-list">
              {(castQuery.data?.characters ?? []).map((c) => (
                <li key={c.id}>
                  {c.name}：{c.description || "未填写描述"}（参考资产 {c.reference_asset_ids.length} 项）
                </li>
              ))}
            </ul>
          )}

          <h3 style={{ marginTop: 18 }}>生成历史</h3>
          {(attemptsQuery.data ?? []).length === 0 ? (
            <p className="avfs-muted">暂无 AI 视频生成记录。</p>
          ) : (
            <div className="avfs-job-list">
              {(attemptsQuery.data ?? []).slice(0, 6).map((att) => (
                <div key={att.attempt_id} className="avfs-job-card">
                  <div className="avfs-job-head">
                    <strong>{att.shot_id || "镜头生成"}</strong>
                    <span className="avfs-badge">{att.status === "succeeded" ? "成功" : "失败"}</span>
                  </div>
                  <div className="avfs-item-sub">
                    时长：{att.duration ?? "-"}s · 预计费用：
                    {att.estimated_cost !== null && att.estimated_cost !== undefined
                      ? `$${att.estimated_cost}`
                      : "无法可靠估算"}
                    {" · "}产物：{att.output_asset_ids.join(", ") || "无"}
                    {att.failure_reason ? ` · 失败原因：${att.failure_reason}` : ""}
                  </div>
                  {att.status === "failed" && att.shot_id && (
                    <div className="avfs-detail-actions" style={{ marginTop: 6 }}>
                      <button
                        type="button"
                        className="avfs-btn avfs-btn-secondary"
                        onClick={() => regenShotMutation.mutate(att.shot_id!)}
                      >
                        重试该镜头
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {selectedShotId && (
        <KeyframeWorkspace
          projectId={selectedProjectId}
          shotId={selectedShotId}
          shotDescription={shots.find((s) => s.shot_id === selectedShotId)?.description || selectedShotId}
        />
      )}
    </div>
  );
}
