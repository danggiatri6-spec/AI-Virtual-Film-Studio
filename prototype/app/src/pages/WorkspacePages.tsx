import { useQuery } from "@tanstack/react-query";
import { useStudioStore } from "../stores/studioStore";

export function SettingsPage() {
  const { mode, setMode, adapter } = useStudioStore();
  const runtimeQuery = useQuery({
    queryKey: ["runtime", mode],
    queryFn: () => adapter.getRuntimeStatus(),
  });
  const providersQuery = useQuery({
    queryKey: ["providers", mode],
    queryFn: () => adapter.listProviders(),
  });
  const rt = runtimeQuery.data;
  const providers = providersQuery.data ?? [];

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>设置</h1>
          <p className="avfs-muted">切换运行模式，高级引擎参数默认折叠。</p>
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

        <details className="avfs-advanced">
          <summary>高级设置与运行时状态</summary>
          {rt ? (
            <ul className="avfs-kv-list">
              <li>模式：{rt.mode}{rt.is_mock ? " (Mock API，尚未连接真实云端)" : ""}</li>
              <li>工作目录：{rt.projects_root}</li>
              <li>渲染后端：{rt.blender_available ? `可用 (${rt.blender_path})` : "内置软件预览模式"}</li>
              <li>任务统计：共 {rt.job_counts.total} 条（进行中 {rt.job_counts.running} / 排队 {rt.job_counts.queued}）</li>
            </ul>
          ) : (
            <p className="avfs-muted">正在读取运行时状态...</p>
          )}
          {providers.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <strong>视频生成引擎状态</strong>
              <ul className="avfs-kv-list">
                {providers.map((p) => (
                  <li key={p.provider_id}>
                    {p.label} ({p.model_id}) — {p.configured ? "已就绪" : "未配置密钥"}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </details>
      </div>
    </div>
  );
}
