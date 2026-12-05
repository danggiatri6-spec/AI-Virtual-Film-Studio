"""High-Density Keyframe Planner & Blender Keyframe Renderer (MVP-12.4)."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .assets import UnifiedAssetRegistry
from .render.blender import find_blender, render_with_blender
from .timeline import evaluate_scene

DEFAULT_DURATION_S = 6.0
DEFAULT_FPS = 24
DEFAULT_KEYFRAME_COUNT = 9
DEFAULT_TIMESTAMPS: tuple[float, ...] = (0.0, 0.75, 1.5, 2.25, 3.0, 3.75, 4.5, 5.25, 6.0)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class KeyframeCharacterState:
    actor_id: str
    role_id: str
    world_position: list[float]
    bone_pose: dict[str, Any]
    head_orientation: dict[str, Any]
    action_stage: str
    semantic_description: str
    character_id: str | None = None
    outfit_version: str | None = None
    system_marker_color: str | None = None
    reference_asset_ids: list[str] = field(default_factory=list)


@dataclass
class KeyframeSpec:
    keyframe_id: str
    timestamp: float
    characters: list[KeyframeCharacterState]
    scene_state: dict[str, Any]
    camera: dict[str, Any]
    asset_id: str | None = None


@dataclass
class KeyframePlan:
    project_id: str
    shot_id: str
    scene_id: str
    duration: float
    fps: int
    strategy: str
    keyframes: list[KeyframeSpec] = field(default_factory=list)
    confirmed: bool = False
    preview_video_asset_id: str | None = None
    updated_at: str = ""
    environment_id: str | None = None
    environment_references: list[str] = field(default_factory=list)
    prop_ids: list[str] = field(default_factory=list)
    asset_manifest: dict[str, Any] | None = None


def plan_uniform_timestamps(start: float, end: float, count: int = DEFAULT_KEYFRAME_COUNT) -> list[float]:
    count = max(2, int(count))
    span = max(0.0, float(end) - float(start))
    if span == 0.0:
        return [round(float(start), 4)]
    step = span / (count - 1)
    return [round(float(start) + i * step, 4) for i in range(count)]


def plan_action_dense_timestamps(
    scene: dict[str, Any],
    start: float,
    end: float,
    target_count: int = DEFAULT_KEYFRAME_COUNT,
) -> list[float]:
    """Distribute timestamps with extra density around action starts, contacts, turns, standing, and embraces."""
    stamps: set[float] = {round(float(start), 4), round(float(end), 4)}
    high_priority_actions = {"sit", "stand_up", "turn", "hug", "hold_hug", "release_hug", "reach"}

    for actor in scene.get("actors", []):
        for tr in actor.get("action_tracks", []):
            ts = float(tr.get("start", 0.0))
            te = float(tr.get("end", ts))
            clip = str(tr.get("clip", ""))
            if start <= ts <= end:
                stamps.add(round(ts, 4))
                if clip in high_priority_actions and ts + 0.35 <= end:
                    stamps.add(round(ts + 0.35, 4))
            if start <= te <= end:
                stamps.add(round(te, 4))
        for kf in actor.get("keyframes", []):
            t = float(kf.get("time", 0.0))
            if start <= t <= end:
                stamps.add(round(t, 4))

    ordered = sorted(stamps)
    while len(ordered) < target_count:
        # Subdivide largest interval
        gaps = [(ordered[i + 1] - ordered[i], i) for i in range(len(ordered) - 1)]
        if not gaps:
            break
        _, idx = max(gaps, key=lambda x: x[0])
        mid = round((ordered[idx] + ordered[idx + 1]) * 0.5, 4)
        if mid in ordered:
            break
        ordered.append(mid)
        ordered.sort()

    if len(ordered) > target_count:
        # Keep endpoints and evenly sample remaining
        inner = ordered[1:-1]
        keep_inner = target_count - 2
        if keep_inner <= 0:
            return [ordered[0], ordered[-1]]
        step = len(inner) / keep_inner
        sampled = [inner[min(len(inner) - 1, int(i * step))] for i in range(keep_inner)]
        ordered = [ordered[0], *sampled, ordered[-1]]
    return ordered


def _describe_action_stage(actor_eval: dict[str, Any], scene_actor: dict[str, Any], t: float) -> tuple[str, str]:
    active_clip = "idle"
    stage = "steady"
    for tr in scene_actor.get("action_tracks", []):
        s = float(tr.get("start", 0.0))
        e = float(tr.get("end", s))
        if s <= t <= e:
            active_clip = str(tr.get("clip", "idle"))
            rel = (t - s) / max(1e-6, e - s)
            stage = "start" if rel < 0.25 else ("end" if rel > 0.75 else "mid")
            break
    pos = actor_eval.get("transform", {}).get("position", [0.0, 0.0, 0.0])
    desc = f"{actor_eval['id']} {active_clip} ({stage}) at {[round(float(x), 2) for x in pos]}"
    return f"{active_clip}:{stage}", desc


def evaluate_keyframe_at(
    scene: dict[str, Any],
    timestamp: float,
    *,
    keyframe_id: str,
    action_clips: dict[str, Any] | None = None,
    asset_id: str | None = None,
) -> KeyframeSpec:
    """Compute a complete KeyframeSpec from deterministic AVFS timeline and scene state."""
    ev = evaluate_scene(scene, float(timestamp), action_clips=action_clips)
    scene_actors = {a["id"]: a for a in scene.get("actors", [])}
    char_states: list[KeyframeCharacterState] = []

    for act in ev.get("actors", []):
        aid = act["id"]
        s_act = scene_actors.get(aid, {})
        stage, sem = _describe_action_stage(act, s_act, float(timestamp))
        head_ori = act.get("facial_orientation") or act.get("gaze") or {
            "head_yaw_deg": 0.0,
            "head_pitch_deg": 0.0,
        }
        char_states.append(
            KeyframeCharacterState(
                actor_id=aid,
                role_id=s_act.get("role_id") or aid,
                world_position=list(act.get("transform", {}).get("position", [0.0, 0.0, 0.0])),
                bone_pose=dict(act.get("final_pose", {})),
                head_orientation=dict(head_ori),
                action_stage=stage,
                semantic_description=sem,
            )
        )

    return KeyframeSpec(
        keyframe_id=keyframe_id,
        timestamp=round(float(timestamp), 4),
        characters=char_states,
        scene_state={
            "scene_id": ev.get("scene_id", scene["id"]),
            "props": list(ev.get("props", [])),
        },
        camera=dict(ev.get("camera", {})),
        asset_id=asset_id,
    )


def build_keyframe_plan(
    project_id: str,
    film: dict[str, Any],
    shot_id: str,
    *,
    strategy: str = "uniform",
    timestamps: list[float] | None = None,
    count: int | None = None,
    bible: Any = None,
) -> KeyframePlan:
    """Build a KeyframePlan for a shot using uniform, action-dense, or manual timestamps."""
    target_scene = None
    target_shot = None
    for sc in film.get("scenes", []):
        for sh in sc.get("shots", []):
            if sh["id"] == shot_id:
                target_scene = sc
                target_shot = sh
                break
    if target_scene is None or target_shot is None:
        raise ValueError(f"Shot '{shot_id}' not found in film.")

    start = float(target_shot.get("start", 0.0))
    end = float(target_shot.get("end", target_scene.get("duration", DEFAULT_DURATION_S)))
    dur = round(max(0.0, end - start), 4)
    fps = int(film.get("fps", DEFAULT_FPS))

    if timestamps is not None:
        stamps = sorted({round(max(start, min(end, float(t))), 4) for t in timestamps})
        used_strategy = "manual"
    elif strategy == "action_dense":
        stamps = plan_action_dense_timestamps(target_scene, start, end, target_count=count or DEFAULT_KEYFRAME_COUNT)
        used_strategy = "action_dense"
    else:
        stamps = plan_uniform_timestamps(start, end, count=count or DEFAULT_KEYFRAME_COUNT)
        used_strategy = "uniform"

    action_clips = film.get("action_clips")
    kfs = [
        evaluate_keyframe_at(
            target_scene,
            t,
            keyframe_id=f"kf-{idx + 1:02d}",
            action_clips=action_clips,
        )
        for idx, t in enumerate(stamps)
    ]
    env_prof = bible.get_environment_by_id(target_scene["id"]) if bible is not None else None
    env_bind = target_shot.get("environment_binding") or {}
    env_id = env_prof.environment_id if env_prof is not None else env_bind.get("environment_id")
    env_refs = env_prof.approved_reference_asset_ids() if env_prof is not None else list(env_bind.get("reference_asset_ids") or [])
    prop_ids = [pb.get("prop_id") for pb in (target_shot.get("prop_bindings") or []) if pb.get("prop_id")]
    if not prop_ids and bible is not None:
        prop_ids = [p.prop_id for p in getattr(bible, "props", []) if not env_id or p.environment_id == env_id]

    char_bind_map = {b.get("actor_id"): b for b in (target_shot.get("character_bindings") or []) if b.get("actor_id")}
    for kf in kfs:
        if env_id:
            kf.scene_state["environment_id"] = env_id
        if prop_ids:
            kf.scene_state["prop_ids"] = prop_ids
        for cs in kf.characters:
            cprof = bible.get_character_by_id(cs.actor_id) if bible is not None else None
            cb = char_bind_map.get(cs.actor_id, {})
            if cprof is not None:
                cs.character_id = cprof.character_id
                cs.outfit_version = cprof.current_outfit_state
                cs.system_marker_color = cprof.system_marker_color
                cs.reference_asset_ids = cprof.approved_reference_asset_ids()
            elif cb:
                cs.character_id = cb.get("character_id")
                cs.outfit_version = cb.get("outfit_version")
                cs.system_marker_color = cb.get("system_marker_color")
                cs.reference_asset_ids = list(cb.get("reference_asset_ids") or [])

    return KeyframePlan(
        project_id=project_id,
        shot_id=shot_id,
        scene_id=target_scene["id"],
        duration=dur,
        fps=fps,
        strategy=used_strategy,
        keyframes=kfs,
        confirmed=False,
        updated_at=_utc_now(),
        environment_id=env_id,
        environment_references=env_refs,
        prop_ids=prop_ids,
        asset_manifest=dict(target_shot["asset_manifest"]) if target_shot.get("asset_manifest") else None,
    )


def render_keyframe_plan(
    projects_root: str | Path,
    film: dict[str, Any],
    plan: KeyframePlan,
    *,
    width: int = 480,
    height: int = 270,
    only_keyframe_id: str | None = None,
) -> KeyframePlan:
    """Render keyframes using Blender 4.4.0 (not a full 24fps sequence) and register formal assets."""
    reg = UnifiedAssetRegistry(projects_root)
    kfs_to_render = (
        [kf for kf in plan.keyframes if kf.keyframe_id == only_keyframe_id]
        if only_keyframe_id
        else list(plan.keyframes)
    )
    if not kfs_to_render:
        raise ValueError(f"Keyframe '{only_keyframe_id}' not found in plan.")

    stamps = [kf.timestamp for kf in kfs_to_render]
    with tempfile.TemporaryDirectory(prefix="avfs_kf_") as tmp:
        tmp_dir = Path(tmp)
        res = render_with_blender(
            film,
            tmp_dir,
            scene_id=plan.scene_id,
            width=width,
            height=height,
            timestamps=stamps,
            keep_frames=True,
        )
        frames = [Path(p) for p in res.get("frames", [])]
        if len(frames) != len(kfs_to_render):
            raise RuntimeError(f"Expected {len(kfs_to_render)} rendered keyframes, got {len(frames)}.")

        for kf, fpath in zip(kfs_to_render, frames):
            aid = f"{plan.project_id}_{plan.shot_id}_{kf.keyframe_id}"
            asset, _ = reg.register_asset(
                asset_type="generated_output",
                name=f"{plan.shot_id} {kf.keyframe_id} @{kf.timestamp}s",
                asset_id=aid,
                description=f"Blender keyframe at {kf.timestamp}s",
                source_path=fpath,
                media_type="image",
                metadata={"shot_id": plan.shot_id, "timestamp": kf.timestamp, "scene_id": plan.scene_id},
                tags=[f"project:{plan.project_id}", f"shot:{plan.shot_id}", "keyframe"],
                source="blender_keyframe",
                allow_new_version=True,
            )
            kf.asset_id = asset.asset_id

    plan.updated_at = _utc_now()
    return plan


def build_action_preview_video(
    projects_root: str | Path,
    plan: KeyframePlan,
    *,
    width: int = 320,
    height: int = 180,
) -> dict[str, Any]:
    """Assemble rendered keyframes into a low-quality timestamp-timed action preview MP4.

    Distinguishes timestamp frame-hold display from true 3D motion interpolation.
    """
    reg = UnifiedAssetRegistry(projects_root)
    kfs = sorted(plan.keyframes, key=lambda k: k.timestamp)
    if not kfs or any(not kf.asset_id for kf in kfs):
        raise ValueError("All keyframes must be rendered and registered before building action preview video.")

    img_paths = [reg.resolve_storage_path(kf.asset_id) for kf in kfs]  # type: ignore[arg-type]
    durations: list[float] = []
    for i, kf in enumerate(kfs):
        if i + 1 < len(kfs):
            durations.append(max(0.1, round(kfs[i + 1].timestamp - kf.timestamp, 4)))
        else:
            rem = max(0.1, round(plan.duration - (kf.timestamp - kfs[0].timestamp), 4))
            durations.append(min(0.75, rem))

    ffmpeg_exe = shutil.which("ffmpeg")
    blender_exe = find_blender()

    with tempfile.TemporaryDirectory(prefix="avfs_prev_vid_") as tmp:
        tmp_dir = Path(tmp)
        out_mp4 = tmp_dir / f"{plan.shot_id}_action_preview.mp4"

        if ffmpeg_exe:
            concat_txt = tmp_dir / "concat.txt"
            lines: list[str] = []
            for p, dur in zip(img_paths, durations):
                lines.append(f"file '{p.as_posix()}'")
                lines.append(f"duration {dur}")
            lines.append(f"file '{img_paths[-1].as_posix()}'")
            concat_txt.write_text("\n".join(lines), encoding="utf-8")
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_txt),
                    "-vf",
                    f"scale={width}:{height}",
                    "-r",
                    str(plan.fps),
                    "-pix_fmt",
                    "yuv420p",
                    str(out_mp4),
                ],
                check=True,
                capture_output=True,
            )
        elif blender_exe:
            # Expand frames into Blender VSE at target fps (frame-hold preview)
            seq_dir = tmp_dir / "seq"
            seq_dir.mkdir()
            frame_idx = 0
            for p, dur in zip(img_paths, durations):
                hold_frames = max(1, int(round(dur * plan.fps)))
                for _ in range(hold_frames):
                    shutil.copy2(p, seq_dir / f"f_{frame_idx:04d}.png")
                    frame_idx += 1
            script = (
                "import bpy\n"
                "scene = bpy.context.scene\n"
                f"scene.render.fps = {plan.fps}\n"
                f"scene.render.resolution_x = {width}\n"
                f"scene.render.resolution_y = {height}\n"
                "scene.frame_start = 0\n"
                f"scene.frame_end = {max(0, frame_idx - 1)}\n"
                "scene.sequence_editor_create()\n"
                f"seq = scene.sequence_editor.sequences.new_image('Prev', r'{(seq_dir / 'f_0000.png').as_posix()}', 1, 0)\n"
                + "".join(f"seq.elements.append('f_{i:04d}.png')\n" for i in range(1, frame_idx))
                + "scene.render.image_settings.file_format = 'FFMPEG'\n"
                "scene.render.ffmpeg.format = 'MPEG4'\n"
                "scene.render.ffmpeg.codec = 'H264'\n"
                f"scene.render.filepath = r'{out_mp4.as_posix()}'\n"
                "bpy.ops.render.render(animation=True)\n"
            )
            script_path = tmp_dir / "vse_preview.py"
            script_path.write_text(script, encoding="utf-8")
            subprocess.run([blender_exe, "-b", "-P", str(script_path)], check=True, capture_output=True, timeout=120)
        else:
            raise RuntimeError("Neither ffmpeg nor Blender is available to encode action preview video.")

        asset, _ = reg.register_asset(
            asset_type="video",
            name=f"{plan.shot_id} action preview",
            asset_id=f"{plan.project_id}_{plan.shot_id}_action_preview",
            description="Timestamp frame-hold action preview video for AI reference (not final output)",
            source_path=out_mp4,
            media_type="video",
            metadata={
                "shot_id": plan.shot_id,
                "duration": plan.duration,
                "fps": plan.fps,
                "preview_mode": "timestamp_frame_hold_preview",
                "is_true_3d_interpolation": False,
                "keyframe_timestamps": [kf.timestamp for kf in kfs],
            },
            tags=[f"project:{plan.project_id}", f"shot:{plan.shot_id}", "action_preview"],
            source="action_preview",
            allow_new_version=True,
        )
        plan.preview_video_asset_id = asset.asset_id
        plan.updated_at = _utc_now()
        return {
            "asset_id": asset.asset_id,
            "duration": plan.duration,
            "fps": plan.fps,
            "frame_count": len(kfs),
            "preview_mode": "timestamp_frame_hold_preview",
            "is_true_3d_interpolation": False,
        }


def keyframe_plan_to_dict(plan: KeyframePlan) -> dict[str, Any]:
    return asdict(plan)
