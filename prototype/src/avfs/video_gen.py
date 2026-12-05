"""Provider-independent asynchronous AI Video Generation Adapter."""
from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .media_registry import MediaAsset, MediaAssetRegistry


class VideoGenerationProvider(Protocol):
    """Provider-independent interface for asynchronous AI video generation."""

    provider_name: str
    model_name: str

    def generate_video(
        self,
        prompt: str,
        *,
        reference_assets: list[str] | None = None,
        duration: float = 4.0,
        parameters: dict[str, Any] | None = None,
    ) -> str: ...

    def get_generation_status(self, task_id: str) -> dict[str, Any]: ...

    def retrieve_video(
        self,
        task_id: str,
        registry: MediaAssetRegistry,
        *,
        asset_id: str | None = None,
    ) -> MediaAsset: ...

    def cancel_generation(self, task_id: str) -> dict[str, Any]: ...


@dataclass
class _MockTask:
    task_id: str
    prompt: str
    reference_assets: list[str]
    duration: float
    parameters: dict[str, Any]
    status: str = "completed"
    output_asset_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def _minimal_mp4_bytes(tag: bytes = b"isom") -> bytes:
    """Create a minimal valid ISO-BMFF MP4 container header for mock/test video fixtures."""
    ftyp_body = tag + struct.pack(">I", 512) + b"isomiso2mp41"
    ftyp = struct.pack(">I", 8 + len(ftyp_body)) + b"ftyp" + ftyp_body
    free_body = b"AVFS_MOCK_VIDEO"
    free = struct.pack(">I", 8 + len(free_body)) + b"free" + free_body
    return ftyp + free


class MockVideoGenerationProvider:
    """Deterministic zero-credential mock video generation provider for testing and offline prototyping."""

    provider_name = "mock-video-provider"
    model_name = "mock-gen-v1"

    def __init__(self, work_dir: str | Path) -> None:
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self._tasks: dict[str, _MockTask] = {}

    def generate_video(
        self,
        prompt: str,
        *,
        reference_assets: list[str] | None = None,
        duration: float = 4.0,
        parameters: dict[str, Any] | None = None,
    ) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        tid = f"task-{uuid.uuid4().hex[:10]}"
        self._tasks[tid] = _MockTask(
            task_id=tid,
            prompt=prompt,
            reference_assets=list(reference_assets or []),
            duration=float(duration),
            parameters=dict(parameters or {}),
            status="completed",
        )
        return tid

    def get_generation_status(self, task_id: str) -> dict[str, Any]:
        if task_id not in self._tasks:
            raise KeyError(f"Unknown generation task_id '{task_id}'.")
        t = self._tasks[task_id]
        return {
            "task_id": t.task_id,
            "provider": self.provider_name,
            "model": self.model_name,
            "status": t.status,
            "duration": t.duration,
            "output_asset_id": t.output_asset_id,
        }

    def retrieve_video(
        self,
        task_id: str,
        registry: MediaAssetRegistry,
        *,
        asset_id: str | None = None,
    ) -> MediaAsset:
        if task_id not in self._tasks:
            raise KeyError(f"Unknown generation task_id '{task_id}'.")
        t = self._tasks[task_id]
        if t.status == "cancelled":
            raise RuntimeError(f"Task '{task_id}' was cancelled.")

        tmp_mp4 = self.work_dir / f"{task_id}.mp4"
        # Include task prompt bytes in free box so distinct prompts yield distinct checksums
        payload = _minimal_mp4_bytes() + t.prompt.encode("utf-8")
        tmp_mp4.write_bytes(payload)

        res = t.parameters.get("resolution", [1280, 720])
        fps = float(t.parameters.get("fps", 24.0))
        asset, _ = registry.import_media(
            tmp_mp4,
            asset_id=asset_id,
            source_type="generated",
            duration=t.duration,
            resolution=res,
            frame_rate=fps,
            metadata={
                "provider": self.provider_name,
                "model": self.model_name,
                "prompt": t.prompt,
                "reference_assets": t.reference_assets,
                "task_id": task_id,
                "parameters": t.parameters,
            },
        )
        t.output_asset_id = asset.asset_id
        return asset

    def cancel_generation(self, task_id: str) -> dict[str, Any]:
        if task_id not in self._tasks:
            raise KeyError(f"Unknown generation task_id '{task_id}'.")
        t = self._tasks[task_id]
        t.status = "cancelled"
        return {"task_id": task_id, "status": "cancelled"}
