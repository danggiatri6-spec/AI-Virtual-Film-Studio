import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useStudioStore } from "../stores/studioStore";
import type {
  AssetBibleStatus,
  CastCharacter,
  CastScene,
  CharacterProfile,
  EnvironmentProfile,
  PropProfile,
} from "../types/avfs";

type BibleTab = "characters" | "environments" | "props" | "semantic" | "global";

const MARKER_COLOR_OPTIONS = [
  { hex: "#2563EB", label: "蓝色" },
  { hex: "#16A34A", label: "绿色" },
  { hex: "#EA580C", label: "橙色" },
  { hex: "#9333EA", label: "紫色" },
  { hex: "#0D9488", label: "青色" },
  { hex: "#E11D48", label: "玫红色" },
  { hex: "#CA8A04", label: "琥珀色" },
];

const STATUS_LABELS: Record<AssetBibleStatus, string> = {
  DRAFT: "草稿",
  GENERATING: "生成中",
  REVIEW: "待审核",
  APPROVED: "已确认",
  LOCKED: "已锁定",
  FAILED: "生成失败",
};

export function CastAndScenePage() {
  const { adapter, mode, selectedProjectId, setActiveTab } = useStudioStore();
  const queryClient = useQueryClient();
  const [bibleTab, setBibleTab] = useState<BibleTab>("characters");
  const [providerId, setProviderId] = useState<string>("seedream");
  const [characters, setCharacters] = useState<CastCharacter[]>([]);
  const [scenes, setScenes] = useState<CastScene[]>([]);
  const [impactNotice, setImpactNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [globalQueryText, setGlobalQueryText] = useState("");
  const [globalTypeFilter, setGlobalTypeFilter] = useState("");
  const [importRole, setImportRole] = useState("");

  const castQuery = useQuery({
    queryKey: ["cast", mode, selectedProjectId],
    queryFn: () => adapter.getCast(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const bibleQuery = useQuery({
    queryKey: ["bible", mode, selectedProjectId],
    queryFn: () => adapter.getBible(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const globalAssetsQuery = useQuery({
    queryKey: ["global-assets", mode, globalQueryText, globalTypeFilter],
    queryFn: () => adapter.listGlobalAssets({ q: globalQueryText, asset_type: globalTypeFilter || undefined }),
  });

  const imageProvidersQuery = useQuery({
    queryKey: ["image-providers", mode],
    queryFn: () => adapter.listImageProviders(),
  });

  const selectSlotVersionMutation = useMutation({
    mutationFn: (payload: { owner_id: string; slot: string; version: number }) =>
      adapter.selectBibleSlotVersion(selectedProjectId!, payload),
    onSuccess: () => {
      setActionError(null);
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const semanticSceneQuery = useQuery({
    queryKey: ["semantic-scene", mode, selectedProjectId],
    queryFn: () => adapter.getSemanticScene(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const semanticValidQuery = useQuery({
    queryKey: ["semantic-validate", mode, selectedProjectId],
    queryFn: () => adapter.validateSemanticScene(selectedProjectId!),
    enabled: Boolean(selectedProjectId) && Boolean(semanticSceneQuery.data?.scene),
  });

  const invalidateSemantic = () => {
    void queryClient.invalidateQueries({ queryKey: ["semantic-scene", mode, selectedProjectId] });
    void queryClient.invalidateQueries({ queryKey: ["semantic-validate", mode, selectedProjectId] });
  };

  const composeSemanticMutation = useMutation({
    mutationFn: () => adapter.composeSemanticScene(selectedProjectId!),
    onSuccess: () => { setActionError(null); invalidateSemantic(); },
    onError: (err: Error) => setActionError(err.message),
  });

  const renderSemanticMutation = useMutation({
    mutationFn: () => adapter.renderSemanticSceneReferences(selectedProjectId!),
    onSuccess: () => { setActionError(null); invalidateSemantic(); },
    onError: (err: Error) => setActionError(err.message),
  });

  const lockSemanticMutation = useMutation({
    mutationFn: () => adapter.lockSemanticScene(selectedProjectId!),
    onSuccess: () => { setActionError(null); invalidateSemantic(); },
    onError: (err: Error) => setActionError(err.message),
  });

  const newVerSemanticMutation = useMutation({
    mutationFn: () => adapter.newSemanticSceneVersion(selectedProjectId!),
    onSuccess: () => { setActionError(null); invalidateSemantic(); },
    onError: (err: Error) => setActionError(err.message),
  });

  const updateSemObjMutation = useMutation({
    mutationFn: (vars: { objectId: string; position: number[] }) =>
      adapter.updateSemanticObject(selectedProjectId!, vars.objectId, { position: vars.position }),
    onSuccess: () => { setActionError(null); invalidateSemantic(); },
    onError: (err: Error) => setActionError(err.message),
  });

  const publishGlobalMutation = useMutation({
    mutationFn: (localAssetId: string) => adapter.publishToGlobalLibrary(selectedProjectId!, localAssetId),
    onSuccess: (res) => {
      setActionError(null);
      setImpactNotice(`已发布到全局永久资产库：${res.global_version.global_asset_id} (v${res.global_version.version_number})`);
      void queryClient.invalidateQueries({ queryKey: ["global-assets"] });
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const importGlobalMutation = useMutation({
    mutationFn: (payload: { global_asset_id: string; version_id?: string; mode: "REFERENCE" | "FORK" }) =>
      adapter.importGlobalAsset(selectedProjectId!, { ...payload, project_role: importRole || undefined }),
    onSuccess: (res) => {
      setActionError(null);
      setImpactNotice(`已添加到当前项目：${res.local_asset_id}`);
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  useEffect(() => {
    if (castQuery.data) {
      setCharacters(castQuery.data.characters);
      setScenes(castQuery.data.scenes);
    }
  }, [castQuery.data]);

  const invalidateBible = () => {
    void queryClient.invalidateQueries({ queryKey: ["bible", mode, selectedProjectId] });
    void queryClient.invalidateQueries({ queryKey: ["cast", mode, selectedProjectId] });
  };

  const saveCastMutation = useMutation({
    mutationFn: (confirmed: boolean) =>
      adapter.saveCast(selectedProjectId!, { characters, scenes, confirmed }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["cast", mode, selectedProjectId] });
    },
  });

  const extractMutation = useMutation({
    mutationFn: () => adapter.extractBible(selectedProjectId!),
    onSuccess: () => {
      setActionError(null);
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const genRefsMutation = useMutation({
    mutationFn: (payload: { target_ids?: string[]; slots?: string[] }) =>
      adapter.generateBibleReferences(selectedProjectId!, { provider_id: providerId, ...payload }),
    onSuccess: (res) => {
      if (res.failed && res.failed.length > 0) {
        setActionError(`部分参考图生成失败（${res.failed.length} 项），请检查授权或重试。`);
      } else {
        setActionError(null);
      }
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const lockMutation = useMutation({
    mutationFn: (targetIds?: string[]) => adapter.lockBibleAssets(selectedProjectId!, targetIds),
    onSuccess: () => {
      setActionError(null);
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const updateCharMutation = useMutation({
    mutationFn: (vars: { id: string; updates: Partial<CharacterProfile> }) =>
      adapter.updateBibleCharacter(selectedProjectId!, vars.id, vars.updates),
    onSuccess: (res) => {
      setActionError(null);
      if (res.impacted_shots && res.impacted_shots.length > 0) {
        setImpactNotice(
          `已修改锁定角色 ${res.character.character_id}（v${res.character.version}），可能影响镜头：${res.impacted_shots.join(", ")}`
        );
      }
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const updateEnvMutation = useMutation({
    mutationFn: (vars: { id: string; updates: Partial<EnvironmentProfile> }) =>
      adapter.updateBibleEnvironment(selectedProjectId!, vars.id, vars.updates),
    onSuccess: (res) => {
      setActionError(null);
      if (res.impacted_shots && res.impacted_shots.length > 0) {
        setImpactNotice(
          `已修改锁定环境 ${res.environment.environment_id}（v${res.environment.version}），可能影响镜头：${res.impacted_shots.join(", ")}`
        );
      }
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const updatePropMutation = useMutation({
    mutationFn: (vars: { id: string; updates: Partial<PropProfile> }) =>
      adapter.updateBibleProp(selectedProjectId!, vars.id, vars.updates),
    onSuccess: () => {
      setActionError(null);
      invalidateBible();
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const planStoryboardMutation = useMutation({
    mutationFn: () => adapter.planStoryboardWithBibles(selectedProjectId!, { allow_skip_review: false }),
    onSuccess: () => {
      setActionError(null);
      setActiveTab("shots");
    },
    onError: (err: Error) => setActionError(err.message),
  });

  if (!selectedProjectId) {
    return (
      <div className="avfs-page">
        <header className="avfs-page-header">
          <div>
            <h1>前期美术设定（Bible）</h1>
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

  const bible = bibleQuery.data?.bible ?? null;
  const readiness = bibleQuery.data?.readiness;

  return (
    <div className="avfs-page">
      <header className="avfs-page-header">
        <div>
          <h1>前期美术设定（Character / Environment / Prop Bible）</h1>
          <p className="avfs-muted">
            先提取并锁定人物、环境与道具资产，再进入分镜与关键帧生成，确保全片身份与空间布局一致。
          </p>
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
          <button
            type="button"
            className="avfs-btn avfs-btn-secondary"
            disabled={extractMutation.isPending}
            onClick={() => extractMutation.mutate()}
          >
            {extractMutation.isPending ? "提取中..." : "提取剧本资产设定"}
          </button>
          <button
            type="button"
            className="avfs-btn avfs-btn-primary"
            disabled={lockMutation.isPending || !bible}
            onClick={() => lockMutation.mutate(undefined)}
          >
            {lockMutation.isPending ? "锁定中..." : "锁定全部资产"}
          </button>
        </div>
      </header>

      <div className="avfs-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", justifyContent: "space-between" }}>
          <div>
            <strong>资产就绪状态：</strong>
            {readiness?.ready_for_storyboard ? (
              <span style={{ color: "#16a34a", fontWeight: 600 }}>已就绪，可进入分镜生成</span>
            ) : (
              <span style={{ color: "#ea580c", fontWeight: 600 }}>
                未完成（缺少：{readiness?.missing?.join("、") || "请先提取设定"}）
              </span>
            )}
            {readiness && (
              <span className="avfs-muted" style={{ marginLeft: 12 }}>
                人物 {readiness.characters_with_refs}/{readiness.characters_total}（已锁定 {readiness.characters_locked}） ·
                环境 {readiness.environments_with_refs}/{readiness.environments_total}（已锁定 {readiness.environments_locked}） ·
                道具 {readiness.props_total}（已锁定 {readiness.props_locked}）
              </span>
            )}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <label htmlFor="bible-provider-select" className="avfs-muted">图片 Provider:</label>
            <select
              id="bible-provider-select"
              className="avfs-input"
              style={{ width: "auto" }}
              value={providerId}
              onChange={(e) => setProviderId(e.target.value)}
            >
              {(imageProvidersQuery.data ?? [
                { provider_id: "seedream", label: "火山方舟 Seedream", configured: false, is_mock: false },
                { provider_id: "qwen_image", label: "阿里云百炼 Qwen-Image", configured: false, is_mock: false },
                { provider_id: "gemini", label: "Gemini Imagen", configured: false, is_mock: false },
                { provider_id: "mock", label: "Mock（仅测试占位）", configured: true, is_mock: true },
              ]).map((p) => (
                <option key={p.provider_id} value={p.provider_id}>
                  {p.label} {p.is_mock ? "[测试占位]" : p.configured ? "[已配置]" : "[未配置API Key]"}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="avfs-btn avfs-btn-secondary"
              disabled={genRefsMutation.isPending}
              onClick={() => genRefsMutation.mutate({})}
            >
              {genRefsMutation.isPending ? "生成参考图中..." : "一键生成全部参考图"}
            </button>
            <button
              type="button"
              className="avfs-btn avfs-btn-primary"
              disabled={planStoryboardMutation.isPending || !readiness?.ready_for_storyboard}
              onClick={() => planStoryboardMutation.mutate()}
            >
              {planStoryboardMutation.isPending ? "绑定分镜中..." : "生成绑定分镜"}
            </button>
          </div>
        </div>
        {impactNotice && (
          <div style={{ marginTop: 10, padding: "8px 12px", background: "#fff7ed", border: "1px solid #fdba74", borderRadius: 6, color: "#9a3412" }}>
            {impactNotice}
          </div>
        )}
        {actionError && (
          <div style={{ marginTop: 10, padding: "8px 12px", background: "#fef2f2", border: "1px solid #fca5a5", borderRadius: 6, color: "#991b1b" }}>
            {actionError}
          </div>
        )}
      </div>

      <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
        <button
          type="button"
          className={`avfs-btn ${bibleTab === "characters" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
          onClick={() => setBibleTab("characters")}
        >
          人物 ({bible?.characters.length ?? 0})
        </button>
        <button
          type="button"
          className={`avfs-btn ${bibleTab === "environments" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
          onClick={() => setBibleTab("environments")}
        >
          环境 ({bible?.environments.length ?? 0})
        </button>
        <button
          type="button"
          className={`avfs-btn ${bibleTab === "props" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
          onClick={() => setBibleTab("props")}
        >
          道具 ({bible?.props.length ?? 0})
        </button>
        <button
          type="button"
          className={`avfs-btn ${bibleTab === "semantic" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
          onClick={() => setBibleTab("semantic")}
        >
          语义场景搭建
        </button>
        <button
          type="button"
          className={`avfs-btn ${bibleTab === "global" ? "avfs-btn-primary" : "avfs-btn-secondary"}`}
          onClick={() => setBibleTab("global")}
        >
          全局永久资产库 ({globalAssetsQuery.data?.length ?? 0})
        </button>
      </div>

      {!bible && (
        <div className="avfs-card">
          <p className="avfs-muted">尚未生成项目美术设定档案。请点击右上角「提取剧本资产设定」。</p>
        </div>
      )}

      {bible && bibleTab === "characters" && (
        <div className="avfs-grid-2">
          {bible.characters.map((c) => (
            <div className="avfs-card" key={c.character_id}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span
                    style={{
                      display: "inline-block",
                      width: 14,
                      height: 14,
                      borderRadius: 4,
                      background: c.system_marker_color,
                    }}
                    title={`系统识别色（不渲染到成片）：${c.system_marker_color_name}`}
                  />
                  <strong>{c.character_id} · {c.name}</strong>
                  <span className="avfs-muted">v{c.version}</span>
                </div>
                <span className="avfs-badge">{STATUS_LABELS[c.status] || c.status}</span>
              </div>

              <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 8 }}>
                <span className="avfs-muted">系统标记色（仅用于分镜/Blender识别）：</span>
                <select
                  className="avfs-input"
                  style={{ width: "auto" }}
                  value={c.system_marker_color}
                  onChange={(e) =>
                    updateCharMutation.mutate({ id: c.character_id, updates: { system_marker_color: e.target.value } })
                  }
                >
                  {MARKER_COLOR_OPTIONS.map((opt) => (
                    <option key={opt.hex} value={opt.hex}>{opt.label} ({opt.hex})</option>
                  ))}
                </select>
              </div>

              <p className="avfs-muted" style={{ fontSize: 13 }}>
                {c.age} · {c.gender} · {c.height} · {c.build} · 发型：{c.hairstyle}（{c.hair_color}）
              </p>
              <label className="avfs-label">当前服装设定（与标记色分离）</label>
              <input
                className="avfs-input"
                defaultValue={c.outfit}
                onBlur={(e) => {
                  if (e.target.value !== c.outfit) {
                    updateCharMutation.mutate({ id: c.character_id, updates: { outfit: e.target.value } });
                  }
                }}
              />
              <p className="avfs-muted" style={{ fontSize: 12, marginTop: 6 }}>
                不可变身份特征：{c.immutable_identity_features.join(" / ")}
              </p>

              <div style={{ display: "grid", gridTemplateColumns: "repeat(5, 1fr)", gap: 6, marginTop: 10 }}>
                {Object.values(c.reference_sheets).map((slot) => (
                  <div key={slot.slot} style={{ border: "1px solid #e5e7eb", borderRadius: 6, padding: 6, textAlign: "center" }}>
                    <div style={{ fontSize: 11, fontWeight: 600 }}>{slot.label}</div>
                    {slot.asset_id && slot.status !== "FAILED" ? (
                      <>
                        <img
                          src={adapter.resolveMediaUrl(`/api/assets/${encodeURIComponent(slot.asset_id)}/file`)}
                          alt={slot.label}
                          style={{ width: "100%", height: 64, objectFit: "cover", borderRadius: 4, marginTop: 4 }}
                        />
                        <div style={{ fontSize: 10, color: slot.is_real_generated ? "#16a34a" : "#d97706", marginTop: 2 }}>
                          {slot.is_real_generated ? "真实生成" : "Mock占位"} · v{slot.version}
                        </div>
                        {slot.model && (
                          <div style={{ fontSize: 9, color: "#6b7280", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={`model=${slot.model} job=${slot.job_id || ""}`}>
                            {slot.model}
                          </div>
                        )}
                      </>
                    ) : (
                      <div
                        style={{ height: 64, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, color: slot.status === "FAILED" ? "#dc2626" : "#6b7280" }}
                        title={slot.error || ""}
                      >
                        {STATUS_LABELS[slot.status]}
                      </div>
                    )}
                    {slot.history && slot.history.length > 1 && (
                      <select
                        className="avfs-input"
                        style={{ fontSize: 10, padding: "1px 4px", marginTop: 4 }}
                        value={slot.version}
                        onChange={(e) =>
                          selectSlotVersionMutation.mutate({
                            owner_id: c.character_id,
                            slot: slot.slot,
                            version: Number(e.target.value),
                          })
                        }
                      >
                        {slot.history.map((h) => (
                          <option key={h.version} value={h.version}>
                            v{h.version} ({h.is_real_generated ? "真" : "Mock"})
                          </option>
                        ))}
                      </select>
                    )}
                    <button
                      type="button"
                      className="avfs-btn avfs-btn-secondary"
                      style={{ fontSize: 11, padding: "2px 6px", marginTop: 4 }}
                      onClick={() => genRefsMutation.mutate({ target_ids: [c.character_id], slots: [slot.slot] })}
                    >
                      重生成
                    </button>
                  </div>
                ))}
              </div>

              <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                <button
                  type="button"
                  className="avfs-btn avfs-btn-secondary"
                  onClick={() => updateCharMutation.mutate({ id: c.character_id, updates: { status: c.status === "LOCKED" ? "REVIEW" : "LOCKED" } })}
                >
                  {c.status === "LOCKED" ? "解锁修改" : "确认并锁定"}
                </button>
                <button
                  type="button"
                  className="avfs-btn avfs-btn-secondary"
                  onClick={() => publishGlobalMutation.mutate(c.character_id)}
                >
                  保存到全局库
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {bible && bibleTab === "environments" && (
        <div className="avfs-grid-2">
          {bible.environments.map((env) => (
            <div className="avfs-card" key={env.environment_id}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <strong>{env.environment_id} · {env.name} (v{env.version})</strong>
                <span className="avfs-badge">{STATUS_LABELS[env.status] || env.status}</span>
              </div>
              <p className="avfs-muted" style={{ fontSize: 13 }}>{env.indoor_outdoor} · {env.time_and_weather}</p>
              <label className="avfs-label">空间布局与固定要素</label>
              <textarea
                className="avfs-textarea"
                rows={2}
                defaultValue={env.dimensions_and_layout}
                onBlur={(e) => {
                  if (e.target.value !== env.dimensions_and_layout) {
                    updateEnvMutation.mutate({ id: env.environment_id, updates: { dimensions_and_layout: e.target.value } });
                  }
                }}
              />
              <p className="avfs-muted" style={{ fontSize: 12, marginTop: 6 }}>
                门窗：{env.doors_and_windows} | 光源：{env.lighting_and_sources}
              </p>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 8, marginTop: 10 }}>
                {Object.values(env.reference_views).map((slot) => (
                  <div key={slot.slot} style={{ border: "1px solid #e5e7eb", borderRadius: 6, padding: 6, textAlign: "center" }}>
                    <div style={{ fontSize: 11, fontWeight: 600 }}>{slot.label}</div>
                    {slot.asset_id && slot.status !== "FAILED" ? (
                      <img
                        src={adapter.resolveMediaUrl(`/api/assets/${encodeURIComponent(slot.asset_id)}/file`)}
                        alt={slot.label}
                        style={{ width: "100%", height: 72, objectFit: "cover", borderRadius: 4, marginTop: 4 }}
                      />
                    ) : (
                      <div style={{ height: 72, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11 }}>
                        {STATUS_LABELS[slot.status]}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                <button
                  type="button"
                  className="avfs-btn avfs-btn-secondary"
                  onClick={() => updateEnvMutation.mutate({ id: env.environment_id, updates: { status: env.status === "LOCKED" ? "REVIEW" : "LOCKED" } })}
                >
                  {env.status === "LOCKED" ? "解锁修改" : "确认并锁定"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {bible && bibleTab === "props" && (
        <div className="avfs-grid-2">
          {bible.props.map((prop) => (
            <div className="avfs-card" key={prop.prop_id}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <strong>{prop.prop_id} · {prop.name}</strong>
                <span className="avfs-badge">{STATUS_LABELS[prop.status] || prop.status}</span>
              </div>
              <p className="avfs-muted" style={{ fontSize: 13 }}>
                所属环境：{prop.environment_id} · 材质：{prop.material} · 尺寸：{prop.dimensions.join("×")}m
              </p>
              <input
                className="avfs-input"
                defaultValue={prop.description}
                onBlur={(e) => {
                  if (e.target.value !== prop.description) {
                    updatePropMutation.mutate({ id: prop.prop_id, updates: { description: e.target.value } });
                  }
                }}
              />
              {prop.reference_image.asset_id && (
                <img
                  src={adapter.resolveMediaUrl(`/api/assets/${encodeURIComponent(prop.reference_image.asset_id)}/file`)}
                  alt={prop.name}
                  style={{ width: 96, height: 96, objectFit: "cover", borderRadius: 6, marginTop: 8 }}
                />
              )}
              <div style={{ marginTop: 8 }}>
                <button
                  type="button"
                  className="avfs-btn avfs-btn-secondary"
                  onClick={() => updatePropMutation.mutate({ id: prop.prop_id, updates: { status: prop.status === "LOCKED" ? "REVIEW" : "LOCKED" } })}
                >
                  {prop.status === "LOCKED" ? "解锁" : "锁定道具"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {bibleTab === "semantic" && (
        <div>
          <div className="avfs-card" style={{ marginBottom: 12, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", justifyContent: "space-between" }}>
            <div>
              <strong>语义场景：</strong>
              {semanticSceneQuery.data?.scene ? (
                <span>
                  {semanticSceneQuery.data.scene.scene_id} · v{semanticSceneQuery.data.scene.version} ·{" "}
                  {semanticSceneQuery.data.scene.locked ? "已锁定" : "草稿"}
                </span>
              ) : (
                <span className="avfs-muted">尚未搭建</span>
              )}
              {semanticValidQuery.data && (
                <span className="avfs-muted" style={{ marginLeft: 10 }}>
                  校验：PASS {semanticValidQuery.data.summary.PASS} · FAIL {semanticValidQuery.data.summary.FAIL}
                </span>
              )}
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => composeSemanticMutation.mutate()}>
                自动搭建语义场景
              </button>
              <button type="button" className="avfs-btn avfs-btn-primary" onClick={() => renderSemanticMutation.mutate()} disabled={!semanticSceneQuery.data?.scene}>
                Blender 渲染空间参考
              </button>
              <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => lockSemanticMutation.mutate()} disabled={!semanticSceneQuery.data?.scene || semanticSceneQuery.data.scene.locked}>
                锁定场景
              </button>
              <button type="button" className="avfs-btn avfs-btn-secondary" onClick={() => newVerSemanticMutation.mutate()} disabled={!semanticSceneQuery.data?.scene}>
                创建新版本
              </button>
            </div>
          </div>

          {semanticSceneQuery.data?.scene && (
            <>
              {Object.keys(semanticSceneQuery.data.scene.reference_assets).length > 0 && (
                <div className="avfs-card" style={{ marginBottom: 12 }}>
                  <strong>Blender 空间参考视图</strong>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 8, marginTop: 8 }}>
                    {Object.entries(semanticSceneQuery.data.scene.reference_assets).map(([viewKey, assetId]) => (
                      <div key={viewKey} style={{ textAlign: "center" }}>
                        <div style={{ fontSize: 11, fontWeight: 600 }}>{viewKey}</div>
                        <img
                          src={adapter.resolveMediaUrl(`/api/assets/${encodeURIComponent(assetId)}/file`)}
                          alt={viewKey}
                          style={{ width: "100%", height: 90, objectFit: "cover", borderRadius: 6, marginTop: 4 }}
                        />
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="avfs-grid-2">
                {semanticSceneQuery.data.scene.objects.map((obj) => (
                  <div className="avfs-card" key={obj.object_id}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>{obj.object_id} · {obj.display_name}</strong>
                      <span className="avfs-badge">{obj.semantic_type}</span>
                    </div>
                    <p className="avfs-muted" style={{ fontSize: 12, marginTop: 4 }}>
                      尺寸：{obj.dimensions.join("×")}m · 状态：{obj.lock_status}
                    </p>
                    <div style={{ display: "flex", gap: 6, marginTop: 6, alignItems: "center" }}>
                      <span className="avfs-muted" style={{ fontSize: 12 }}>位置 X/Z:</span>
                      <input
                        className="avfs-input"
                        type="number"
                        step="0.1"
                        style={{ width: 70 }}
                        defaultValue={obj.position[0]}
                        disabled={semanticSceneQuery.data?.scene?.locked}
                        onBlur={(e) => updateSemObjMutation.mutate({ objectId: obj.object_id, position: [Number(e.target.value), obj.position[1], obj.position[2]] })}
                      />
                      <input
                        className="avfs-input"
                        type="number"
                        step="0.1"
                        style={{ width: 70 }}
                        defaultValue={obj.position[2]}
                        disabled={semanticSceneQuery.data?.scene?.locked}
                        onBlur={(e) => updateSemObjMutation.mutate({ objectId: obj.object_id, position: [obj.position[0], obj.position[1], Number(e.target.value)] })}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {bibleTab === "global" && (
        <div>
          <div className="avfs-card" style={{ marginBottom: 12, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <input
              className="avfs-input"
              style={{ maxWidth: 240 }}
              placeholder="搜索全局人物/环境/道具/标签..."
              value={globalQueryText}
              onChange={(e) => setGlobalQueryText(e.target.value)}
            />
            <select
              className="avfs-input"
              style={{ width: "auto" }}
              value={globalTypeFilter}
              onChange={(e) => setGlobalTypeFilter(e.target.value)}
            >
              <option value="">全部类型</option>
              <option value="CHARACTER">人物 (CHARACTER)</option>
              <option value="ENVIRONMENT">环境 (ENVIRONMENT)</option>
              <option value="PROP">道具 (PROP)</option>
              <option value="COSTUME">服装 (COSTUME)</option>
              <option value="VISUAL_STYLE">视觉风格 (VISUAL_STYLE)</option>
            </select>
            <input
              className="avfs-input"
              style={{ maxWidth: 200 }}
              placeholder="在本项目角色定位(如 女主角)"
              value={importRole}
              onChange={(e) => setImportRole(e.target.value)}
            />
          </div>
          <div className="avfs-grid-2">
            {(globalAssetsQuery.data ?? []).map((ga) => (
              <div className="avfs-card" key={ga.version_id}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong>{ga.name} · {ga.asset_type}</strong>
                  <span className="avfs-badge">v{ga.version_number}</span>
                </div>
                <p className="avfs-muted" style={{ fontSize: 12, marginTop: 4 }}>
                  {ga.global_asset_id} · 来源：{ga.source_project_id || "全局"} · 使用 {ga.usage_count ?? 0} 次
                </p>
                <p style={{ fontSize: 13, marginTop: 6 }}>{ga.description}</p>
                {ga.files?.[0] && (
                  <img
                    src={adapter.resolveMediaUrl(`/api/global-assets/files/${encodeURIComponent(ga.files[0])}`)}
                    alt={ga.name}
                    style={{ width: 96, height: 96, objectFit: "cover", borderRadius: 6, marginTop: 6 }}
                  />
                )}
                <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-primary"
                    onClick={() => importGlobalMutation.mutate({ global_asset_id: ga.global_asset_id, version_id: ga.version_id, mode: "REFERENCE" })}
                  >
                    引用到本项目 (REFERENCE)
                  </button>
                  <button
                    type="button"
                    className="avfs-btn avfs-btn-secondary"
                    onClick={() => importGlobalMutation.mutate({ global_asset_id: ga.global_asset_id, version_id: ga.version_id, mode: "FORK" })}
                  >
                    复制分支 (FORK)
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
