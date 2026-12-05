"""Global Permanent Asset Library (MVP-12.6): SQLite-backed cross-project asset storage, versioning, REFERENCE/FORK, and backup/restore."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .assets import UnifiedAssetRegistry, compute_sha256

GLOBAL_ASSET_TYPES: tuple[str, ...] = (
    "CHARACTER",
    "ENVIRONMENT",
    "PROP",
    "COSTUME",
    "MODEL_3D",
    "CHARACTER_REFERENCE",
    "ENVIRONMENT_REFERENCE",
    "VISUAL_STYLE",
    "MATERIAL",
    "OTHER",
)

PROJECT_LINK_MODES: tuple[str, ...] = ("REFERENCE", "FORK")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _content_hash(payload: dict[str, Any], file_hashes: list[str]) -> str:
    raw = json.dumps({"payload": payload, "files": sorted(file_hashes)}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass
class GlobalAssetVersion:
    """Immutable version snapshot of a Global Permanent Asset."""

    global_asset_id: str
    version_id: str
    version_number: int
    asset_type: str
    name: str
    description: str
    metadata: dict[str, Any] = field(default_factory=dict)
    reference_images: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)
    source_project_id: str | None = None
    parent_version_id: str | None = None
    content_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GlobalAssetLibrary:
    """Project-independent Global Permanent Asset Library backed by SQLite + UnifiedAssetRegistry."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.lib_dir = self.root / ".avfs_global_assets"
        self.files_dir = self.lib_dir / "files"
        self.db_path = self.lib_dir / "global_assets.db"
        self.lib_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.unified = UnifiedAssetRegistry(self.root)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS global_assets (
                    global_asset_id TEXT PRIMARY KEY,
                    asset_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    source_project_id TEXT,
                    latest_version_id TEXT,
                    latest_version_number INTEGER NOT NULL DEFAULT 1,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS global_asset_versions (
                    version_id TEXT PRIMARY KEY,
                    global_asset_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    asset_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    reference_images_json TEXT NOT NULL,
                    files_json TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source_project_id TEXT,
                    parent_version_id TEXT,
                    content_hash TEXT NOT NULL,
                    UNIQUE(global_asset_id, version_number)
                );
                CREATE TABLE IF NOT EXISTS project_asset_refs (
                    ref_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    local_asset_id TEXT NOT NULL,
                    global_asset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    project_role TEXT,
                    local_overrides_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(project_id, local_asset_id)
                );
                """
            )

    def _ingest_files(
        self,
        global_asset_id: str,
        version_number: int,
        asset_type: str,
        name: str,
        file_paths: list[str | Path] | None,
    ) -> tuple[list[str], list[str]]:
        stored_rel: list[str] = []
        hashes: list[str] = []
        unified_cat = asset_type.lower() if asset_type.lower() in (
            "character", "character_reference", "costume", "prop", "environment",
            "environment_reference", "model_3d", "visual_style", "material", "image", "video", "audio",
        ) else "other"

        for idx, raw_p in enumerate(file_paths or []):
            src = Path(raw_p)
            if not src.is_file():
                continue
            sha = compute_sha256(src)
            hashes.append(sha)
            dest_name = f"{global_asset_id}_v{version_number}_{idx}{src.suffix.lower()}"
            dest = self.files_dir / dest_name
            shutil.copy2(src, dest)
            stored_rel.append(dest_name)
            # Mirror in UnifiedAssetRegistry without duplicating asset systems
            self.unified.register_asset(
                asset_id=f"g_{global_asset_id}_v{version_number}_{idx}",
                asset_type=unified_cat,
                name=f"{name}_v{version_number}_{idx}",
                source_path=dest,
                media_type="image" if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else "other",
                source="global_library",
                allow_new_version=True,
                metadata={"global_asset_id": global_asset_id, "version_number": version_number, "sha256": sha},
            )
        return stored_rel, hashes

    def create_asset(
        self,
        *,
        asset_type: str,
        name: str,
        description: str,
        metadata: dict[str, Any] | None = None,
        reference_images: list[str] | None = None,
        file_paths: list[str | Path] | None = None,
        tags: list[str] | None = None,
        source_project_id: str | None = None,
        global_asset_id: str | None = None,
    ) -> GlobalAssetVersion:
        """Create a new Global Permanent Asset with UUID and immutable v1 snapshot."""
        atype = asset_type.strip().upper()
        if atype not in GLOBAL_ASSET_TYPES:
            raise ValueError(f"Unsupported global asset_type '{asset_type}'.")
        gid = global_asset_id or f"GLOBAL_{atype[:4]}_{uuid.uuid4().hex[:12]}"
        vid = f"VER_{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        meta = dict(metadata or {})
        tag_list = sorted({str(t).strip() for t in (tags or []) if str(t).strip()})
        stored_files, hashes = self._ingest_files(gid, 1, atype, name, file_paths)
        ref_imgs = list(reference_images or [])
        for rel in stored_files:
            if rel not in ref_imgs:
                ref_imgs.append(rel)

        chash = _content_hash(
            {"asset_type": atype, "name": name, "description": description, "metadata": meta, "tags": tag_list},
            hashes,
        )
        ver = GlobalAssetVersion(
            global_asset_id=gid,
            version_id=vid,
            version_number=1,
            asset_type=atype,
            name=name,
            description=description,
            metadata=meta,
            reference_images=ref_imgs,
            files=stored_files,
            tags=tag_list,
            created_at=now,
            updated_at=now,
            source_project_id=source_project_id,
            parent_version_id=None,
            content_hash=chash,
        )

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO global_assets (
                    global_asset_id, asset_type, name, source_project_id,
                    latest_version_id, latest_version_number, usage_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 1, 0, ?, ?)
                """,
                (gid, atype, name, source_project_id, vid, now, now),
            )
            conn.execute(
                """
                INSERT INTO global_asset_versions (
                    version_id, global_asset_id, version_number, asset_type, name, description,
                    metadata_json, reference_images_json, files_json, tags_json,
                    created_at, updated_at, source_project_id, parent_version_id, content_hash
                ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    vid, gid, atype, name, description,
                    json.dumps(meta, ensure_ascii=False),
                    json.dumps(ref_imgs, ensure_ascii=False),
                    json.dumps(stored_files, ensure_ascii=False),
                    json.dumps(tag_list, ensure_ascii=False),
                    now, now, source_project_id, chash,
                ),
            )
        return ver

    def create_new_version(
        self,
        global_asset_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        metadata: dict[str, Any] | None = None,
        reference_images: list[str] | None = None,
        file_paths: list[str | Path] | None = None,
        tags: list[str] | None = None,
        source_project_id: str | None = None,
    ) -> GlobalAssetVersion:
        """Create an immutable new version (vN+1) without overwriting historical versions."""
        latest = self.get_asset_version(global_asset_id)
        if latest is None:
            raise ValueError(f"Global asset '{global_asset_id}' not found.")
        next_num = latest.version_number + 1
        vid = f"VER_{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        new_name = name if name is not None else latest.name
        new_desc = description if description is not None else latest.description
        new_meta = {**latest.metadata, **(metadata or {})}
        new_tags = sorted({str(t).strip() for t in (tags if tags is not None else latest.tags) if str(t).strip()})
        stored_files, hashes = self._ingest_files(global_asset_id, next_num, latest.asset_type, new_name, file_paths)
        all_files = stored_files if stored_files else list(latest.files)
        new_refs = list(reference_images) if reference_images is not None else (stored_files or list(latest.reference_images))

        chash = _content_hash(
            {"asset_type": latest.asset_type, "name": new_name, "description": new_desc, "metadata": new_meta, "tags": new_tags},
            hashes or [latest.content_hash],
        )
        ver = GlobalAssetVersion(
            global_asset_id=global_asset_id,
            version_id=vid,
            version_number=next_num,
            asset_type=latest.asset_type,
            name=new_name,
            description=new_desc,
            metadata=new_meta,
            reference_images=new_refs,
            files=all_files,
            tags=new_tags,
            created_at=now,
            updated_at=now,
            source_project_id=source_project_id or latest.source_project_id,
            parent_version_id=latest.version_id,
            content_hash=chash,
        )

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO global_asset_versions (
                    version_id, global_asset_id, version_number, asset_type, name, description,
                    metadata_json, reference_images_json, files_json, tags_json,
                    created_at, updated_at, source_project_id, parent_version_id, content_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid, global_asset_id, next_num, latest.asset_type, new_name, new_desc,
                    json.dumps(new_meta, ensure_ascii=False),
                    json.dumps(new_refs, ensure_ascii=False),
                    json.dumps(all_files, ensure_ascii=False),
                    json.dumps(new_tags, ensure_ascii=False),
                    now, now, ver.source_project_id, latest.version_id, chash,
                ),
            )
            conn.execute(
                """
                UPDATE global_assets
                SET name = ?, latest_version_id = ?, latest_version_number = ?, updated_at = ?
                WHERE global_asset_id = ?
                """,
                (new_name, vid, next_num, now, global_asset_id),
            )
        return ver

    def _row_to_version(self, row: sqlite3.Row) -> GlobalAssetVersion:
        return GlobalAssetVersion(
            global_asset_id=row["global_asset_id"],
            version_id=row["version_id"],
            version_number=int(row["version_number"]),
            asset_type=row["asset_type"],
            name=row["name"],
            description=row["description"],
            metadata=json.loads(row["metadata_json"]),
            reference_images=json.loads(row["reference_images_json"]),
            files=json.loads(row["files_json"]),
            tags=json.loads(row["tags_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            source_project_id=row["source_project_id"],
            parent_version_id=row["parent_version_id"],
            content_hash=row["content_hash"],
        )

    def get_asset_version(self, global_asset_id: str, version_id: str | None = None) -> GlobalAssetVersion | None:
        with self._connect() as conn:
            if version_id:
                row = conn.execute(
                    "SELECT * FROM global_asset_versions WHERE global_asset_id = ? AND version_id = ?",
                    (global_asset_id, version_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM global_asset_versions WHERE global_asset_id = ? ORDER BY version_number DESC LIMIT 1",
                    (global_asset_id,),
                ).fetchone()
        return self._row_to_version(row) if row else None

    def list_versions(self, global_asset_id: str) -> list[GlobalAssetVersion]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM global_asset_versions WHERE global_asset_id = ? ORDER BY version_number ASC",
                (global_asset_id,),
            ).fetchall()
        return [self._row_to_version(r) for r in rows]

    def search_assets(
        self,
        *,
        query: str = "",
        asset_type: str | None = None,
        tags: list[str] | None = None,
        sort_by: str = "created_at",
    ) -> list[dict[str, Any]]:
        """Search latest versions across name, description, metadata (appearance/env/style), type, and tags."""
        order_col = "ga.usage_count DESC, ga.created_at DESC" if sort_by == "usage_count" else "ga.created_at DESC"
        sql = f"""
            SELECT ga.usage_count, v.*
            FROM global_assets ga
            JOIN global_asset_versions v ON v.version_id = ga.latest_version_id
            ORDER BY {order_col}
        """
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()

        q = query.strip().lower()
        req_tags = {t.strip().lower() for t in (tags or []) if t.strip()}
        req_type = asset_type.strip().upper() if asset_type else None
        results: list[dict[str, Any]] = []
        for r in rows:
            ver = self._row_to_version(r)
            if req_type and ver.asset_type != req_type:
                continue
            ver_tags_low = {t.lower() for t in ver.tags}
            if req_tags and not req_tags.issubset(ver_tags_low):
                continue
            if q:
                blob = " ".join(
                    [
                        ver.name,
                        ver.description,
                        ver.asset_type,
                        " ".join(ver.tags),
                        json.dumps(ver.metadata, ensure_ascii=False),
                    ]
                ).lower()
                if q not in blob:
                    continue
            item = ver.to_dict()
            item["usage_count"] = int(r["usage_count"])
            results.append(item)
        return results

    def link_asset_to_project(
        self,
        *,
        project_id: str,
        local_asset_id: str,
        global_asset_id: str,
        version_id: str | None = None,
        mode: str = "REFERENCE",
        project_role: str | None = None,
        local_overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Bind a Global Asset version into a Project via REFERENCE or FORK mode."""
        m = mode.strip().upper()
        if m not in PROJECT_LINK_MODES:
            raise ValueError(f"Unsupported mode '{mode}'. Must be REFERENCE or FORK.")
        ver = self.get_asset_version(global_asset_id, version_id)
        if ver is None:
            raise ValueError(f"Global asset '{global_asset_id}' (version={version_id}) not found.")

        now = _utc_now()
        ref_id = f"REF_{uuid.uuid4().hex[:12]}"
        overrides = dict(local_overrides or {})
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT ref_id FROM project_asset_refs WHERE project_id = ? AND local_asset_id = ?",
                (project_id, local_asset_id),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE project_asset_refs
                    SET global_asset_id = ?, version_id = ?, version_number = ?, mode = ?,
                        project_role = ?, local_overrides_json = ?, updated_at = ?
                    WHERE project_id = ? AND local_asset_id = ?
                    """,
                    (
                        ver.global_asset_id, ver.version_id, ver.version_number, m,
                        project_role, json.dumps(overrides, ensure_ascii=False), now,
                        project_id, local_asset_id,
                    ),
                )
                ref_id = existing["ref_id"]
            else:
                conn.execute(
                    """
                    INSERT INTO project_asset_refs (
                        ref_id, project_id, local_asset_id, global_asset_id, version_id,
                        version_number, mode, project_role, local_overrides_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ref_id, project_id, local_asset_id, ver.global_asset_id, ver.version_id,
                        ver.version_number, m, project_role, json.dumps(overrides, ensure_ascii=False), now, now,
                    ),
                )
                conn.execute(
                    "UPDATE global_assets SET usage_count = usage_count + 1 WHERE global_asset_id = ?",
                    (ver.global_asset_id,),
                )

        return {
            "ref_id": ref_id,
            "project_id": project_id,
            "local_asset_id": local_asset_id,
            "global_asset_id": ver.global_asset_id,
            "version_id": ver.version_id,
            "version_number": ver.version_number,
            "mode": m,
            "project_role": project_role,
            "local_overrides": overrides,
            "global_snapshot": ver.to_dict(),
        }

    def update_project_fork(
        self,
        *,
        project_id: str,
        local_asset_id: str,
        local_overrides: dict[str, Any],
        project_role: str | None = None,
    ) -> dict[str, Any]:
        """Modify a project-local asset link. Blocks direct mutation of global asset; requires FORK for structural overrides."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM project_asset_refs WHERE project_id = ? AND local_asset_id = ?",
                (project_id, local_asset_id),
            ).fetchone()
            if not row:
                raise ValueError(f"Project asset link '{project_id}/{local_asset_id}' not found.")
            if row["mode"] == "REFERENCE":
                # In REFERENCE mode, only role/performance metadata can be set; structural appearance changes require FORK
                forbidden = set(local_overrides.keys()) - {"project_role", "performance_state", "temporary_state"}
                if forbidden:
                    raise ValueError(
                        f"Cannot modify structural fields {sorted(forbidden)} in REFERENCE mode; FORK the asset first."
                    )
            merged = {**json.loads(row["local_overrides_json"]), **local_overrides}
            new_role = project_role if project_role is not None else row["project_role"]
            now = _utc_now()
            conn.execute(
                """
                UPDATE project_asset_refs
                SET project_role = ?, local_overrides_json = ?, updated_at = ?
                WHERE project_id = ? AND local_asset_id = ?
                """,
                (new_role, json.dumps(merged, ensure_ascii=False), now, project_id, local_asset_id),
            )
            return {
                "project_id": project_id,
                "local_asset_id": local_asset_id,
                "global_asset_id": row["global_asset_id"],
                "version_id": row["version_id"],
                "mode": row["mode"],
                "project_role": new_role,
                "local_overrides": merged,
            }

    def list_project_refs(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM project_asset_refs WHERE project_id = ? ORDER BY created_at ASC",
                (project_id,),
            ).fetchall()
        return [
            {
                "ref_id": r["ref_id"],
                "project_id": r["project_id"],
                "local_asset_id": r["local_asset_id"],
                "global_asset_id": r["global_asset_id"],
                "version_id": r["version_id"],
                "version_number": int(r["version_number"]),
                "mode": r["mode"],
                "project_role": r["project_role"],
                "local_overrides": json.loads(r["local_overrides_json"]),
            }
            for r in rows
        ]

    def detach_project(self, project_id: str) -> int:
        """Remove a deleted project's reference rows while preserving all Global Assets permanently."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM project_asset_refs WHERE project_id = ?", (project_id,))
            return cur.rowcount

    def resolve_file_path(self, filename: str) -> Path:
        target = (self.files_dir / Path(filename).name).resolve()
        if self.files_dir.resolve() not in target.parents or not target.is_file():
            raise FileNotFoundError(f"Global asset file '{filename}' not found.")
        return target

    def export_backup(self, backup_zip_path: str | Path) -> Path:
        """Export the entire Global Asset Library (SQLite DB + all files) into a portable zip archive."""
        out = Path(backup_zip_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(self.db_path, arcname="global_assets.db")
            for f in sorted(self.files_dir.iterdir()):
                if f.is_file():
                    zf.write(f, arcname=f"files/{f.name}")
        return out

    def restore_backup(self, backup_zip_path: str | Path) -> dict[str, Any]:
        """Restore Global Asset Library from a backup zip archive."""
        src = Path(backup_zip_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Backup archive '{src}' not found.")
        with zipfile.ZipFile(src, "r") as zf:
            names = zf.namelist()
            if "global_assets.db" not in names:
                raise ValueError("Invalid Global Asset backup archive: missing global_assets.db.")
            with open(self.db_path, "wb") as f_db:
                f_db.write(zf.read("global_assets.db"))
            for name in names:
                if name.startswith("files/") and not name.endswith("/"):
                    fname = Path(name).name
                    with open(self.files_dir / fname, "wb") as f_out:
                        f_out.write(zf.read(name))
        items = self.search_assets()
        return {"restored": True, "asset_count": len(items)}
