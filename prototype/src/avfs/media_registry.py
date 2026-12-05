"""Media-specific asset facade backed by UnifiedAssetRegistry."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .assets import AssetRegistryError, UnifiedAsset, UnifiedAssetRegistry, compute_sha256

MEDIA_EXTENSIONS: dict[str, str] = {
    ".mp4": "video",
    ".mov": "video",
    ".webm": "video",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".wav": "audio",
    ".mp3": "audio",
}


class MediaRegistryError(AssetRegistryError):
    """Raised on invalid media files, sandbox violations, or missing assets."""


@dataclass
class MediaAsset:
    """Media-focused view over a UnifiedAsset record."""

    asset_id: str
    file_path: str
    media_type: str
    duration: float | None = None
    resolution: list[int] | None = None
    frame_rate: float | None = None
    source_type: str = "imported"
    checksum: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_unified(cls, u: UnifiedAsset) -> MediaAsset:
        meta = dict(u.metadata or {})
        return cls(
            asset_id=u.asset_id,
            file_path=u.storage_uri or "",
            media_type=u.media_type or u.asset_type,
            duration=meta.get("duration"),
            resolution=meta.get("resolution"),
            frame_rate=meta.get("frame_rate"),
            source_type=u.source,
            checksum=u.sha256 or "",
            metadata={k: v for k, v in meta.items() if k not in ("duration", "resolution", "frame_rate")},
        )


def _validate_magic(path: Path, ext: str) -> None:
    if path.stat().st_size == 0:
        raise MediaRegistryError(f"Media file '{path.name}' is empty.")
    head = path.read_bytes()[:16]
    if ext == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        raise MediaRegistryError(f"Invalid PNG header in '{path.name}'.")
    if ext in (".jpg", ".jpeg") and not head.startswith(b"\xff\xd8\xff"):
        raise MediaRegistryError(f"Invalid JPEG header in '{path.name}'.")
    if ext == ".wav" and not (head.startswith(b"RIFF") and head[8:12] == b"WAVE"):
        raise MediaRegistryError(f"Invalid WAV header in '{path.name}'.")
    if ext in (".mp4", ".mov") and b"ftyp" not in head[:12]:
        raise MediaRegistryError(f"Invalid ISO BMFF ({ext}) header in '{path.name}'.")
    if ext == ".webm" and not head.startswith(b"\x1a\x45\xdf\xa3"):
        raise MediaRegistryError(f"Invalid WebM header in '{path.name}'.")


class MediaAssetRegistry:
    """Media-specific registry delegating storage, hashing, and sandboxing to UnifiedAssetRegistry."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.unified = UnifiedAssetRegistry(self.root)

    def list_assets(self) -> list[MediaAsset]:
        return [
            MediaAsset.from_unified(a)
            for a in self.unified.list_assets()
            if a.media_type in ("video", "image", "audio") or a.asset_type in ("video", "image", "audio")
        ]

    def get_asset(self, asset_id: str) -> MediaAsset:
        try:
            u = self.unified.get_asset(asset_id)
        except AssetRegistryError as exc:
            raise MediaRegistryError(f"Media {exc}") from exc
        return MediaAsset.from_unified(u)

    def resolve_asset_path(self, asset_id: str) -> Path:
        try:
            return self.unified.resolve_storage_path(asset_id)
        except AssetRegistryError as exc:
            raise MediaRegistryError(str(exc)) from exc

    def import_media(
        self,
        source_path: str | Path,
        *,
        asset_id: str | None = None,
        source_type: str = "imported",
        duration: float | None = None,
        resolution: list[int] | None = None,
        frame_rate: float | None = None,
        metadata: dict[str, Any] | None = None,
        copy_file: bool = True,
    ) -> tuple[MediaAsset, bool]:
        """Validate media header, deduplicate by SHA-256, and register via UnifiedAssetRegistry."""
        src = Path(source_path).resolve()
        if not src.is_file():
            raise MediaRegistryError(f"Source file not found: {src}")
        ext = src.suffix.lower()
        if ext not in MEDIA_EXTENSIONS:
            raise MediaRegistryError(f"Unsupported media extension '{ext}'.")
        _validate_magic(src, ext)

        mtype = MEDIA_EXTENSIONS[ext]
        sha = compute_sha256(src)
        aid = asset_id or f"media-{sha[:12]}"
        merged_meta = {
            "duration": duration,
            "resolution": resolution,
            "frame_rate": frame_rate,
            **(metadata or {}),
        }
        try:
            u, is_dup = self.unified.register_asset(
                asset_id=aid,
                asset_type=mtype,
                name=aid,
                source_path=src,
                media_type=mtype,
                metadata=merged_meta,
                source=source_type,
            )
        except AssetRegistryError as exc:
            raise MediaRegistryError(str(exc)) from exc
        return MediaAsset.from_unified(u), is_dup
