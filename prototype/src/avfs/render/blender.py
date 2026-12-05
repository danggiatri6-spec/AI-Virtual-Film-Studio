"""Optional Blender (bpy) renderer adapter for AVFS."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..assets import resolve_asset
from ..timeline import evaluate_scene


def find_blender(explicit_path: str | None = None) -> str | None:
    """Locate a Blender executable on Windows/Linux/macOS if installed."""
    candidates: list[str] = []
    if explicit_path:
        candidates.append(explicit_path)
    if os.environ.get("AVFS_BLENDER_PATH"):
        candidates.append(os.environ["AVFS_BLENDER_PATH"])
    which = shutil.which("blender")
    if which:
        candidates.append(which)

    # Common Windows install locations
    bf_root = Path("C:/Program Files/Blender Foundation")
    if bf_root.exists():
        for exe in sorted(bf_root.glob("Blender */blender.exe"), reverse=True):
            candidates.append(str(exe))

    for cand in candidates:
        if cand and Path(cand).exists():
            return str(Path(cand))
    return None


def generate_blender_script(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    width: int = 1280,
    height: int = 720,
    fps: float | None = None,
) -> str:
    """Generate a self-contained Blender Python (bpy) script for deterministic greybox rendering."""
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    render_fps = float(fps if fps is not None else film["fps"])
    total_frames = max(1, int(round(scene["duration"] * render_fps)))
    action_clips = film.get("action_clips")

    evaluated_frames = [
        evaluate_scene(scene, min(float(scene["duration"]), i / render_fps), action_clips=action_clips)
        for i in range(total_frames)
    ]
    prop_specs = {
        p["id"]: {
            "dimensions": resolve_asset(p.get("asset"), "prop").dimensions,
            "color": [c / 255.0 for c in resolve_asset(p.get("asset"), "prop").color],
        }
        for p in scene.get("props", [])
    }
    actor_specs = {
        a["id"]: {
            "dimensions": resolve_asset(a.get("asset"), "actor").dimensions,
            "color": [c / 255.0 for c in resolve_asset(a.get("asset"), "actor").color],
        }
        for a in scene.get("actors", [])
    }

    payload = {
        "output_dir": str(Path(output_dir).resolve()),
        "fps": int(round(render_fps)),
        "width": width,
        "height": height,
        "frames": evaluated_frames,
        "prop_specs": prop_specs,
        "actor_specs": actor_specs,
    }

    return f'''"""Auto-generated deterministic Blender script for AVFS."""
import json
import math
import bpy
from mathutils import Vector

DATA = json.loads({json.dumps(json.dumps(payload))})

def to_blender_pos(pos):
    # AVFS is Y-up (x, y, z) -> Blender Z-up (x, -z, y)
    return (pos[0], -pos[2], pos[1])

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.render.resolution_x = DATA["width"]
scene.render.resolution_y = DATA["height"]
scene.render.fps = DATA["fps"]
scene.render.image_settings.file_format = "PNG"
scene.frame_start = 0
scene.frame_end = len(DATA["frames"]) - 1

# Ground plane
bpy.ops.mesh.primitive_plane_add(size=10.0, location=(0.0, 0.0, 0.0))

# Props
for prop in DATA["frames"][0]["props"]:
    spec = DATA["prop_specs"][prop["id"]]
    w, h, d = spec["dimensions"]
    pos = prop["transform"]["position"]
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(pos[0], -pos[2], pos[1] + h * 0.5))
    obj = bpy.context.active_object
    obj.name = f"prop_{{prop['id']}}"
    obj.scale = (w, d, h)

# Actors
actor_objs = {{}}
for actor in DATA["frames"][0]["actors"]:
    spec = DATA["actor_specs"][actor["id"]]
    w, h, d = spec["dimensions"]
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, h * 0.5))
    obj = bpy.context.active_object
    obj.name = f"actor_{{actor['id']}}"
    obj.scale = (w, d, h)
    actor_objs[actor["id"]] = (obj, h)

# Camera
cam_data = bpy.data.cameras.new("AVFSCamera")
cam_obj = bpy.data.objects.new("AVFSCamera", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

for idx, frame in enumerate(DATA["frames"]):
    for actor in frame["actors"]:
        obj, h = actor_objs[actor["id"]]
        pos = actor["transform"]["position"]
        obj.location = (pos[0], -pos[2], pos[1] + h * 0.5)
        obj.keyframe_insert(data_path="location", frame=idx)

    cam = frame["camera"]
    eye = Vector(to_blender_pos(cam["position"]))
    tgt = Vector(to_blender_pos(cam["target"]))
    cam_obj.location = eye
    cam_obj.rotation_euler = (tgt - eye).to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = cam["lens_mm"]
    cam_obj.keyframe_insert(data_path="location", frame=idx)
    cam_obj.keyframe_insert(data_path="rotation_euler", frame=idx)
    cam_data.keyframe_insert(data_path="lens", frame=idx)

scene.render.filepath = DATA["output_dir"] + "/frame_"
bpy.ops.render.render(animation=True)
'''


def render_with_blender(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    width: int = 1280,
    height: int = 720,
    fps: float | None = None,
    blender_path: str | None = None,
) -> dict[str, Any]:
    """Render a scene using an installed Blender executable."""
    exe = find_blender(blender_path)
    if exe is None:
        raise RuntimeError(
            "Blender executable not found. Install Blender or set AVFS_BLENDER_PATH, or use --backend software."
        )
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    script_path = out / "_avfs_blender_render.py"
    script_path.write_text(
        generate_blender_script(film, out, scene_id=scene_id, width=width, height=height, fps=fps),
        encoding="utf-8",
    )
    subprocess.run([exe, "-b", "--python", str(script_path)], check=True)
    frames = sorted(str(p) for p in out.glob("frame_*.png"))
    return {
        "backend": "blender",
        "blender_executable": exe,
        "output_dir": str(out),
        "frame_count": len(frames),
        "frames": frames,
    }
