import { useState } from "react";

interface CreateProjectModalProps {
  open: boolean;
  isSubmitting: boolean;
  errorMessage: string | null;
  onClose: () => void;
  onCreate: (projectId: string, title: string) => void;
}

export function CreateProjectModal({
  open,
  isSubmitting,
  errorMessage,
  onClose,
  onCreate,
}: CreateProjectModalProps) {
  const [title, setTitle] = useState("");
  const [projectId, setProjectId] = useState("");

  if (!open) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const cleanId = (projectId || title)
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "_")
      .replace(/^_+|_+$/g, "") || `story_${Date.now()}`;
    onCreate(cleanId, title.trim() || cleanId);
  };

  return (
    <div className="avfs-modal-backdrop" role="dialog" aria-modal="true" aria-label="新建短剧作品">
      <form className="avfs-modal" onSubmit={handleSubmit}>
        <h3>新建短剧作品</h3>
        <label className="avfs-field">
          <span>作品名称</span>
          <input
            type="text"
            placeholder="例如：雨夜重逢"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
          />
        </label>
        <label className="avfs-field">
          <span>项目标识（可选，仅英文/数字）</span>
          <input
            type="text"
            placeholder="自动生成，如 rainy_reunion"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
          />
        </label>
        {errorMessage && <div className="avfs-error-box">{errorMessage}</div>}
        <div className="avfs-modal-actions">
          <button type="button" className="avfs-btn avfs-btn-secondary" onClick={onClose}>
            取消
          </button>
          <button type="submit" className="avfs-btn avfs-btn-primary" disabled={isSubmitting}>
            {isSubmitting ? "创建中..." : "立即创建"}
          </button>
        </div>
      </form>
    </div>
  );
}
