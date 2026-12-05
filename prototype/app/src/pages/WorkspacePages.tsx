import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useStudioStore } from "../stores/studioStore";

export function ScriptPage() {
  const { adapter, selectedProjectId } = useStudioStore();
  const queryClient = useQueryClient();
  const [scriptText, setScriptText] = useState("Maya sits on the sofa.\nLiam walks toward Maya.");

  const importMutation = useMutation({
    mutationFn: () => adapter.importScript(selectedProjectId!, scriptText),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["project-detail"] }),
  });

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>剧本创作</h1>
          <p className="avfs-muted">输入故事文本，提交给 AI 剧本分析并生成分镜基础结构。</p>
        </div>
      </header>
      <div className="avfs-card">
        {!selectedProjectId ? (
          <p className="avfs-muted">请先在「我的作品」中选择或新建一个项目。</p>
        ) : (
          <>
            <p className="avfs-muted">当前项目：{selectedProjectId}</p>
            <textarea
              className="avfs-textarea"
              rows={8}
              value={scriptText}
              onChange={(e) => setScriptText(e.target.value)}
            />
            <div className="avfs-detail-actions" style={{ marginTop: 12 }}>
              <button
                type="button"
                className="avfs-btn avfs-btn-primary"
                disabled={importMutation.isPending}
                onClick={() => importMutation.mutate()}
              >
                {importMutation.isPending ? "解析中..." : "AI 解析剧本"}
              </button>
            </div>
            {importMutation.isSuccess && <p className="avfs-success-text">剧本已导入并更新分镜。</p>}
          </>
        )}
      </div>
    </div>
  );
}

export function CastAndScenePage() {
  const { adapter, mode } = useStudioStore();
  const assetsQuery = useQuery({
    queryKey: ["assets", mode],
    queryFn: () => adapter.listAssets(),
  });
  const assets = assetsQuery.data ?? [];

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>角色与场景</h1>
          <p className="avfs-muted">查看项目资产库中的角色、场景与媒体资源（第一阶段基础视图）。</p>
        </div>
      </header>
      <div className="avfs-card">
        {assets.length === 0 ? (
          <p className="avfs-muted">当前工作区暂无已注册资产。</p>
        ) : (
          <ul className="avfs-project-list">
            {assets.map((a) => (
              <li key={a.asset_id} className="avfs-project-item">
                <span>{a.name || a.asset_id}</span>
                <span className="avfs-badge">{a.asset_type}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export function ShotsAndFilmPage() {
  const { selectedProjectId, setActiveTab } = useStudioStore();
  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>镜头与成片</h1>
          <p className="avfs-muted">审核镜头与预览视频成片（第一阶段工作台入口）。</p>
        </div>
      </header>
      <div className="avfs-card">
        <p className="avfs-muted">
          {selectedProjectId
            ? `已选中项目 ${selectedProjectId}。完整分镜时间轴与审核流将在下一阶段展开。`
            : "请先在「我的作品」中选择一个项目。"}
        </p>
        <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => setActiveTab("works")}>
          返回我的作品
        </button>
      </div>
    </div>
  );
}

export function SettingsPage() {
  const { mode, setMode, adapter } = useStudioStore();
  const runtimeQuery = useQuery({
    queryKey: ["runtime", mode],
    queryFn: () => adapter.getRuntimeStatus(),
  });
  const rt = runtimeQuery.data;

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>设置</h1>
          <p className="avfs-muted">切换运行模式并查看本地 / 云端引擎状态。</p>
        </div>
      </header>
      <div className="avfs-card">
        <h2>运行模式</h2>
        <div className="avfs-detail-actions">
          <button
            type="button"
            className={`avfs-btn ${mode === "local" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
            onClick={() => void setMode("local")}
          >
            本地便携版 (Local)
          </button>
          <button
            type="button"
            className={`avfs-btn ${mode === "cloud" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
            onClick={() => void setMode("cloud")}
          >
            云端模式 (Cloud Mock)
          </button>
        </div>

        <details className="avfs-advanced" open>
          <summary>高级设置与运行时状态</summary>
          {rt ? (
            <ul className="avfs-kv-list">
              <li>模式：{rt.mode}{rt.is_mock ? " (Mock API，尚未连接真实云端)" : ""}</li>
              <li>工作目录：{rt.projects_root}</li>
              <li>Blender 渲染器：{rt.blender_available ? `可用 (${rt.blender_path})` : "未检测到（使用软件预览）"}</li>
              <li>任务统计：共 {rt.job_counts.total} 条（运行中 {rt.job_counts.running} / 排队 {rt.job_counts.queued}）</li>
            </ul>
          ) : (
            <p className="avfs-muted">正在读取运行时状态...</p>
          )}
        </details>
      </div>
    </div>
  );
}
