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


def _normalize_blender_exe(path_str: str) -> str | None:
    p = Path(path_str)
    if p.name.lower() == "blender-launcher.exe":
        cli_exe = p.with_name("blender.exe")
        if cli_exe.exists():
            return str(cli_exe)
    if p.exists():
        return str(p)
    return None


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

    # Common Windows install drives
    for drive in ("C", "D", "E", "F"):
        bf_root = Path(f"{drive}:/Program Files/Blender Foundation")
        if bf_root.exists():
            for exe in sorted(bf_root.glob("Blender */blender.exe"), reverse=True):
                candidates.append(str(exe))

    for cand in candidates:
        if cand:
            resolved = _normalize_blender_exe(cand)
            if resolved:
                return resolved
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
from mathutils import Euler, Quaternion, Vector

DATA = json.loads({json.dumps(json.dumps(payload))})

def to_blender_pos(pos):
    # AVFS is Y-up (x, y, z) -> Blender Z-up (x, -z, y)
    return (pos[0], -pos[2], pos[1])

def to_blender_rot_euler(rot_deg):
    # Map AVFS Y-up Euler (rx, ry, rz) to Blender Z-up Euler
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    return Euler((rx, -rz, ry), "XYZ")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.color_type = "OBJECT"
scene.display.shading.light = "STUDIO"
scene.render.resolution_x = DATA["width"]
scene.render.resolution_y = DATA["height"]
scene.render.fps = DATA["fps"]
scene.render.image_settings.file_format = "PNG"
scene.frame_start = 0
scene.frame_end = len(DATA["frames"]) - 1

# Ground plane
bpy.ops.mesh.primitive_plane_add(size=10.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "set_floor"
floor.color = (0.78, 0.77, 0.74, 1.0)

# Props
for prop in DATA["frames"][0]["props"]:
    spec = DATA["prop_specs"][prop["id"]]
    w, h, d = spec["dimensions"]
    pos = prop["transform"]["position"]
    rot = prop["transform"]["rotation"]
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(pos[0], -pos[2], pos[1] + h * 0.5))
    obj = bpy.context.active_object
    obj.name = f"prop_{{prop['id']}}"
    obj.scale = (w, d, h)
    obj.rotation_euler = to_blender_rot_euler(rot)
    c = spec["color"]
    obj.color = (c[0], c[1], c[2], 1.0)

# Actors (root empty + body + head + facing visor)
actor_roots = {{}}
for actor in DATA["frames"][0]["actors"]:
    spec = DATA["actor_specs"][actor["id"]]
    w, h, d = spec["dimensions"]
    c = spec["color"]

    root = bpy.data.objects.new(f"actor_{{actor['id']}}", None)
    scene.collection.objects.link(root)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, h * 0.42))
    body = bpy.context.active_object
    body.name = f"actor_{{actor['id']}}_body"
    body.scale = (w * 0.85, d * 0.85, h * 0.78)
    body.color = (c[0], c[1], c[2], 1.0)
    body.parent = root

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, h * 0.90))
    head = bpy.context.active_object
    head.name = f"actor_{{actor['id']}}_head"
    head.scale = (w * 0.45, d * 0.55, h * 0.18)
    head.color = (min(1.0, c[0] + 0.12), min(1.0, c[1] + 0.12), min(1.0, c[2] + 0.12), 1.0)
    head.parent = root

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -d * 0.30, h * 0.91))
    visor = bpy.context.active_object
    visor.name = f"actor_{{actor['id']}}_visor"
    visor.scale = (w * 0.28, d * 0.14, h * 0.06)
    visor.color = (0.96, 0.92, 0.50, 1.0)
    visor.parent = root

    actor_roots[actor["id"]] = root

# Camera
cam_data = bpy.data.cameras.new("AVFSCamera")
cam_obj = bpy.data.objects.new("AVFSCamera", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

for idx, frame in enumerate(DATA["frames"]):
    for actor in frame["actors"]:
        root = actor_roots[actor["id"]]
        pos = actor["transform"]["position"]
        rot = actor["transform"]["rotation"]
        scl = actor["transform"]["scale"]
        root.location = to_blender_pos(pos)
        root.rotation_euler = to_blender_rot_euler(rot)
        root.scale = (scl[0], scl[2], scl[1])
        root.keyframe_insert(data_path="location", frame=idx)
        root.keyframe_insert(data_path="rotation_euler", frame=idx)
        root.keyframe_insert(data_path="scale", frame=idx)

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
