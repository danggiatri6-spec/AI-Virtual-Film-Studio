"""Unified Asset Model & Registry for AVFS, preserving logical proxy AssetSpec compatibility."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Logical Proxy Asset Specs (preserved for software.py / blender.py)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AssetSpec:
    """Renderer-independent proxy specification for a logical asset key."""

    key: str
    kind: str  # "set" | "prop" | "actor"
    dimensions: tuple[float, float, float]  # width (X), height (Y), depth (Z) in meters
    color: tuple[int, int, int]
    anchors: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    notes: str = ""


DEFAULT_ASSETS: dict[str, AssetSpec] = {
    "sets.modern_living_room": AssetSpec(
        key="sets.modern_living_room",
        kind="set",
        dimensions=(8.0, 3.0, 8.0),
        color=(215, 212, 205),
        notes="8m x 8m interior living room stage",
    ),
    "props.sofa_gray": AssetSpec(
        key="props.sofa_gray",
        kind="prop",
        dimensions=(2.1, 0.85, 0.9),
        color=(120, 126, 134),
        anchors={"left_seat": (-0.5, 0.45, 0.0), "right_seat": (0.5, 0.45, 0.0)},
        notes="Three-seat greybox sofa",
    ),
    "props.coffee_table_wood": AssetSpec(
        key="props.coffee_table_wood",
        kind="prop",
        dimensions=(1.2, 0.45, 0.65),
        color=(150, 108, 72),
        anchors={"top_center": (0.0, 0.45, 0.0)},
        notes="Rectangular wooden coffee table",
    ),
    "props.door_white": AssetSpec(
        key="props.door_white",
        kind="prop",
        dimensions=(0.95, 2.1, 0.12),
        color=(232, 232, 228),
        anchors={"threshold": (0.0, 0.0, 0.4)},
        notes="Standard interior door",
    ),
    "props.floor_lamp": AssetSpec(
        key="props.floor_lamp",
        kind="prop",
        dimensions=(0.35, 1.65, 0.35),
        color=(218, 192, 132),
        anchors={"beside": (0.4, 0.0, 0.0)},
        notes="Standing floor lamp",
    ),
    "actors.female_base": AssetSpec(
        key="actors.female_base",
        kind="actor",
        dimensions=(0.48, 1.68, 0.32),
        color=(212, 108, 126),
        notes="Female humanoid proxy rig",
    ),
    "actors.male_base": AssetSpec(
        key="actors.male_base",
        kind="actor",
        dimensions=(0.54, 1.78, 0.36),
        color=(86, 136, 196),
        notes="Male humanoid proxy rig",
    ),
}


def resolve_asset(asset_key: str | None, kind_hint: str = "prop") -> AssetSpec:
    """Resolve a logical asset key to a deterministic proxy specification."""
    if asset_key and asset_key in DEFAULT_ASSETS:
        return DEFAULT_ASSETS[asset_key]
    if kind_hint == "actor":
        return AssetSpec(
            key=asset_key or "actors.default",
            kind="actor",
            dimensions=(0.5, 1.72, 0.34),
            color=(140, 170, 140),
        )
    if kind_hint == "set":
        return AssetSpec(
            key=asset_key or "sets.default",
            kind="set",
            dimensions=(8.0, 3.0, 8.0),
            color=(210, 210, 210),
        )
    return AssetSpec(
        key=asset_key or "props.default",
        kind="prop",
        dimensions=(0.8, 0.8, 0.8),
        color=(165, 155, 140),
    )


# ---------------------------------------------------------------------------
# Unified Asset Model & Registry (MVP-11.5)
# ---------------------------------------------------------------------------

ASSET_CATEGORIES: tuple[str, ...] = (
    "video",
    "image",
    "audio",
    "character",
    "character_reference",
    "wardrobe_reference",
    "costume",
    "hair_reference",
    "accessory_reference",
    "scene",
    "prop",
    "environment",
    "environment_reference",
    "model_3d",
    "visual_style",
    "material",
    "generated_output",
    "other",
)

_SAFE_ASSET_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


class AssetRegistryError(ValueError):
    """Raised on invalid asset IDs, missing files, hash mismatches, or sandbox violations."""


@dataclass
class UnifiedAsset:
    """Common versioned asset record for physical media and logical/structured assets."""

    asset_id: str
    asset_type: str
    name: str
    description: str = ""
    storage_uri: str | None = None
    media_type: str | None = None
    file_extension: str | None = None
    file_size: int | None = None
    sha256: str | None = None
    version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    source: str = "manual"
    created_at: str = ""
    updated_at: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest for a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def validate_asset_id(asset_id: str) -> str:
    if not isinstance(asset_id, str) or ".." in asset_id or not _SAFE_ASSET_ID_RE.fullmatch(asset_id):
        raise AssetRegistryError(
            f"Invalid asset_id '{asset_id}': must match ^[a-zA-Z0-9][a-zA-Z0-9._-]{{0,63}}$ without '..'."
        )
    return asset_id


class UnifiedAssetRegistry:
    """Sandboxed, SHA-256-deduplicated, versioned asset registry with legacy media fallback."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.store_dir = (self.root / "asset_store").resolve()
        self.index_file = self.root / "asset_registry.json"
        self.legacy_media_file = self.root / "media_registry.json"
        self.root.mkdir(parents=True, exist_ok=True)
        self.store_dir.mkdir(parents=True, exist_ok=True)

    def _load_raw(self) -> dict[str, list[dict[str, Any]]]:
        data: dict[str, list[dict[str, Any]]] = {}
        if self.index_file.is_file():
            raw = json.loads(self.index_file.read_text(encoding="utf-8"))
            data = raw.get("assets", {})

        # Non-destructive compatibility read of legacy media_registry.json
        if self.legacy_media_file.is_file():
            legacy = json.loads(self.legacy_media_file.read_text(encoding="utf-8")).get("assets", {})
            for aid, rec in legacy.items():
                if aid not in data:
                    rel_uri = rec.get("file_path")
                    ext = Path(rel_uri).suffix.lower() if rel_uri else None
                    data[aid] = [
                        {
                            "asset_id": aid,
                            "asset_type": rec.get("media_type", "other"),
                            "name": aid,
                            "description": "Migrated legacy media asset",
                            "storage_uri": rel_uri,
                            "media_type": rec.get("media_type"),
                            "file_extension": ext,
                            "file_size": None,
                            "sha256": rec.get("checksum"),
                            "version": 1,
                            "metadata": {
                                "duration": rec.get("duration"),
                                "resolution": rec.get("resolution"),
                                "frame_rate": rec.get("frame_rate"),
                                **(rec.get("metadata") or {}),
                            },
                            "tags": ["legacy_media"],
                            "source": rec.get("source_type", "imported"),
                            "created_at": "",
                            "updated_at": "",
                        }
                    ]
        return data

    def _save_raw(self, assets: dict[str, list[dict[str, Any]]]) -> None:
        self.index_file.write_text(json.dumps({"assets": assets}, indent=2), encoding="utf-8")

    def register_asset(
        self,
        *,
        asset_type: str,
        name: str,
        asset_id: str | None = None,
        description: str = "",
        source_path: str | Path | None = None,
        media_type: str | None = None,
        metadata: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        source: str = "manual",
        allow_new_version: bool = False,
    ) -> tuple[UnifiedAsset, bool]:
        """Register a physical or logical asset.

        Returns `(UnifiedAsset, is_duplicate)`.
        When `source_path` has an identical SHA-256 to an existing asset, deduplicates
        without duplicating physical file storage.
        """
        if asset_type not in ASSET_CATEGORIES:
            raise AssetRegistryError(f"Invalid asset_type '{asset_type}'. Expected one of {ASSET_CATEGORIES}.")
        if not name or not isinstance(name, str):
            raise AssetRegistryError("Asset 'name' must be a non-empty string.")

        data = self._load_raw()
        now = _utc_now()

        storage_uri: str | None = None
        file_ext: str | None = None
        file_size: int | None = None
        sha: str | None = None

        if source_path is not None:
            src = Path(source_path).resolve()
            if not src.is_file():
                raise AssetRegistryError(f"Source file not found: {src}")
            file_ext = src.suffix.lower()
            file_size = src.stat().st_size
            sha = compute_sha256(src)

            # Deduplicate identical content across assets
            for versions in data.values():
                latest = versions[-1]
                if latest.get("sha256") == sha and not (allow_new_version and asset_id == latest["asset_id"]):
                    return UnifiedAsset(**latest), True

        aid = asset_id or (f"asset-{sha[:12]}" if sha else f"asset-{len(data) + 1:04d}")
        validate_asset_id(aid)

        if aid in data and not allow_new_version:
            raise AssetRegistryError(f"Asset '{aid}' already exists (pass allow_new_version=True to create a new version).")

        next_version = (max(v["version"] for v in data[aid]) + 1) if aid in data else 1

        if source_path is not None:
            dest = (self.store_dir / f"{aid}_v{next_version}{file_ext}").resolve()
            if self.store_dir not in dest.parents:
                raise AssetRegistryError("Destination path escapes asset_store.")
            shutil.copy2(Path(source_path).resolve(), dest)
            storage_uri = dest.relative_to(self.root).as_posix()

        created = data[aid][0]["created_at"] if aid in data and data[aid][0].get("created_at") else now
        record = UnifiedAsset(
            asset_id=aid,
            asset_type=asset_type,
            name=name,
            description=description,
            storage_uri=storage_uri,
            media_type=media_type,
            file_extension=file_ext,
            file_size=file_size,
            sha256=sha,
            version=next_version,
            metadata=dict(metadata or {}),
            tags=list(tags or []),
            source=source,
            created_at=created,
            updated_at=now,
        )
        data.setdefault(aid, []).append(asdict(record))
        self._save_raw(data)
        return record, False

    def get_asset(self, asset_id: str, *, version: int | None = None) -> UnifiedAsset:
        validate_asset_id(asset_id)
        data = self._load_raw()
        if asset_id not in data or not data[asset_id]:
            raise AssetRegistryError(f"Asset '{asset_id}' not found.")
        versions = data[asset_id]
        if version is None:
            return UnifiedAsset(**versions[-1])
        for v in versions:
            if v["version"] == version:
                return UnifiedAsset(**v)
        raise AssetRegistryError(f"Asset '{asset_id}' version {version} not found.")

    def get_asset_versions(self, asset_id: str) -> list[UnifiedAsset]:
        validate_asset_id(asset_id)
        data = self._load_raw()
        if asset_id not in data:
            raise AssetRegistryError(f"Asset '{asset_id}' not found.")
        return [UnifiedAsset(**v) for v in data[asset_id]]

    def list_assets(self, *, asset_type: str | None = None, tag: str | None = None) -> list[UnifiedAsset]:
        data = self._load_raw()
        out: list[UnifiedAsset] = []
        for versions in data.values():
            latest = UnifiedAsset(**versions[-1])
            if asset_type is not None and latest.asset_type != asset_type:
                continue
            if tag is not None and tag not in latest.tags:
                continue
            out.append(latest)
        return out

    def search_assets(
        self,
        query: str = "",
        *,
        asset_type: str | None = None,
        tags: list[str] | None = None,
    ) -> list[UnifiedAsset]:
        q = query.strip().lower()
        results: list[UnifiedAsset] = []
        for asset in self.list_assets(asset_type=asset_type):
            if tags and not set(tags).issubset(set(asset.tags)):
                continue
            if not q or q in asset.asset_id.lower() or q in asset.name.lower() or q in asset.description.lower():
                results.append(asset)
        return results

    def resolve_storage_path(self, asset_id: str, *, version: int | None = None) -> Path:
        asset = self.get_asset(asset_id, version=version)
        if not asset.storage_uri:
            raise AssetRegistryError(f"Asset '{asset_id}' is a logical asset with no physical file.")
        if ".." in asset.storage_uri or asset.storage_uri.startswith("/"):
            raise AssetRegistryError(f"Unsafe storage_uri '{asset.storage_uri}'.")
        resolved = (self.root / asset.storage_uri).resolve()
        if self.root not in resolved.parents:
            raise AssetRegistryError(f"Asset path '{resolved}' escapes registry root.")
        if not resolved.is_file():
            raise AssetRegistryError(f"Asset file missing on disk: {resolved}")
        return resolved

    def verify_asset(self, asset_id: str, *, version: int | None = None) -> dict[str, Any]:
        """Verify existence, sandbox boundary, and SHA-256 integrity of a registered asset."""
        asset = self.get_asset(asset_id, version=version)
        if not asset.storage_uri:
            return {"asset_id": asset.asset_id, "version": asset.version, "valid": True, "logical": True}
        path = self.resolve_storage_path(asset_id, version=version)
        actual_sha = compute_sha256(path)
        if asset.sha256 and actual_sha != asset.sha256:
            raise AssetRegistryError(
                f"SHA-256 mismatch for '{asset_id}' v{asset.version}: expected {asset.sha256}, got {actual_sha}."
            )
        return {
            "asset_id": asset.asset_id,
            "version": asset.version,
            "valid": True,
            "logical": False,
            "sha256": actual_sha,
            "path": str(path),
        }
