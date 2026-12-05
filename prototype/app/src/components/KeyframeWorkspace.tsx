import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useStudioStore } from "../stores/studioStore";
import type { KeyframePlan } from "../types/avfs";

interface KeyframeWorkspaceProps {
  projectId: string;
  shotId: string;
  shotDescription: string;
}

export function KeyframeWorkspace({ projectId, shotId, shotDescription }: KeyframeWorkspaceProps) {
  const { adapter, mode } = useStudioStore();
  const queryClient = useQueryClient();

  const kfQuery = useQuery({
    queryKey: ["shot-keyframes", mode, projectId, shotId],
    queryFn: () => adapter.getShotKeyframes(projectId, shotId),
  });

  const planMutation = useMutation({
    mutationFn: (payload: { strategy?: string; count?: number }) =>
      adapter.planShotKeyframes(projectId, shotId, payload),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["shot-keyframes", mode, projectId, shotId] }),
  });

  const saveMutation = useMutation({
    mutationFn: (updated: KeyframePlan) => adapter.saveShotKeyframes(projectId, shotId, updated),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["shot-keyframes", mode, projectId, shotId] }),
  });

  const renderMutation = useMutation({
    mutationFn: (payload: { keyframe_id?: string; build_preview?: boolean }) =>
      adapter.renderShotKeyframes(projectId, shotId, payload),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["shot-keyframes", mode, projectId, shotId] }),
  });

  const genVideoMutation = useMutation({
    mutationFn: () => adapter.generateVideoFromKeyframes(projectId, shotId, { prompt: shotDescription }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["jobs", mode, projectId] });
      void queryClient.invalidateQueries({ queryKey: ["generation-attempts", mode, projectId] });
    },
  });

  const plan = kfQuery.data?.plan ?? null;
  const rec = kfQuery.data?.recommendation;

  const updateTimestamp = (idx: number, nextTime: number) => {
    if (!plan) return;
    const nextKfs = [...plan.keyframes];
    nextKfs[idx] = { ...nextKfs[idx], timestamp: nextTime };
    saveMutation.mutate({ ...plan, keyframes: nextKfs, confirmed: false });
  };

  const addKeyframe = () => {
    if (!plan) return;
    const mid = Number((plan.duration / 2).toFixed(2));
    const nextKfs = [
      ...plan.keyframes,
      {
        keyframe_id: `kf-${plan.keyframes.length + 1}`,
        timestamp: mid,
        characters: [],
        scene_state: {},
        camera: {},
        asset_id: null,
      },
    ];
    saveMutation.mutate({ ...plan, keyframes: nextKfs, confirmed: false });
  };

  const removeKeyframe = (idx: number) => {
    if (!plan || plan.keyframes.length <= 2) return;
    const nextKfs = plan.keyframes.filter((_, i) => i !== idx);
    saveMutation.mutate({ ...plan, keyframes: nextKfs, confirmed: false });
  };

  return (
    <div className="avfs-card" style={{ marginTop: 16 }}>
      <div className="avfs-detail-head">
        <div>
          <h3>关键帧工作区 · {shotId}</h3>
          {rec && (
            <p className="avfs-muted">
              导演建议：{rec.recommended_count} 张关键帧（{rec.reason}）
            </p>
          )}
        </div>
        <div className="avfs-detail-actions">
          <button
            type="button"
            className="avfs-btn avfs-btn-secondary"
            disabled={planMutation.isPending}
            onClick={() =>
              planMutation.mutate({
                strategy: rec?.recommended_strategy || "uniform",
                count: rec?.recommended_count || 9,
              })
            }
          >
            {plan ? "重新规划关键帧" : "生成关键帧方案"}
          </button>
          {plan && (
            <>
              <button type="button" className="avfs-btn avfs-btn-secondary" onClick={addKeyframe}>
                + 添加关键帧
              </button>
              <button
                type="button"
                className="avfs-btn avfs-btn-secondary"
                disabled={renderMutation.isPending}
                onClick={() => renderMutation.mutate({ build_preview: true })}
              >
                {renderMutation.isPending ? "渲染中..." : "渲染关键帧与动作预览"}
              </button>
              <button
                type="button"
                className="avfs-btn avfs-btn-secondary"
                onClick={() => saveMutation.mutate({ ...plan, confirmed: true })}
              >
                {plan.confirmed ? "已确认关键帧" : "确认关键帧方案"}
              </button>
              <button
                type="button"
                className="avfs-btn avfs-btn-primary"
                disabled={genVideoMutation.isPending}
                onClick={() => genVideoMutation.mutate()}
              >
                {genVideoMutation.isPending ? "提交中..." : "生成 AI 视频"}
              </button>
            </>
          )}
        </div>
      </div>

      {plan && (
        <div className="avfs-job-list" style={{ marginTop: 12 }}>
          {plan.keyframes.map((kf, idx) => (
            <div key={kf.keyframe_id} className="avfs-job-card">
              <div className="avfs-job-head" style={{ alignItems: "center" }}>
                <strong>
                  {kf.keyframe_id} · {kf.characters.map((c) => c.semantic_description).join("；") || "场景状态"}
                </strong>
                <div className="avfs-detail-actions" style={{ alignItems: "center" }}>
                  <input
                    type="number"
                    step="0.25"
                    min="0"
                    max={plan.duration}
                    style={{ width: 72 }}
                    className="avfs-inline-input"
                    value={kf.timestamp}
                    onChange={(e) => updateTimestamp(idx, Number(e.target.value))}
                  />
                  <span>s</span>
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-secondary"
                    onClick={() => renderMutation.mutate({ keyframe_id: kf.keyframe_id, build_preview: false })}
                  >
                    重绘此帧
                  </button>
                  {plan.keyframes.length > 2 && (
                    <button
                      type="button"
                      className="avfs-btn avfs-btn-danger"
                      onClick={() => removeKeyframe(idx)}
                    >
                      删除
                    </button>
                  )}
                </div>
              </div>
              {kf.asset_id && (
                <img
                  src={adapter.resolveMediaUrl(`/api/assets/${kf.asset_id}/file`)}
                  alt={`${kf.keyframe_id} @ ${kf.timestamp}s`}
                  style={{ marginTop: 8, maxHeight: 120, borderRadius: 6 }}
                />
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
