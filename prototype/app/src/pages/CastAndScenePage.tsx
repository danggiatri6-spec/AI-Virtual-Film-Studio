import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useStudioStore } from "../stores/studioStore";
import type { CastCharacter, CastScene } from "../types/avfs";

export function CastAndScenePage() {
  const { adapter, mode, selectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [characters, setCharacters] = useState<CastCharacter[]>([]);
  const [scenes, setScenes] = useState<CastScene[]>([]);
  const [newAssetName, setNewAssetName] = useState("");

  const castQuery = useQuery({
    queryKey: ["cast", mode, selectedProjectId],
    queryFn: () => adapter.getCast(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  useEffect(() => {
    if (castQuery.data) {
      setCharacters(castQuery.data.characters);
      setScenes(castQuery.data.scenes);
    }
  }, [castQuery.data]);

  const saveCastMutation = useMutation({
    mutationFn: (confirmed: boolean) =>
      adapter.saveCast(selectedProjectId!, { characters, scenes, confirmed }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["cast", mode, selectedProjectId] });
    },
  });

  const addAssetMutation = useMutation({
    mutationFn: () =>
      adapter.registerProjectAsset(selectedProjectId!, {
        name: newAssetName.trim(),
        asset_type: "character_reference",
        description: "角色参考资产",
      }),
    onSuccess: () => {
      setNewAssetName("");
      void queryClient.invalidateQueries({ queryKey: ["cast", mode, selectedProjectId] });
    },
  });

  if (!selectedProjectId) {
    return (
      <div className="avfs-page">
        <header className="avfs-page-header">
          <div>
            <h1>角色与场景</h1>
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

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>角色与场景</h1>
          <p className="avfs-muted">编辑并确认当前项目的角色描述、参考资产与场景设定。下一步：前往「镜头与成片」。</p>
        </div>
        <div className="avfs-detail-actions">
          <button
            type="button"
            className="avfs-btn avfs-btn-secondary"
            disabled={saveCastMutation.isPending}
            onClick={() => saveCastMutation.mutate(true)}
          >
            {saveCastMutation.isPending ? "保存中..." : "确认角色与场景"}
          </button>
          <button type="button" className="avfs-btn avfs-btn-primary" onClick={() => setActiveTab("shots")}>
            下一步：镜头与成片
          </button>
        </div>
      </header>

      {saveCastMutation.isSuccess && (
        <p className="avfs-success-text">角色与场景设定已保存{castQuery.data?.confirmed ? "并确认" : ""}。</p>
      )}

      <div className="avfs-works-grid">
        <section className="avfs-card">
          <h2>项目角色 ({characters.length})</h2>
          {characters.length === 0 ? (
            <p className="avfs-muted">暂无角色，请先在「剧本创作」中分析剧本。</p>
          ) : (
            <div className="avfs-job-list">
              {characters.map((ch, idx) => (
                <div key={ch.id} className="avfs-job-card">
                  <div className="avfs-job-head">
                    <strong>{ch.name}</strong>
                    <span className="avfs-badge">{ch.id}</span>
                  </div>
                  <input
                    type="text"
                    className="avfs-inline-input"
                    placeholder="填写角色外貌、服装或性格描述..."
                    value={ch.description}
                    onChange={(e) => {
                      const next = [...characters];
                      next[idx] = { ...ch, description: e.target.value };
                      setCharacters(next);
                    }}
                  />
                  <div className="avfs-item-sub" style={{ marginTop: 6 }}>
                    关联参考资产：{ch.reference_asset_ids.length ? ch.reference_asset_ids.join(", ") : "暂无"}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div style={{ marginTop: 16 }}>
            <h3>登记角色参考资产</h3>
            <div className="avfs-detail-actions">
              <input
                type="text"
                className="avfs-inline-input"
                placeholder="例如：Maya 蓝色外套设定图"
                value={newAssetName}
                onChange={(e) => setNewAssetName(e.target.value)}
              />
              <button
                type="button"
                className="avfs-btn avfs-btn-secondary"
                disabled={!newAssetName.trim() || addAssetMutation.isPending}
                onClick={() => addAssetMutation.mutate()}
              >
                添加资产
              </button>
            </div>
          </div>
        </section>

        <section className="avfs-card">
          <h2>项目场景 ({scenes.length})</h2>
          {scenes.length === 0 ? (
            <p className="avfs-muted">暂无场景信息。</p>
          ) : (
            <div className="avfs-job-list">
              {scenes.map((sc, idx) => (
                <div key={sc.id} className="avfs-job-card">
                  <div className="avfs-job-head">
                    <strong>{sc.name}</strong>
                    <span className="avfs-badge">{sc.id}</span>
                  </div>
                  <input
                    type="text"
                    className="avfs-inline-input"
                    value={sc.description}
                    onChange={(e) => {
                      const next = [...scenes];
                      next[idx] = { ...sc, description: e.target.value };
                      setScenes(next);
                    }}
                  />
                </div>
              ))}
            </div>
          )}

          <h3 style={{ marginTop: 18 }}>已关联资产库 ({castQuery.data?.project_assets.length ?? 0})</h3>
          <ul className="avfs-project-list">
            {(castQuery.data?.project_assets ?? []).map((a) => (
              <li key={a.asset_id} className="avfs-project-item">
                <span>{a.name}</span>
                <span className="avfs-badge">{a.asset_id}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
