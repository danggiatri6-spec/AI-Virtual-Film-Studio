import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { JobStatusBanner } from "../components/JobStatusBanner";
import { useStudioStore } from "../stores/studioStore";
import type { ScriptAnalysis } from "../types/avfs";

export function ScriptPage() {
  const { adapter, mode, selectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [scriptText, setScriptText] = useState("");
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [activeAnalysisJobId, setActiveAnalysisJobId] = useState<string | null>(null);
  const [localAnalysis, setLocalAnalysis] = useState<ScriptAnalysis | null>(null);
  const initializedRef = useRef<string | null>(null);

  const scriptQuery = useQuery({
    queryKey: ["script", mode, selectedProjectId],
    queryFn: () => adapter.getScript(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const analysisQuery = useQuery({
    queryKey: ["analysis", mode, selectedProjectId],
    queryFn: () => adapter.getAnalysis(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const jobQuery = useQuery({
    queryKey: ["analysis-job", mode, activeAnalysisJobId],
    queryFn: () => adapter.getJob(activeAnalysisJobId!),
    enabled: Boolean(activeAnalysisJobId),
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      return st === "succeeded" || st === "failed" || st === "cancelled" ? false : 600;
    },
  });

  useEffect(() => {
    if (scriptQuery.data && initializedRef.current !== `${mode}:${selectedProjectId}`) {
      setScriptText(scriptQuery.data.script || "");
      initializedRef.current = `${mode}:${selectedProjectId}`;
      setSaveState(scriptQuery.data.updated_at ? "saved" : "idle");
    }
  }, [scriptQuery.data, mode, selectedProjectId]);

  useEffect(() => {
    if (analysisQuery.data) {
      setLocalAnalysis(analysisQuery.data);
    } else {
      setLocalAnalysis(null);
    }
  }, [analysisQuery.data]);

  useEffect(() => {
    if (jobQuery.data?.status === "succeeded") {
      void queryClient.invalidateQueries({ queryKey: ["analysis", mode, selectedProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["cast", mode, selectedProjectId] });
    }
  }, [jobQuery.data?.status, mode, queryClient, selectedProjectId]);

  const saveMutation = useMutation({
    mutationFn: (text: string) => adapter.saveScript(selectedProjectId!, text),
    onMutate: () => {
      setSaveState("saving");
      setSaveError(null);
    },
    onSuccess: () => {
      setSaveState("saved");
      void queryClient.invalidateQueries({ queryKey: ["script", mode, selectedProjectId] });
    },
    onError: (err) => {
      setSaveState("error");
      setSaveError(err instanceof Error ? err.message : "保存失败");
    },
  });

  // Debounced auto-save
  useEffect(() => {
    if (!selectedProjectId || initializedRef.current !== `${mode}:${selectedProjectId}`) return;
    if (scriptText === (scriptQuery.data?.script ?? "")) return;
    const timer = setTimeout(() => {
      saveMutation.mutate(scriptText);
    }, 800);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scriptText, selectedProjectId]);

  const analyzeMutation = useMutation({
    mutationFn: async () => {
      await adapter.saveScript(selectedProjectId!, scriptText);
      return adapter.analyzeScript(selectedProjectId!, scriptText);
    },
    onSuccess: (job) => {
      setActiveAnalysisJobId(job.job_id);
      if (job.status === "succeeded") {
        void queryClient.invalidateQueries({ queryKey: ["analysis", mode, selectedProjectId] });
      }
    },
  });

  const confirmAnalysisMutation = useMutation({
    mutationFn: (updated: ScriptAnalysis) => adapter.saveAnalysis(selectedProjectId!, updated),
    onSuccess: (saved) => {
      setLocalAnalysis(saved);
      void queryClient.invalidateQueries({ queryKey: ["analysis", mode, selectedProjectId] });
    },
  });

  const handleFileImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const content = await file.text();
    setScriptText(content);
    saveMutation.mutate(content);
  };

  if (!selectedProjectId) {
    return (
      <div className="avfs-page">
        <header className="avfs-page-header">
          <div>
            <h1>剧本创作</h1>
            <p className="avfs-muted">请先在「我的作品」中选择或新建一个项目。</p>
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

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>剧本创作</h1>
          <p className="avfs-muted">
            编写或粘贴故事剧本，支持自动保存。下一步：点击「开始剧本分析」，审核后再前往「角色与场景」。
          </p>
        </div>
        <div className="avfs-detail-actions">
          <label className="avfs-btn avfs-btn-secondary">
            导入文本文件
            <input type="file" accept=".txt,.md" hidden onChange={(e) => void handleFileImport(e)} />
          </label>
          <button
            type="button"
            className="avfs-btn avfs-btn-secondary"
            disabled={saveMutation.isPending}
            onClick={() => saveMutation.mutate(scriptText)}
          >
            手动保存
          </button>
          <button
            type="button"
            className="avfs-btn avfs-btn-primary"
            disabled={analyzeMutation.isPending || !scriptText.trim()}
            onClick={() => analyzeMutation.mutate()}
          >
            {analyzeMutation.isPending ? "分析提交中..." : "开始剧本分析"}
          </button>
        </div>
      </header>

      <div className="avfs-card">
        <div className="avfs-job-head" style={{ marginBottom: 8 }}>
          <span>当前作品：{selectedProjectId}</span>
          <span className="avfs-muted" data-testid="script-save-status">
            {saveState === "saving" && "正在保存..."}
            {saveState === "saved" && "已保存"}
            {saveState === "idle" && "等待输入"}
            {saveState === "error" && (
              <span className="avfs-error-text">
                保存失败（{saveError}）
                <button type="button" className="avfs-link-btn" onClick={() => saveMutation.mutate(scriptText)}>
                  重试
                </button>
              </span>
            )}
          </span>
        </div>
        <textarea
          className="avfs-textarea"
          rows={8}
          placeholder="例如：&#10;Maya sits on the sofa.&#10;Liam walks toward Maya.&#10;Maya and Liam embrace."
          value={scriptText}
          onChange={(e) => setScriptText(e.target.value)}
        />
      </div>

      {jobQuery.data && (
        <div style={{ marginTop: 14 }}>
          <JobStatusBanner job={jobQuery.data} onRetry={(jid) => void adapter.retryJob(jid)} />
        </div>
      )}

      {localAnalysis && (
        <div className="avfs-card" style={{ marginTop: 16 }}>
          <div className="avfs-detail-head">
            <div>
              <h2>
                剧本分析结果{" "}
                <span className="avfs-badge">
                  来源：{localAnalysis.analysis_source === "llm" ? "AI 大模型" : "结构化规则引擎"}
                </span>
              </h2>
              <p className="avfs-muted">
                共 {localAnalysis.segments.length} 个剧情段落 · {localAnalysis.characters.length} 位角色 ·{" "}
                {localAnalysis.scenes.length} 个场景 · {localAnalysis.scene_transitions.length} 次场景切换
              </p>
            </div>
            <div className="avfs-detail-actions">
              <button
                type="button"
                className="avfs-btn avfs-btn-secondary"
                disabled={confirmAnalysisMutation.isPending}
                onClick={() => confirmAnalysisMutation.mutate({ ...localAnalysis, confirmed: true })}
              >
                {localAnalysis.confirmed ? "已确认分析结果" : "确认分析结果"}
              </button>
              <button type="button" className="avfs-btn avfs-btn-primary" onClick={() => setActiveTab("cast")}>
                下一步：角色与场景
              </button>
            </div>
          </div>

          <h3>剧情段落与镜头需求</h3>
          <div className="avfs-job-list">
            {localAnalysis.segments.map((seg, idx) => (
              <div key={seg.segment_id} className="avfs-job-card">
                <div className="avfs-job-head">
                  <strong>
                    段落 {idx + 1} · 场景 {seg.scene_id} · 出场：{seg.actors.join("、") || "无"}
                  </strong>
                  <span className="avfs-badge">
                    {seg.shot_intent} · {seg.duration_s}s
                  </span>
                </div>
                <input
                  type="text"
                  className="avfs-inline-input"
                  value={seg.summary}
                  onChange={(e) => {
                    const next = [...localAnalysis.segments];
                    next[idx] = { ...seg, summary: e.target.value };
                    setLocalAnalysis({ ...localAnalysis, segments: next, confirmed: false });
                  }}
                />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
