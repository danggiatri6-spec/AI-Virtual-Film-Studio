"""Shot-level dependency tracking and incremental rendering for AVFS."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .render.blender import find_blender, render_with_blender
from .render.software import render_with_software


def _keyframes_for_window(keyframes: list[dict[str, Any]], start: float, end: float) -> list[dict[str, Any]]:
    """Return the minimal subset of keyframes that influence interpolation in [start, end]."""
    if not keyframes:
        return []
    before = [kf for kf in keyframes if kf["time"] <= start]
    inside = [kf for kf in keyframes if start < kf["time"] < end]
    after = [kf for kf in keyframes if kf["time"] >= end]
    selected: list[dict[str, Any]] = []
    if before:
        selected.append(before[-1])
    selected.extend(inside)
    if after:
        selected.append(after[0])
    return selected


def compute_shot_hash(
    scene: dict[str, Any],
    shot: dict[str, Any],
    render_settings: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 hash of all inputs affecting a single shot."""
    start = float(shot.get("start", 0.0))
    end = float(shot.get("end", scene["duration"]))

    actor_slices: list[dict[str, Any]] = []
    for actor in scene.get("actors", []):
        tracks = [
            tr
            for tr in actor.get("action_tracks", [])
            if float(tr["end"]) >= start and float(tr["start"]) <= end
        ]
        kfs = _keyframes_for_window(actor.get("keyframes", []), start, end)
        actor_slices.append(
            {
                "id": actor["id"],
                "asset": actor.get("asset"),
                "action_tracks": tracks,
                "keyframes": kfs,
            }
        )

    payload = {
        "scene_id": scene["id"],
        "props": scene.get("props", []),
        "shot": shot,
        "actors": actor_slices,
        "render_settings": render_settings or {},
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_dependency_manifest(
    film: dict[str, Any],
    *,
    scene_id: str | None = None,
    render_settings: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build shot-level dependency manifest for a scene."""
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]
    manifest: dict[str, dict[str, Any]] = {}
    for shot in scene.get("shots", []):
        sid = shot["id"]
        manifest[sid] = {
            "shot_id": sid,
            "start": float(shot.get("start", 0.0)),
            "end": float(shot.get("end", scene["duration"])),
            "hash": compute_shot_hash(scene, shot, render_settings),
        }
    return manifest


def diff_shots(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    render_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare current shot hashes against cached manifest in output_dir."""
    out = Path(output_dir)
    cache_file = out / "_avfs_cache.json"
    old_manifest: dict[str, Any] = {}
    if cache_file.exists():
        try:
            old_manifest = json.loads(cache_file.read_text(encoding="utf-8")).get("shots", {})
        except (OSError, json.JSONDecodeError):
            old_manifest = {}

    new_manifest = compute_dependency_manifest(film, scene_id=scene_id, render_settings=render_settings)
    dirty: list[str] = []
    clean: list[str] = []
    for sid, info in new_manifest.items():
        shot_dir = out / "shots" / sid
        has_frames = shot_dir.exists() and any(shot_dir.glob("frame_*.png"))
        if has_frames and sid in old_manifest and old_manifest[sid].get("hash") == info["hash"]:
            clean.append(sid)
        else:
            dirty.append(sid)

    return {"dirty_shots": dirty, "clean_shots": clean, "manifest": new_manifest}


def _shot_timestamps(shot: dict[str, Any], fps: float, keyframes_only: bool) -> list[float]:
    start = float(shot["start"])
    end = float(shot["end"])
    if keyframes_only:
        return [round(start + (end - start) * 0.5, 4)]
    count = max(1, int(round((end - start) * fps)))
    return [min(end, round(start + i / fps, 6)) for i in range(count)]


def render_incremental_shots(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    shot_id: str | None = None,
    backend: str = "auto",
    mode: str = "preview",
    width: int | None = None,
    height: int | None = None,
    fps: float | None = None,
    keyframes_only: bool = False,
    blender_path: str | None = None,
    hud: bool = True,
) -> dict[str, Any]:
    """Render either a single shot (`shot_id`) or only dirty shots (`incremental`) into output_dir/shots/<id>/."""
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    eff_width = width if width is not None else (480 if mode == "preview" else 1280)
    eff_height = height if height is not None else (270 if mode == "preview" else 720)
    eff_fps = fps if fps is not None else (3.0 if mode == "preview" else float(film["fps"]))

    use_blender = backend == "blender" or (backend == "auto" and find_blender(blender_path) is not None)
    eff_backend = "blender" if use_blender else "software"
    settings = {
        "backend": eff_backend,
        "mode": mode,
        "width": eff_width,
        "height": eff_height,
        "fps": eff_fps,
        "keyframes_only": keyframes_only,
    }

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    diff = diff_shots(film, out, scene_id=scene["id"], render_settings=settings)
    manifest = diff["manifest"]

    if shot_id is not None:
        target_shots = [s for s in scene.get("shots", []) if s["id"] == shot_id]
        if not target_shots:
            raise ValueError(f"Shot '{shot_id}' not found in scene '{scene['id']}'.")
        to_render = [shot_id]
        skipped = [s["id"] for s in scene.get("shots", []) if s["id"] != shot_id]
    else:
        to_render = diff["dirty_shots"]
        skipped = diff["clean_shots"]

    shot_map = {s["id"]: s for s in scene.get("shots", [])}
    shot_outputs: dict[str, Any] = {}

    for sid in to_render:
        shot_dir = out / "shots" / sid
        ts = _shot_timestamps(shot_map[sid], eff_fps, keyframes_only)
        if use_blender:
            res = render_with_blender(
                film,
                shot_dir,
                scene_id=scene["id"],
                width=eff_width,
                height=eff_height,
                fps=eff_fps,
                timestamps=ts,
                blender_path=blender_path,
            )
        else:
            res = render_with_software(
                film,
                shot_dir,
                scene_id=scene["id"],
                width=eff_width,
                height=eff_height,
                fps=eff_fps,
                timestamps=ts,
                hud=hud,
            )
        shot_outputs[sid] = res

    # Persist updated cache manifest
    cache_file = out / "_avfs_cache.json"
    existing: dict[str, Any] = {}
    if cache_file.exists():
        try:
            existing = json.loads(cache_file.read_text(encoding="utf-8")).get("shots", {})
        except (OSError, json.JSONDecodeError):
            existing = {}
    for sid in to_render:
        existing[sid] = manifest[sid]
    cache_file.write_text(json.dumps({"scene_id": scene["id"], "shots": existing}, indent=2), encoding="utf-8")

    return {
        "backend": eff_backend,
        "mode": mode,
        "scene_id": scene["id"],
        "rendered_shots": to_render,
        "skipped_shots": skipped,
        "output_dir": str(out),
        "shot_outputs": shot_outputs,
    }
