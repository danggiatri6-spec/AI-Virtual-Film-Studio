"""Optional Blender (bpy) renderer adapter with procedural humanoid Armature and MP4 export."""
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
    mp4_path: str | Path | None = None,
) -> str:
    """Generate a self-contained Blender Python (bpy) script with procedural humanoid Armatures."""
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
        "mp4_path": str(Path(mp4_path).resolve()) if mp4_path else None,
        "fps": int(round(render_fps)),
        "width": width,
        "height": height,
        "frames": evaluated_frames,
        "prop_specs": prop_specs,
        "actor_specs": actor_specs,
    }

    return f'''"""Auto-generated deterministic Blender script for AVFS (procedural humanoid + Armature)."""
import json
import math
import bpy
from mathutils import Euler, Vector

DATA = json.loads({json.dumps(json.dumps(payload))})

def to_blender_pos(pos):
    # AVFS is Y-up (x, y, z) -> Blender Z-up (x, -z, y)
    return (pos[0], -pos[2], pos[1])

def to_blender_rot_euler(rot_deg):
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    return Euler((rx, -rz, ry), "XYZ")

DOWNWARD_BONES = {{
    "upper_arm_l", "forearm_l", "hand_l",
    "upper_arm_r", "forearm_r", "hand_r",
    "thigh_l", "shin_l", "foot_l",
    "thigh_r", "shin_r", "foot_r",
}}

def bone_euler(bone_name, rot_deg):
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    if bone_name in DOWNWARD_BONES:
        # Downward bones have +Y pointing -Z_world, so negate X/Y to match AVFS pitch/yaw
        return Euler((-rx, -ry, rz), "XYZ")
    return Euler((rx, ry, rz), "XYZ")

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

# Props (fixed across shots)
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

def attach_part(arm_obj, bone_name, kind, name, loc_local, scale_xyz, color_rgba):
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=10, radius=0.5, location=(0, 0, 0))
    else:
        bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.5, depth=1.0, location=(0, 0, 0))
    part = bpy.context.active_object
    part.name = name
    part.scale = scale_xyz
    part.color = color_rgba
    part.parent = arm_obj
    part.parent_type = "BONE"
    part.parent_bone = bone_name
    part.location = loc_local
    if kind == "cylinder":
        # Align cylinder Z-axis with Blender bone Y-axis
        part.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
    return part

def build_humanoid(actor_id, spec):
    _, h, _ = spec["dimensions"]
    s = h / 1.72
    c = spec["color"]
    skin = (0.88, 0.74, 0.65, 1.0)
    cloth = (c[0], c[1], c[2], 1.0)
    pants = (max(0.05, c[0] * 0.55), max(0.05, c[1] * 0.55), max(0.05, c[2] * 0.65), 1.0)
    shoe = (0.18, 0.18, 0.20, 1.0)
    hair = (0.18, 0.14, 0.12, 1.0)

    arm_data = bpy.data.armatures.new(f"rig_{{actor_id}}")
    arm_obj = bpy.data.objects.new(f"actor_{{actor_id}}", arm_data)
    scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones
    def add_bone(name, head, tail, parent=None):
        b = eb.new(name)
        b.head = Vector((head[0] * s, head[1] * s, head[2] * s))
        b.tail = Vector((tail[0] * s, tail[1] * s, tail[2] * s))
        b.roll = 0.0
        if parent is not None:
            b.parent = parent
        return b

    pelvis = add_bone("pelvis", (0, 0, 0.90), (0, 0, 1.02))
    spine = add_bone("spine", (0, 0, 1.02), (0, 0, 1.22), pelvis)
    chest = add_bone("chest", (0, 0, 1.22), (0, 0, 1.44), spine)
    neck = add_bone("neck", (0, 0, 1.44), (0, 0, 1.54), chest)
    head = add_bone("head", (0, 0, 1.54), (0, 0, 1.74), neck)

    sh_l = add_bone("shoulder_l", (0.06, 0, 1.40), (0.19, 0, 1.40), chest)
    ua_l = add_bone("upper_arm_l", (0.19, 0, 1.40), (0.19, 0, 1.12), sh_l)
    fa_l = add_bone("forearm_l", (0.19, 0, 1.12), (0.19, 0, 0.86), ua_l)
    add_bone("hand_l", (0.19, 0, 0.86), (0.19, 0, 0.74), fa_l)

    sh_r = add_bone("shoulder_r", (-0.06, 0, 1.40), (-0.19, 0, 1.40), chest)
    ua_r = add_bone("upper_arm_r", (-0.19, 0, 1.40), (-0.19, 0, 1.12), sh_r)
    fa_r = add_bone("forearm_r", (-0.19, 0, 1.12), (-0.19, 0, 0.86), ua_r)
    add_bone("hand_r", (-0.19, 0, 0.86), (-0.19, 0, 0.74), fa_r)

    th_l = add_bone("thigh_l", (0.10, 0, 0.90), (0.10, 0, 0.48), pelvis)
    sn_l = add_bone("shin_l", (0.10, 0, 0.48), (0.10, 0, 0.08), th_l)
    add_bone("foot_l", (0.10, 0, 0.08), (0.10, -0.14, 0.02), sn_l)

    th_r = add_bone("thigh_r", (-0.10, 0, 0.90), (-0.10, 0, 0.48), pelvis)
    sn_r = add_bone("shin_r", (-0.10, 0, 0.48), (-0.10, 0, 0.08), th_r)
    add_bone("foot_r", (-0.10, 0, 0.08), (-0.10, -0.14, 0.02), sn_r)

    bpy.ops.object.mode_set(mode="OBJECT")

    # Procedural humanoid body segments attached to bones
    attach_part(arm_obj, "pelvis", "cylinder", f"{{actor_id}}_pelvis", (0, -0.06 * s, 0), (0.28 * s, 0.19 * s, 0.16 * s), pants)
    attach_part(arm_obj, "spine", "cylinder", f"{{actor_id}}_spine", (0, -0.10 * s, 0), (0.26 * s, 0.18 * s, 0.22 * s), cloth)
    attach_part(arm_obj, "chest", "cylinder", f"{{actor_id}}_chest", (0, -0.11 * s, 0), (0.32 * s, 0.21 * s, 0.24 * s), cloth)
    attach_part(arm_obj, "neck", "cylinder", f"{{actor_id}}_neck", (0, -0.05 * s, 0), (0.10 * s, 0.10 * s, 0.12 * s), skin)
    attach_part(arm_obj, "head", "sphere", f"{{actor_id}}_head", (0, -0.10 * s, 0), (0.19 * s, 0.21 * s, 0.22 * s), skin)
    attach_part(arm_obj, "head", "sphere", f"{{actor_id}}_hair", (0, -0.06 * s, 0.02 * s), (0.20 * s, 0.22 * s, 0.17 * s), hair)

    for side in ("l", "r"):
        attach_part(arm_obj, f"upper_arm_{{side}}", "cylinder", f"{{actor_id}}_ua_{{side}}", (0, -0.14 * s, 0), (0.095 * s, 0.095 * s, 0.28 * s), cloth)
        attach_part(arm_obj, f"forearm_{{side}}", "cylinder", f"{{actor_id}}_fa_{{side}}", (0, -0.13 * s, 0), (0.08 * s, 0.08 * s, 0.26 * s), skin)
        attach_part(arm_obj, f"hand_{{side}}", "sphere", f"{{actor_id}}_hand_{{side}}", (0, -0.06 * s, 0), (0.075 * s, 0.055 * s, 0.12 * s), skin)
        attach_part(arm_obj, f"thigh_{{side}}", "cylinder", f"{{actor_id}}_thigh_{{side}}", (0, -0.21 * s, 0), (0.14 * s, 0.14 * s, 0.42 * s), pants)
        attach_part(arm_obj, f"shin_{{side}}", "cylinder", f"{{actor_id}}_shin_{{side}}", (0, -0.20 * s, 0), (0.11 * s, 0.11 * s, 0.40 * s), pants)
        attach_part(arm_obj, f"foot_{{side}}", "sphere", f"{{actor_id}}_foot_{{side}}", (0, -0.07 * s, 0), (0.095 * s, 0.20 * s, 0.08 * s), shoe)

    return arm_obj

actor_rigs = {{}}
for actor in DATA["frames"][0]["actors"]:
    actor_rigs[actor["id"]] = build_humanoid(actor["id"], DATA["actor_specs"][actor["id"]])

# Camera
cam_data = bpy.data.cameras.new("AVFSCamera")
cam_obj = bpy.data.objects.new("AVFSCamera", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

for idx, frame in enumerate(DATA["frames"]):
    for actor in frame["actors"]:
        rig = actor_rigs[actor["id"]]
        pos = actor["transform"]["position"]
        rot = actor["transform"]["rotation"]
        scl = actor["transform"]["scale"]
        rig.location = to_blender_pos(pos)
        rig.rotation_euler = to_blender_rot_euler(rot)
        rig.scale = (scl[0], scl[2], scl[1])
        rig.keyframe_insert(data_path="location", frame=idx)
        rig.keyframe_insert(data_path="rotation_euler", frame=idx)
        rig.keyframe_insert(data_path="scale", frame=idx)

        final_pose = actor.get("final_pose", {{}})
        for bname, pb in rig.pose.bones.items():
            pb.rotation_mode = "XYZ"
            btr = final_pose.get(bname, {{}})
            brot = btr.get("rotation", [0.0, 0.0, 0.0])
            bpos = btr.get("position", [0.0, 0.0, 0.0])
            pb.rotation_euler = bone_euler(bname, brot)
            pb.location = (bpos[0], bpos[1], -bpos[2]) if bname == "pelvis" else (0.0, 0.0, 0.0)
            pb.keyframe_insert(data_path="rotation_euler", frame=idx)
            pb.keyframe_insert(data_path="location", frame=idx)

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

if DATA["mp4_path"]:
    scene.sequence_editor_create()
    seq = scene.sequence_editor.sequences.new_image(
        name="AVFSFrames",
        filepath=DATA["output_dir"] + "/frame_0000.png",
        channel=1,
        frame_start=0,
    )
    for i in range(1, len(DATA["frames"])):
        seq.elements.append(f"frame_{{i:04d}}.png")
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
    scene.render.filepath = DATA["mp4_path"]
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
    mp4_path: str | Path | None = None,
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
        generate_blender_script(
            film,
            out,
            scene_id=scene_id,
            width=width,
            height=height,
            fps=fps,
            mp4_path=mp4_path,
        ),
        encoding="utf-8",
    )
    subprocess.run([exe, "-b", "--python", str(script_path)], check=True)
    frames = sorted(str(p) for p in out.glob("frame_*.png"))
    res: dict[str, Any] = {
        "backend": "blender",
        "blender_executable": exe,
        "output_dir": str(out),
        "frame_count": len(frames),
        "frames": frames,
    }
    if mp4_path and Path(mp4_path).exists():
        res["mp4"] = str(Path(mp4_path).resolve())
    return res
