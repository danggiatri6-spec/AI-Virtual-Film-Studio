"""Renderer adapters for AVFS with separate Preview and Final render modes."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .blender import compute_representative_timestamps, find_blender, render_with_blender
from .software import render_with_software


def render_scene(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    backend: str = "auto",
    mode: str = "preview",
    width: int | None = None,
    height: int | None = None,
    fps: float | None = None,
    keyframes_only: bool = False,
    blender_path: str | None = None,
    hud: bool = True,
    mp4_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render a film scene in 'preview' (fast low-res/low-fps) or 'final' (full 720p/24fps) mode."""
    if backend not in ("auto", "software", "blender"):
        raise ValueError(f"Unsupported render backend: {backend}")
    if mode not in ("preview", "final"):
        raise ValueError(f"Unsupported render mode: {mode} (expected 'preview' or 'final')")

    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    if mode == "preview":
        eff_width = width if width is not None else 480
        eff_height = height if height is not None else 270
        eff_fps = fps if fps is not None else 3.0
        timestamps = compute_representative_timestamps(scene) if keyframes_only else None
    else:
        eff_width = width if width is not None else 1280
        eff_height = height if height is not None else 720
        eff_fps = fps if fps is not None else float(film["fps"])
        timestamps = None

    use_blender = backend == "blender" or (backend == "auto" and find_blender(blender_path) is not None)
    if use_blender:
        result = render_with_blender(
            film,
            output_dir,
            scene_id=scene["id"],
            width=eff_width,
            height=eff_height,
            fps=eff_fps,
            timestamps=timestamps,
            blender_path=blender_path,
            mp4_path=mp4_path,
        )
    else:
        result = render_with_software(
            film,
            output_dir,
            scene_id=scene["id"],
            width=eff_width,
            height=eff_height,
            fps=eff_fps,
            timestamps=timestamps,
            hud=hud,
        )
    result["mode"] = mode
    return result
