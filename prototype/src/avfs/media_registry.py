"""Unified Media Asset Registry with safe import, sandboxing, validation, and deduplication."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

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

_ASSET_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")


class MediaRegistryError(ValueError):
    """Raised on invalid media files, sandbox violations, or missing assets."""


@dataclass
class MediaAsset:
    """Registered media asset reusable across scenes and episodes."""

    asset_id: str
    file_path: str  # relative to registry root
    media_type: str  # "video" | "image" | "audio"
    duration: float | None = None
    resolution: list[int] | None = None  # [width, height]
    frame_rate: float | None = None
    source_type: str = "imported"  # "imported" | "generated" | "rendered"
    checksum: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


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


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class MediaAssetRegistry:
    """Sandboxed, checksum-deduplicated media asset registry."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.store_dir = (self.root / "media_store").resolve()
        self.index_file = self.root / "media_registry.json"
        self.root.mkdir(parents=True, exist_ok=True)
        self.store_dir.mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> dict[str, dict[str, Any]]:
        if not self.index_file.is_file():
            return {}
        return json.loads(self.index_file.read_text(encoding="utf-8")).get("assets", {})

    def _save_index(self, assets: dict[str, dict[str, Any]]) -> None:
        self.index_file.write_text(json.dumps({"assets": assets}, indent=2), encoding="utf-8")

    def list_assets(self) -> list[MediaAsset]:
        return [MediaAsset(**entry) for entry in self._load_index().values()]

    def get_asset(self, asset_id: str) -> MediaAsset:
        if not _ASSET_ID_RE.fullmatch(asset_id):
            raise MediaRegistryError(f"Invalid asset_id '{asset_id}'.")
        assets = self._load_index()
        if asset_id not in assets:
            raise MediaRegistryError(f"Media asset '{asset_id}' not found.")
        return MediaAsset(**assets[asset_id])

    def resolve_asset_path(self, asset_id: str) -> Path:
        asset = self.get_asset(asset_id)
        resolved = (self.root / asset.file_path).resolve()
        if self.store_dir not in resolved.parents:
            raise MediaRegistryError(f"Asset path '{resolved}' escapes media_store.")
        if not resolved.is_file():
            raise MediaRegistryError(f"Asset file missing on disk: {resolved}")
        return resolved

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
        """Validate, deduplicate, and import a media file into media_store.

        Returns `(MediaAsset, is_duplicate)`.
        """
        src = Path(source_path).resolve()
        if not src.is_file():
            raise MediaRegistryError(f"Source file not found: {src}")
        ext = src.suffix.lower()
        if ext not in MEDIA_EXTENSIONS:
            raise MediaRegistryError(f"Unsupported media extension '{ext}'.")
        _validate_magic(src, ext)

        checksum = _sha256_file(src)
        assets = self._load_index()

        # Duplicate detection by SHA-256 checksum
        for existing in assets.values():
            if existing.get("checksum") == checksum:
                return MediaAsset(**existing), True

        aid = asset_id or f"media-{checksum[:12]}"
        if not _ASSET_ID_RE.fullmatch(aid):
            raise MediaRegistryError(f"Invalid asset_id '{aid}'.")
        if aid in assets:
            raise MediaRegistryError(f"Asset id '{aid}' already exists with different content.")

        dest = (self.store_dir / f"{aid}{ext}").resolve()
        if self.store_dir not in dest.parents:
            raise MediaRegistryError("Destination escapes media_store.")
        if copy_file or src != dest:
            shutil.copy2(src, dest)

        rel_path = dest.relative_to(self.root).as_posix()
        record = MediaAsset(
            asset_id=aid,
            file_path=rel_path,
            media_type=MEDIA_EXTENSIONS[ext],
            duration=duration,
            resolution=resolution,
            frame_rate=frame_rate,
            source_type=source_type,
            checksum=checksum,
            metadata=metadata or {},
        )
        assets[aid] = asdict(record)
        self._save_index(assets)
        return record, False
