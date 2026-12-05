"""Optional Blender (bpy) renderer adapter with smooth-skinned humanoid Armature and preview/final modes."""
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


def compute_representative_timestamps(scene: dict[str, Any]) -> list[float]:
    """Select representative timestamps per shot without mutating film timing."""
    duration = float(scene["duration"])
    stamps: set[float] = set()
    for shot in scene.get("shots", []):
        s = float(shot.get("start", 0.0))
        e = float(shot.get("end", duration))
        stamps.add(round(s + (e - s) * 0.5, 4))
    if not stamps:
        stamps.add(round(duration * 0.5, 4))
    return sorted(t for t in stamps if 0.0 <= t <= duration)


_DISTINCT_ACTOR_PALETTE: tuple[tuple[float, float, float], ...] = (
    (0.90, 0.30, 0.32),  # Coral red
    (0.22, 0.52, 0.90),  # Royal blue
    (0.20, 0.72, 0.45),  # Emerald green
    (0.92, 0.68, 0.18),  # Amber gold
    (0.65, 0.35, 0.85),  # Violet
    (0.16, 0.72, 0.78),  # Teal
)


def build_actor_render_specs(scene: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build per-actor Blender render specs, guaranteeing distinct colors for different characters."""
    used_colors: list[tuple[int, int, int]] = []
    actor_specs: dict[str, dict[str, Any]] = {}
    for idx, actor in enumerate(scene.get("actors", [])):
        spec = resolve_asset(actor.get("asset"), "actor")
        raw_color = actor.get("color")
        marker_hex = actor.get("system_marker_color")
        if isinstance(raw_color, (list, tuple)) and len(raw_color) >= 3:
            color = [float(c) / 255.0 if float(c) > 1.0 else float(c) for c in raw_color[:3]]
        elif isinstance(marker_hex, str) and marker_hex.strip().startswith("#") and len(marker_hex.strip()) == 7:
            hx = marker_hex.strip().lstrip("#")
            color = [int(hx[0:2], 16) / 255.0, int(hx[2:4], 16) / 255.0, int(hx[4:6], 16) / 255.0]
        else:
            color = [c / 255.0 for c in spec.color]
        color_key = (round(color[0] * 255), round(color[1] * 255), round(color[2] * 255))
        if color_key in used_colors:
            rotated = _DISTINCT_ACTOR_PALETTE[idx % len(_DISTINCT_ACTOR_PALETTE) :] + _DISTINCT_ACTOR_PALETTE[: idx % len(_DISTINCT_ACTOR_PALETTE)]
            for candidate in rotated:
                cand_key = (round(candidate[0] * 255), round(candidate[1] * 255), round(candidate[2] * 255))
                if cand_key not in used_colors:
                    color = list(candidate)
                    color_key = cand_key
                    break
        used_colors.append(color_key)
        actor_specs[actor["id"]] = {
            "dimensions": spec.dimensions,
            "color": color,
        }
    return actor_specs


def generate_blender_script(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    width: int = 480,
    height: int = 270,
    fps: float | None = None,
    timestamps: list[float] | None = None,
    mp4_path: str | Path | None = None,
) -> str:
    """Generate a self-contained Blender Python (bpy) script with smooth-skinned humanoid Armatures."""
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    render_fps = float(fps if fps is not None else film["fps"])
    action_clips = film.get("action_clips")

    if timestamps is not None:
        sample_times = [max(0.0, min(float(scene["duration"]), float(t))) for t in timestamps]
    else:
        total_frames = max(1, int(round(scene["duration"] * render_fps)))
        sample_times = [min(float(scene["duration"]), i / render_fps) for i in range(total_frames)]

    evaluated_frames = [
        evaluate_scene(scene, t, action_clips=action_clips)
        for t in sample_times
    ]
    prop_specs = {
        p["id"]: {
            "dimensions": resolve_asset(p.get("asset"), "prop").dimensions,
            "color": [c / 255.0 for c in resolve_asset(p.get("asset"), "prop").color],
        }
        for p in scene.get("props", [])
    }
    actor_specs = build_actor_render_specs(scene)

    payload = {
        "output_dir": str(Path(output_dir).resolve()),
        "mp4_path": str(Path(mp4_path).resolve()) if mp4_path else None,
        "fps": max(1, int(round(render_fps))),
        "width": width,
        "height": height,
        "frames": evaluated_frames,
        "prop_specs": prop_specs,
        "actor_specs": actor_specs,
    }

    return f'''"""Auto-generated deterministic Blender script for AVFS (smooth-skinned humanoid + Armature)."""
import json
import math
import bpy
import bmesh
from mathutils import Euler, Quaternion, Vector

DATA = json.loads({json.dumps(json.dumps(payload))})

def to_blender_pos(pos):
    return (pos[0], -pos[2], pos[1])

def to_blender_rot_euler(rot_deg):
    rx, ry, rz = (math.radians(a) * 0.5 for a in rot_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    w = cx * cy * cz + sx * sy * sz
    x = sx * cy * cz - cx * sy * sz
    y = cx * sy * cz + sx * cy * sz
    z = cx * cy * sz - sx * sy * cz
    return Quaternion((w, x, -z, y)).to_euler("XYZ")

DOWNWARD_BONES = {{
    "upper_arm_l", "forearm_l", "hand_l",
    "upper_arm_r", "forearm_r", "hand_r",
    "thigh_l", "shin_l", "foot_l",
    "thigh_r", "shin_r", "foot_r",
}}

def bone_euler(bone_name, rot_deg):
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    if bone_name in DOWNWARD_BONES:
        return Euler((rx, -ry, rz), "XYZ")
    return Euler((rx, ry, rz), "XYZ")

def make_mat(name, rgba):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    return mat

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.color_type = "MATERIAL"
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
floor.data.materials.append(make_mat("mat_floor", (0.76, 0.75, 0.72, 1.0)))

# Props (fixed across shots, semantic blockout geometry)
for prop in DATA["frames"][0]["props"]:
    spec = DATA["prop_specs"][prop["id"]]
    w, h, d = spec["dimensions"]
    pos = prop["transform"]["position"]
    rot = prop["transform"]["rotation"]
    c = spec["color"]
    pmat = make_mat(f"mat_prop_{{prop['id']}}", (c[0], c[1], c[2], 1.0))
    proot = bpy.data.objects.new(f"prop_{{prop['id']}}", None)
    bpy.context.collection.objects.link(proot)
    proot.location = to_blender_pos(pos)
    proot.rotation_euler = to_blender_rot_euler(rot)

    def _pbox(sub_name, loc, scale):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        o = bpy.context.active_object
        o.name = f"prop_{{prop['id']}}_{{sub_name}}"
        o.scale = scale
        o.data.materials.append(pmat)
        o.parent = proot

    pid_low = prop["id"].lower()
    if "sofa" in pid_low:
        _pbox("seat", (0.0, 0.0, h * 0.24), (w * 0.86, d * 0.88, h * 0.44))
        _pbox("back", (0.0, -d * 0.36, h * 0.68), (w * 0.96, d * 0.18, h * 0.64))
        _pbox("arm_l", (-w * 0.44, 0.0, h * 0.36), (w * 0.12, d * 0.9, h * 0.64))
        _pbox("arm_r", (w * 0.44, 0.0, h * 0.36), (w * 0.12, d * 0.9, h * 0.64))
    elif "table" in pid_low or "desk" in pid_low:
        _pbox("top", (0.0, 0.0, h * 0.92), (w, d, h * 0.12))
        for lx in (-w * 0.42, w * 0.42):
            for ly in (-d * 0.42, d * 0.42):
                _pbox("leg", (lx, ly, h * 0.43), (0.06, 0.06, h * 0.86))
    elif "lamp" in pid_low:
        bpy.ops.mesh.primitive_cylinder_add(radius=w * 0.45, depth=0.04, location=(0.0, 0.0, 0.02))
        o = bpy.context.active_object; o.data.materials.append(pmat); o.parent = proot
        bpy.ops.mesh.primitive_cylinder_add(radius=0.025, depth=h * 0.78, location=(0.0, 0.0, h * 0.41))
        o = bpy.context.active_object; o.data.materials.append(pmat); o.parent = proot
        bpy.ops.mesh.primitive_cone_add(radius1=w * 0.55, radius2=w * 0.3, depth=h * 0.22, location=(0.0, 0.0, h * 0.89))
        o = bpy.context.active_object; o.data.materials.append(pmat); o.parent = proot
    else:
        _pbox("body", (0.0, 0.0, h * 0.5), (w, d, h))

def add_lofted_tube(bm, rings, mat_idx, segs=12, cap_ends=True):
    """Build a smooth lofted tube from [(center_vec, rx, ry, weights_dict), ...]."""
    ring_verts = []
    vert_weights = []
    for center, rx, ry, wdict in rings:
        ring = []
        for k in range(segs):
            ang = 2.0 * math.pi * k / segs
            v = bm.verts.new((center[0] + rx * math.cos(ang), center[1] + ry * math.sin(ang), center[2]))
            ring.append(v)
            vert_weights.append((v, wdict))
        ring_verts.append(ring)

    for r0, r1 in zip(ring_verts, ring_verts[1:]):
        for k in range(segs):
            kn = (k + 1) % segs
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.material_index = mat_idx

    if cap_ends and len(ring_verts) >= 2:
        f0 = bm.faces.new(list(reversed(ring_verts[0])))
        f0.material_index = mat_idx
        f1 = bm.faces.new(ring_verts[-1])
        f1.material_index = mat_idx
    return vert_weights

def add_uv_sphere(bm, center, rx, ry, rz, wdict, mat_idx, segs=14, rings=8):
    verts_grid = []
    vert_weights = []
    top = bm.verts.new((center[0], center[1], center[2] + rz))
    bot = bm.verts.new((center[0], center[1], center[2] - rz))
    vert_weights.append((top, wdict))
    vert_weights.append((bot, wdict))
    for i in range(1, rings):
        phi = math.pi * i / rings
        z = center[2] + rz * math.cos(phi)
        r_scale = math.sin(phi)
        row = []
        for j in range(segs):
            th = 2.0 * math.pi * j / segs
            v = bm.verts.new((center[0] + rx * r_scale * math.cos(th), center[1] + ry * r_scale * math.sin(th), z))
            row.append(v)
            vert_weights.append((v, wdict))
        verts_grid.append(row)
    for j in range(segs):
        jn = (j + 1) % segs
        f = bm.faces.new((top, verts_grid[0][j], verts_grid[0][jn]))
        f.material_index = mat_idx
        f2 = bm.faces.new((bot, verts_grid[-1][jn], verts_grid[-1][j]))
        f2.material_index = mat_idx
    for r0, r1 in zip(verts_grid, verts_grid[1:]):
        for j in range(segs):
            jn = (j + 1) % segs
            f = bm.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
            f.material_index = mat_idx
    return vert_weights

def build_smooth_humanoid(actor_id, spec):
    _, h, _ = spec["dimensions"]
    s = h / 1.72
    c = spec["color"]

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
    add_bone("head", (0, 0, 1.54), (0, 0, 1.74), neck)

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

    # Build unified smooth-skinned mesh
    bm = bmesh.new()
    all_weights = []

    # Material indices: 0=cloth, 1=pants, 2=skin, 3=hair, 4=shoe
    # Torso loft (pelvis -> spine -> chest -> neck)
    all_weights.extend(add_lofted_tube(bm, [
        ((0, 0, 0.88 * s), 0.145 * s, 0.105 * s, {{"pelvis": 1.0}}),
        ((0, 0, 1.00 * s), 0.140 * s, 0.100 * s, {{"pelvis": 0.65, "spine": 0.35}}),
        ((0, 0, 1.14 * s), 0.130 * s, 0.095 * s, {{"spine": 0.75, "chest": 0.25}}),
        ((0, 0, 1.28 * s), 0.160 * s, 0.110 * s, {{"chest": 0.85, "spine": 0.15}}),
        ((0, 0, 1.43 * s), 0.155 * s, 0.105 * s, {{"chest": 0.85, "neck": 0.15}}),
    ], mat_idx=0))

    # Neck
    all_weights.extend(add_lofted_tube(bm, [
        ((0, 0, 1.42 * s), 0.055 * s, 0.055 * s, {{"chest": 0.4, "neck": 0.6}}),
        ((0, 0, 1.54 * s), 0.050 * s, 0.050 * s, {{"neck": 0.7, "head": 0.3}}),
    ], mat_idx=2))

    # Head + jawline/chin + hair (back/top only, leaving -Y face clear)
    all_weights.extend(add_uv_sphere(bm, (0, 0, 1.64 * s), 0.095 * s, 0.105 * s, 0.115 * s, {{"head": 1.0}}, mat_idx=2))
    all_weights.extend(add_uv_sphere(bm, (0, -0.025 * s, 1.565 * s), 0.068 * s, 0.078 * s, 0.055 * s, {{"head": 1.0}}, mat_idx=2))
    all_weights.extend(add_uv_sphere(bm, (0, 0.018 * s, 1.675 * s), 0.100 * s, 0.108 * s, 0.092 * s, {{"head": 1.0}}, mat_idx=3))

    # Stylized facial features on -Y face side (bound 100% to head bone)
    for sx in (1.0, -1.0):
        # Ears (+X left, -X right)
        all_weights.extend(add_uv_sphere(bm, (0.096 * sx * s, 0.008 * s, 1.635 * s), 0.018 * s, 0.028 * s, 0.036 * s, {{"head": 1.0}}, mat_idx=2))
        # Eyes (sclera + dark iris/pupil)
        all_weights.extend(add_uv_sphere(bm, (0.036 * sx * s, -0.094 * s, 1.652 * s), 0.018 * s, 0.012 * s, 0.014 * s, {{"head": 1.0}}, mat_idx=5))
        all_weights.extend(add_uv_sphere(bm, (0.036 * sx * s, -0.104 * s, 1.652 * s), 0.010 * s, 0.008 * s, 0.010 * s, {{"head": 1.0}}, mat_idx=6))
        # Eyebrows
        all_weights.extend(add_uv_sphere(bm, (0.036 * sx * s, -0.098 * s, 1.678 * s), 0.024 * s, 0.010 * s, 0.006 * s, {{"head": 1.0}}, mat_idx=3))
    # Nose bridge + protruding nose tip + mouth
    all_weights.extend(add_uv_sphere(bm, (0.0, -0.106 * s, 1.636 * s), 0.012 * s, 0.018 * s, 0.022 * s, {{"head": 1.0}}, mat_idx=2))
    all_weights.extend(add_uv_sphere(bm, (0.0, -0.124 * s, 1.622 * s), 0.014 * s, 0.016 * s, 0.013 * s, {{"head": 1.0}}, mat_idx=2))
    all_weights.extend(add_uv_sphere(bm, (0.0, -0.098 * s, 1.588 * s), 0.028 * s, 0.010 * s, 0.007 * s, {{"head": 1.0}}, mat_idx=7))

    # Arms (left & right)
    for side, sx in (("l", 1.0), ("r", -1.0)):
        all_weights.extend(add_lofted_tube(bm, [
            ((0.15 * sx * s, 0, 1.40 * s), 0.052 * s, 0.052 * s, {{f"shoulder_{{side}}": 0.7, f"upper_arm_{{side}}": 0.3}}),
            ((0.19 * sx * s, 0, 1.32 * s), 0.048 * s, 0.048 * s, {{f"upper_arm_{{side}}": 1.0}}),
            ((0.19 * sx * s, 0, 1.14 * s), 0.042 * s, 0.042 * s, {{f"upper_arm_{{side}}": 0.55, f"forearm_{{side}}": 0.45}}),
        ], mat_idx=0))
        all_weights.extend(add_lofted_tube(bm, [
            ((0.19 * sx * s, 0, 1.12 * s), 0.040 * s, 0.040 * s, {{f"forearm_{{side}}": 0.85, f"upper_arm_{{side}}": 0.15}}),
            ((0.19 * sx * s, 0, 0.90 * s), 0.033 * s, 0.033 * s, {{f"forearm_{{side}}": 0.85, f"hand_{{side}}": 0.15}}),
            ((0.19 * sx * s, 0, 0.86 * s), 0.030 * s, 0.025 * s, {{f"hand_{{side}}": 0.8, f"forearm_{{side}}": 0.2}}),
        ], mat_idx=2))
        all_weights.extend(add_uv_sphere(bm, (0.19 * sx * s, 0, 0.80 * s), 0.038 * s, 0.028 * s, 0.062 * s, {{f"hand_{{side}}": 1.0}}, mat_idx=2))

    # Legs (left & right)
    for side, sx in (("l", 1.0), ("r", -1.0)):
        all_weights.extend(add_lofted_tube(bm, [
            ((0.10 * sx * s, 0, 0.90 * s), 0.075 * s, 0.075 * s, {{"pelvis": 0.35, f"thigh_{{side}}": 0.65}}),
            ((0.10 * sx * s, 0, 0.68 * s), 0.068 * s, 0.068 * s, {{f"thigh_{{side}}": 1.0}}),
            ((0.10 * sx * s, 0, 0.48 * s), 0.056 * s, 0.056 * s, {{f"thigh_{{side}}": 0.5, f"shin_{{side}}": 0.5}}),
            ((0.10 * sx * s, 0, 0.28 * s), 0.050 * s, 0.050 * s, {{f"shin_{{side}}": 1.0}}),
            ((0.10 * sx * s, 0, 0.08 * s), 0.040 * s, 0.040 * s, {{f"shin_{{side}}": 0.6, f"foot_{{side}}": 0.4}}),
        ], mat_idx=1))
        all_weights.extend(add_uv_sphere(bm, (0.10 * sx * s, -0.05 * s, 0.04 * s), 0.048 * s, 0.105 * s, 0.040 * s, {{f"foot_{{side}}": 1.0}}, mat_idx=4))

    mesh_data = bpy.data.meshes.new(f"mesh_{{actor_id}}")
    bm.to_mesh(mesh_data)
    # Assign vertex indices before freeing bm
    bm.verts.ensure_lookup_table()
    indexed_weights = [(v.index, wdict) for v, wdict in all_weights]
    bm.free()

    for p in mesh_data.polygons:
        p.use_smooth = True

    mesh_obj = bpy.data.objects.new(f"mesh_{{actor_id}}", mesh_data)
    scene.collection.objects.link(mesh_obj)

    mesh_data.materials.append(make_mat(f"{{actor_id}}_cloth", (c[0], c[1], c[2], 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_pants", (max(0.05, c[0] * 0.55), max(0.05, c[1] * 0.55), max(0.05, c[2] * 0.65), 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_skin", (0.88, 0.74, 0.65, 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_hair", (0.18, 0.14, 0.12, 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_shoe", (0.18, 0.18, 0.20, 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_eye_white", (0.96, 0.96, 0.96, 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_eye_dark", (0.08, 0.09, 0.12, 1.0)))
    mesh_data.materials.append(make_mat(f"{{actor_id}}_mouth", (0.62, 0.28, 0.30, 1.0)))

    for b in arm_data.bones:
        mesh_obj.vertex_groups.new(name=b.name)
    for v_idx, wdict in indexed_weights:
        for bname, weight in wdict.items():
            if bname in mesh_obj.vertex_groups:
                mesh_obj.vertex_groups[bname].add([v_idx], weight, "REPLACE")

    mod = mesh_obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj
    mesh_obj.parent = arm_obj
    return arm_obj

actor_rigs = {{}}
for actor in DATA["frames"][0]["actors"]:
    actor_rigs[actor["id"]] = build_smooth_humanoid(actor["id"], DATA["actor_specs"][actor["id"]])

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
    width: int = 480,
    height: int = 270,
    fps: float | None = None,
    timestamps: list[float] | None = None,
    blender_path: str | None = None,
    mp4_path: str | Path | None = None,
    keep_frames: bool = True,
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
            timestamps=timestamps,
            mp4_path=mp4_path,
        ),
        encoding="utf-8",
    )
    subprocess.run([exe, "-b", "--python", str(script_path)], check=True)
    if mp4_path and not keep_frames:
        for p in out.glob("frame_*.png"):
            p.unlink(missing_ok=True)
        script_path.unlink(missing_ok=True)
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
