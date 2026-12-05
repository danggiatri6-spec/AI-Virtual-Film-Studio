"""Hybrid Timeline engine combining Blender-rendered, generative AI video, and still-image shots."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .continuity import check_continuity
from .incremental import diff_shots, render_incremental_shots
from .media_registry import MediaAssetRegistry
from .render.blender import find_blender
from .shot_ir import ShotIR


def build_hybrid_timeline(
    film: dict[str, Any],
    *,
    registry: MediaAssetRegistry | None = None,
    scene_id: str | None = None,
) -> list[dict[str, Any]]:
    """Resolve ordered ShotIR timeline entries across deterministic, generative, and hybrid shots."""
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    entries: list[dict[str, Any]] = []
    for shot in scene.get("shots", []):
        ir = ShotIR.from_shot(scene["id"], shot, default_duration=float(scene["duration"]))
        media_info: dict[str, Any] | None = None
        if ir.media_asset and registry is not None:
            asset = registry.get_asset(ir.media_asset)
            media_path = registry.resolve_asset_path(ir.media_asset)
            media_info = {
                "asset_id": asset.asset_id,
                "media_type": asset.media_type,
                "file_path": str(media_path),
                "duration": asset.duration,
                "source_type": asset.source_type,
            }
        entries.append(
            {
                "shot_id": ir.shot_id,
                "start": float(shot.get("start", 0.0)),
                "end": float(shot.get("end", scene["duration"])),
                "duration": ir.duration,
                "production_mode": ir.production_mode,
                "production_status": ir.production_status,
                "characters": ir.characters,
                "story_beat": ir.story_beat,
                "media": media_info,
            }
        )
    return entries


def _assemble_hybrid_mp4_blender(
    timeline_clips: list[dict[str, Any]],
    mp4_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
    blender_exe: str,
) -> None:
    """Assemble mixed PNG sequences, still images, and MP4 clips into a single MP4 via Blender VSE."""
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    script_path = mp4_path.parent / "_avfs_hybrid_assemble.py"
    payload = {
        "clips": timeline_clips,
        "mp4_path": str(mp4_path.resolve()),
        "width": width,
        "height": height,
        "fps": fps,
    }
    script = f'''"""Auto-generated Blender VSE hybrid timeline assembler."""
import json
import bpy

DATA = json.loads({json.dumps(json.dumps(payload))})
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.resolution_x = DATA["width"]
scene.render.resolution_y = DATA["height"]
scene.render.fps = DATA["fps"]
scene.sequence_editor_create()
seq = scene.sequence_editor

cursor = 0
for idx, clip in enumerate(DATA["clips"]):
    dur_frames = max(1, int(round(clip["duration"] * DATA["fps"])))
    kind = clip["kind"]
    if kind == "images" and clip["paths"]:
        strip = seq.sequences.new_image(
            name=f"shot_{{idx}}_{{clip['shot_id']}}",
            filepath=clip["paths"][0],
            channel=1,
            frame_start=cursor,
        )
        for p in clip["paths"][1:]:
            strip.elements.append(p.replace("\\\\", "/").split("/")[-1])
        strip.frame_final_duration = dur_frames
    elif kind == "video" and clip["paths"]:
        strip = seq.sequences.new_movie(
            name=f"shot_{{idx}}_{{clip['shot_id']}}",
            filepath=clip["paths"][0],
            channel=1,
            frame_start=cursor,
        )
        strip.frame_final_duration = dur_frames
    cursor += dur_frames

scene.frame_start = 0
scene.frame_end = max(0, cursor - 1)
scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
scene.render.filepath = DATA["mp4_path"]
bpy.ops.render.render(animation=True)
'''
    script_path.write_text(script, encoding="utf-8")
    subprocess.run([blender_exe, "-b", "--python", str(script_path)], check=True)


def render_hybrid_film(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    registry: MediaAssetRegistry | None = None,
    scene_id: str | None = None,
    backend: str = "auto",
    mode: str = "preview",
    width: int | None = None,
    height: int | None = None,
    fps: float | None = None,
    keyframes_only: bool = False,
    export_mp4: str | Path | None = None,
    blender_path: str | None = None,
) -> dict[str, Any]:
    """Execute a hybrid timeline: render only dirty deterministic shots, reuse generative media assets."""
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    timeline = build_hybrid_timeline(film, registry=registry, scene_id=scene["id"])
    warnings = check_continuity(film)

    # Filter a virtual scene containing only deterministic (or unrendered hybrid) shots for incremental Blender/software rendering
    det_shots = [
        s
        for s in scene.get("shots", [])
        if s.get("production_mode", "deterministic") == "deterministic"
        or (s.get("production_mode") == "hybrid" and not s.get("media_asset"))
    ]
    gen_shots = [s for s in scene.get("shots", []) if s not in det_shots]

    rendered_det: list[str] = []
    skipped_det: list[str] = []
    det_outputs: dict[str, Any] = {}

    if det_shots:
        det_film = {**film, "scenes": [{**scene, "shots": det_shots}]}
        det_res = render_incremental_shots(
            det_film,
            out,
            scene_id=scene["id"],
            backend=backend,
            mode=mode,
            width=width,
            height=height,
            fps=fps,
            keyframes_only=keyframes_only,
            blender_path=blender_path,
        )
        rendered_det = det_res["rendered_shots"]
        skipped_det = det_res["skipped_shots"]
        det_outputs = det_res["shot_outputs"]

    # Build assembly manifest for all shots in timeline order
    eff_w = width if width is not None else (480 if mode == "preview" else 1280)
    eff_h = height if height is not None else (270 if mode == "preview" else 720)
    eff_fps = int(round(fps if fps is not None else (3.0 if mode == "preview" else float(film["fps"]))))

    clips_for_assembly: list[dict[str, Any]] = []
    for entry in timeline:
        sid = entry["shot_id"]
        if entry["media"] is not None:
            mtype = entry["media"]["media_type"]
            clips_for_assembly.append(
                {
                    "shot_id": sid,
                    "duration": entry["duration"],
                    "kind": "video" if mtype == "video" else "images",
                    "paths": [entry["media"]["file_path"]],
                }
            )
        else:
            shot_dir = out / "shots" / sid
            frames = sorted(str(p) for p in shot_dir.glob("frame_*.png"))
            clips_for_assembly.append(
                {
                    "shot_id": sid,
                    "duration": entry["duration"],
                    "kind": "images",
                    "paths": frames,
                }
            )

    mp4_result: str | None = None
    if export_mp4 is not None:
        exe = find_blender(blender_path)
        if exe is not None:
            mp4_target = Path(export_mp4).resolve()
            _assemble_hybrid_mp4_blender(
                clips_for_assembly,
                mp4_target,
                width=eff_w,
                height=eff_h,
                fps=eff_fps,
                blender_exe=exe,
            )
            if mp4_target.exists():
                mp4_result = str(mp4_target)

    return {
        "scene_id": scene["id"],
        "mode": mode,
        "timeline": timeline,
        "rendered_deterministic_shots": rendered_det,
        "skipped_deterministic_shots": skipped_det,
        "generative_shots": [s["id"] for s in gen_shots],
        "continuity_warnings": warnings,
        "shot_outputs": det_outputs,
        "mp4": mp4_result,
    }
