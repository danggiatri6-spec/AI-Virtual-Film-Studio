"""Renderer adapters for AVFS (deterministic software 3D preview + optional Blender)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .blender import find_blender, render_with_blender
from .software import render_with_software


def render_scene(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    backend: str = "auto",
    width: int = 640,
    height: int = 360,
    fps: float | None = None,
    blender_path: str | None = None,
    hud: bool = True,
    mp4_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render a film scene to a deterministic PNG image sequence (and optional MP4 with Blender)."""
    if backend not in ("auto", "software", "blender"):
        raise ValueError(f"Unsupported render backend: {backend}")

    use_blender = backend == "blender" or (backend == "auto" and find_blender(blender_path) is not None)
    if use_blender:
        return render_with_blender(
            film,
            output_dir,
            scene_id=scene_id,
            width=width,
            height=height,
            fps=fps,
            blender_path=blender_path,
            mp4_path=mp4_path,
        )
    return render_with_software(
        film,
        output_dir,
        scene_id=scene_id,
        width=width,
        height=height,
        fps=fps,
        hud=hud,
    )
