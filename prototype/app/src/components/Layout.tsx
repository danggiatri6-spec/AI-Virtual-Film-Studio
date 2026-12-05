import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useStudioStore } from "../stores/studioStore";
import type { NavTab } from "../types/avfs";

const NAV_ITEMS: { id: NavTab; label: string }[] = [
  { id: "works", label: "我的作品" },
  { id: "script", label: "剧本创作" },
  { id: "cast", label: "角色与场景" },
  { id: "shots", label: "镜头与成片" },
  { id: "settings", label: "设置" },
];

export function Layout({ children }: { children: ReactNode }) {
  const { activeTab, setActiveTab, mode, adapter } = useStudioStore();

  const healthQuery = useQuery({
    queryKey: ["health", mode],
    queryFn: () => adapter.getHealth(),
    refetchInterval: 10000,
    retry: 1,
  });

  const connected = healthQuery.isSuccess && healthQuery.data?.status === "ok";
  const modeLabel = mode === "local" ? "本地便携版" : adapter.isMock ? "云端模式 (Mock)" : "云端模式";

  return (
    <div className="avfs-shell">
      <aside className="avfs-sidebar">
        <div className="avfs-brand">
          <div className="avfs-brand-title">AVFS 创作台</div>
          <div className="avfs-brand-sub">AI 短剧创作平台</div>
        </div>
        <nav className="avfs-nav" aria-label="主导航">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`avfs-nav-btn ${activeTab === item.id ? "active" : ""}`}
              onClick={() => setActiveTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <div className="avfs-conn-box" data-testid="connection-status">
          <span className={`avfs-dot ${connected ? "ok" : "err"}`} />
          <div>
            <div className="avfs-conn-mode">{modeLabel}</div>
            <div className="avfs-conn-text">
              {healthQuery.isLoading ? "连接中..." : connected ? "后端已连接" : "后端未连接"}
            </div>
          </div>
        </div>
      </aside>
      <main className="avfs-main">{children}</main>
    </div>
  );
}
