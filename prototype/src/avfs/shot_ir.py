"""Unified backwards-compatible Shot IR for deterministic, generative, and hybrid shots."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .blocking import BlockingBeat

PRODUCTION_MODES: tuple[str, ...] = ("deterministic", "generative", "hybrid")
PRODUCTION_STATUSES: tuple[str, ...] = (
    "pending",
    "ready",
    "rendering",
    "generating",
    "completed",
    "failed",
)


@dataclass
class ShotIR:
    """Normalized Shot Intermediate Representation preserving existing avfs-film fields."""

    shot_id: str
    scene_id: str
    duration: float
    production_mode: str = "deterministic"
    characters: list[str] = field(default_factory=list)
    environment: str | None = None
    camera_description: str | None = None
    visual_style: str | None = None
    story_beat: str | None = None
    input_references: list[str] = field(default_factory=list)
    continuity_in: dict[str, Any] = field(default_factory=dict)
    continuity_out: dict[str, Any] = field(default_factory=dict)
    production_status: str = "pending"
    media_asset: str | None = None
    generation_metadata: dict[str, Any] | None = None
    blocking_beats: list[BlockingBeat] = field(default_factory=list)

    @classmethod
    def from_shot(cls, scene_id: str, shot: dict[str, Any], default_duration: float = 0.0) -> ShotIR:
        start = float(shot.get("start", 0.0))
        end = float(shot.get("end", default_duration))
        dur = round(max(0.0, end - start), 6)
        mode = shot.get("production_mode", "deterministic")
        status = shot.get("production_status", "ready" if mode == "deterministic" else "pending")
        raw_blocking = shot.get("blocking_beats", [])
        if not isinstance(raw_blocking, list):
            raise ValueError("blocking_beats must be a list")
        return cls(
            shot_id=shot["id"],
            scene_id=scene_id,
            duration=dur,
            production_mode=mode,
            characters=list(shot.get("characters", [])),
            environment=shot.get("environment"),
            camera_description=shot.get("camera_description"),
            visual_style=shot.get("visual_style"),
            story_beat=shot.get("story_beat"),
            input_references=list(shot.get("input_references", [])),
            continuity_in=dict(shot.get("continuity_in", {})),
            continuity_out=dict(shot.get("continuity_out", {})),
            production_status=status,
            media_asset=shot.get("media_asset"),
            generation_metadata=dict(shot["generation_metadata"]) if "generation_metadata" in shot and shot["generation_metadata"] is not None else None,
            blocking_beats=[BlockingBeat.from_dict(item) for item in raw_blocking],
        )
