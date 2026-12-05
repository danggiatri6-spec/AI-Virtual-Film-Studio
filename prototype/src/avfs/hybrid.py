"""Hybrid Timeline engine combining Blender-rendered, generative AI video, still-image, and audio tracks."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

from .continuity import check_continuity
from .incremental import render_incremental_shots
from .media_registry import MediaAssetRegistry, MediaRegistryError
from .render.blender import find_blender
from .shot_ir import ShotIR


def validate_hybrid_timeline(
    film: dict[str, Any],
    *,
    registry: MediaAssetRegistry | None = None,
    scene_id: str | None = None,
) -> list[str]:
    """Validate shot contiguity (no gaps/overlaps), media assets, trimming, and audio tracks.

    Returns a list of validation error strings (empty if valid).
    """
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            return [f"Scene '{scene_id}' not found."]
    scene = scenes[0]
    duration = float(scene["duration"])
    shots = sorted(scene.get("shots", []), key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", duration))))
    errors: list[str] = []

    if shots:
        if not math.isclose(float(shots[0].get("start", 0.0)), 0.0, abs_tol=1e-6):
            errors.append(f"First shot '{shots[0]['id']}' starts at {shots[0].get('start')} instead of 0.0.")
        if not math.isclose(float(shots[-1].get("end", duration)), duration, abs_tol=1e-6):
            errors.append(f"Last shot '{shots[-1]['id']}' ends at {shots[-1].get('end')} instead of scene duration {duration}.")
        for prev_s, next_s in zip(shots, shots[1:]):
            pe = float(prev_s.get("end", duration))
            ns = float(next_s.get("start", 0.0))
            if pe > ns + 1e-6:
                errors.append(f"Shot overlap between '{prev_s['id']}' (end={pe}) and '{next_s['id']}' (start={ns}).")
            elif ns - pe > 1e-6:
                errors.append(f"Timeline gap between '{prev_s['id']}' (end={pe}) and '{next_s['id']}' (start={ns}).")

    for shot in shots:
        mode = shot.get("production_mode", "deterministic")
        aid = shot.get("media_asset")
        if mode == "generative" and not aid:
            errors.append(f"Generative shot '{shot['id']}' is missing 'media_asset'.")
        if aid and registry is not None:
            try:
                asset = registry.get_asset(aid)
                registry.resolve_asset_path(aid)
                trim = shot.get("media_trim") or {}
                trim_start = float(trim.get("start_s", 0.0))
                if trim_start < 0:
                    errors.append(f"Shot '{shot['id']}': media_trim.start_s cannot be negative.")
                if asset.duration is not None and trim_start >= asset.duration:
                    errors.append(
                        f"Shot '{shot['id']}': trim_start ({trim_start}s) exceeds media duration ({asset.duration}s)."
                    )
            except MediaRegistryError as exc:
                errors.append(f"Shot '{shot['id']}' media error: {exc}")

    for tr in scene.get("audio_tracks", []):
        aid = tr.get("media_asset")
        if aid and registry is not None:
            try:
                asset = registry.get_asset(aid)
                registry.resolve_asset_path(aid)
                if asset.media_type != "audio":
                    errors.append(f"Audio track '{tr['id']}' references non-audio asset '{aid}' ({asset.media_type}).")
            except MediaRegistryError as exc:
                errors.append(f"Audio track '{tr['id']}' media error: {exc}")

    return errors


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
                "resolution": asset.resolution,
                "frame_rate": asset.frame_rate,
                "source_type": asset.source_type,
                "checksum": asset.checksum,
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
                "media_trim": shot.get("media_trim"),
                "transition": shot.get("transition"),
                "media": media_info,
            }
        )
    return entries


def _assemble_hybrid_mp4_blender(
    timeline_clips: list[dict[str, Any]],
    audio_clips: list[dict[str, Any]],
    mp4_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
    blender_exe: str,
) -> None:
    """Assemble mixed PNG sequences, still images, heterogeneous MP4 clips, and audio tracks via Blender VSE."""
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    script_path = mp4_path.parent / "_avfs_hybrid_assemble.py"
    payload = {
        "clips": timeline_clips,
        "audio_clips": audio_clips,
        "mp4_path": str(mp4_path.resolve()),
        "width": width,
        "height": height,
        "fps": fps,
    }
    script = f'''"""Auto-generated Blender VSE hybrid timeline assembler (video + heterogeneous scale/fps + audio)."""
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
    trim = clip.get("trim") or {{}}
    trim_frames = max(0, int(round(float(trim.get("start_s", 0.0)) * DATA["fps"])))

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
        if trim_frames > 0 and trim_frames < strip.frame_duration:
            strip.frame_offset_start = trim_frames
        # Fit heterogeneous resolutions cleanly to target output dimensions
        src_res = clip.get("resolution")
        if src_res and len(src_res) == 2 and src_res[0] > 0 and src_res[1] > 0:
            sx = DATA["width"] / float(src_res[0])
            sy = DATA["height"] / float(src_res[1])
            scale_fit = min(sx, sy)
            if abs(scale_fit - 1.0) > 1e-3 and hasattr(strip, "transform"):
                strip.transform.scale_x = scale_fit
                strip.transform.scale_y = scale_fit
        strip.frame_final_duration = dur_frames
    cursor += dur_frames

for a_idx, aclip in enumerate(DATA["audio_clips"]):
    a_start = max(0, int(round(float(aclip["start"]) * DATA["fps"])))
    a_end = max(a_start + 1, int(round(float(aclip["end"]) * DATA["fps"])))
    snd = seq.sequences.new_sound(
        name=f"audio_{{a_idx}}_{{aclip['id']}}",
        filepath=aclip["file_path"],
        channel=2 + a_idx,
        frame_start=a_start,
    )
    snd.volume = float(aclip.get("volume", 1.0))
    a_trim = max(0, int(round(float(aclip.get("trim_start", 0.0)) * DATA["fps"])))
    if a_trim > 0 and a_trim < snd.frame_duration:
        snd.frame_offset_start = a_trim
    snd.frame_final_duration = min(snd.frame_duration - a_trim, a_end - a_start)

scene.frame_start = 0
scene.frame_end = max(0, cursor - 1)
scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.ffmpeg.audio_codec = "AAC"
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
    """Execute a hybrid timeline: validate, render only dirty deterministic shots, reuse media assets."""
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    validation_errors = validate_hybrid_timeline(film, registry=registry, scene_id=scene["id"])
    if validation_errors:
        raise MediaRegistryError("Hybrid timeline validation failed: " + "; ".join(validation_errors))

    timeline = build_hybrid_timeline(film, registry=registry, scene_id=scene["id"])
    warnings = check_continuity(film)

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
                    "resolution": entry["media"].get("resolution"),
                    "trim": entry.get("media_trim"),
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
                    "resolution": [eff_w, eff_h],
                    "trim": None,
                }
            )

    audio_clips: list[dict[str, Any]] = []
    if registry is not None:
        for tr in scene.get("audio_tracks", []):
            apath = registry.resolve_asset_path(tr["media_asset"])
            audio_clips.append(
                {
                    "id": tr["id"],
                    "file_path": str(apath),
                    "start": float(tr.get("start", 0.0)),
                    "end": float(tr.get("end", scene["duration"])),
                    "trim_start": float(tr.get("trim_start", 0.0)),
                    "volume": float(tr.get("volume", 1.0)),
                }
            )

    mp4_result: str | None = None
    if export_mp4 is not None:
        exe = find_blender(blender_path)
        if exe is not None:
            mp4_target = Path(export_mp4).resolve()
            _assemble_hybrid_mp4_blender(
                clips_for_assembly,
                audio_clips,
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
        "audio_tracks": audio_clips,
        "rendered_deterministic_shots": rendered_det,
        "skipped_deterministic_shots": skipped_det,
        "generative_shots": [s["id"] for s in gen_shots],
        "continuity_warnings": warnings,
        "shot_outputs": det_outputs,
        "mp4": mp4_result,
    }
