"""Blender 4.4 Semantic Blockout Geometry & Multi-Angle Reference Renderer (MVP-14)."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .assets import UnifiedAssetRegistry
from .render.blender import find_blender
from .semantic_scene import SemanticScene, save_semantic_scene


def _semantic_blender_script(scene: SemanticScene, out_dir: Path, width: int, height: int) -> str:
    payload = {
        "out_dir": str(out_dir.resolve()),
        "width": width,
        "height": height,
        "scene": scene.to_dict(),
    }
    return f'''"""Auto-generated Blender 4.4 Semantic Blockout & Multi-Reference Renderer."""
import json
import math
import bpy
from mathutils import Euler, Quaternion, Vector

DATA = json.loads({json.dumps(json.dumps(payload))})

def to_bpos(pos):
    return (pos[0], -pos[2], pos[1])

def to_brot(rot_deg):
    rx, ry, rz = (math.radians(a) * 0.5 for a in rot_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    w = cx * cy * cz + sx * sy * sz
    x = sx * cy * cz - cx * sy * sz
    y = cx * sy * cz + sx * cy * sz
    z = cx * cy * sz - sx * sy * cz
    return Quaternion((w, x, -z, y)).to_euler("XYZ")

def hex_rgba(hx, alpha=1.0):
    c = hx.strip().lstrip("#")
    if len(c) != 6:
        return (0.6, 0.6, 0.6, alpha)
    return (int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0, alpha)

def make_mat(name, rgba):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    return mat

def add_box(parent, name, loc, scale, mat):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(mat)
    if parent is not None:
        obj.parent = parent
    return obj

def build_semantic_object(obj_data):
    oid = obj_data["object_id"]
    stype = obj_data["semantic_type"]
    pos = obj_data["position"]
    rot = obj_data["rotation"]
    w, h, d = obj_data["dimensions"]
    mat = make_mat(f"mat_{{oid}}", hex_rgba(obj_data.get("debug_color", "#64748B")))

    root = bpy.data.objects.new(f"root_{{oid}}", None)
    bpy.context.collection.objects.link(root)
    root.location = to_bpos(pos)
    root.rotation_euler = to_brot(rot)

    if stype == "sofa":
        # Seat base, backrest, left & right armrests (recognizable sofa silhouette)
        add_box(root, f"{{oid}}_seat", (0.0, 0.0, h * 0.24), (w * 0.86, d * 0.88, h * 0.44), mat)
        add_box(root, f"{{oid}}_back", (0.0, -d * 0.36, h * 0.68), (w * 0.96, d * 0.18, h * 0.64), mat)
        add_box(root, f"{{oid}}_arm_l", (-w * 0.44, 0.0, h * 0.36), (w * 0.12, d * 0.9, h * 0.64), mat)
        add_box(root, f"{{oid}}_arm_r", (w * 0.44, 0.0, h * 0.36), (w * 0.12, d * 0.9, h * 0.64), mat)
    elif stype in ("coffee_table", "desk", "dining_table"):
        # Tabletop + 4 legs
        add_box(root, f"{{oid}}_top", (0.0, 0.0, h * 0.92), (w, d, h * 0.12), mat)
        for lx in (-w * 0.42, w * 0.42):
            for ly in (-d * 0.42, d * 0.42):
                add_box(root, f"{{oid}}_leg", (lx, ly, h * 0.43), (0.06, 0.06, h * 0.86), mat)
    elif stype == "chair":
        add_box(root, f"{{oid}}_seat", (0.0, 0.0, h * 0.48), (w, d, 0.08), mat)
        add_box(root, f"{{oid}}_back", (0.0, -d * 0.42, h * 0.74), (w, 0.08, h * 0.52), mat)
        for lx in (-w * 0.4, w * 0.4):
            for ly in (-d * 0.4, d * 0.4):
                add_box(root, f"{{oid}}_leg", (lx, ly, h * 0.22), (0.05, 0.05, h * 0.44), mat)
    elif stype == "floor_lamp":
        bpy.ops.mesh.primitive_cylinder_add(radius=w * 0.45, depth=0.04, location=(0.0, 0.0, 0.02))
        b = bpy.context.active_object; b.data.materials.append(mat); b.parent = root
        bpy.ops.mesh.primitive_cylinder_add(radius=0.025, depth=h * 0.78, location=(0.0, 0.0, h * 0.41))
        p = bpy.context.active_object; p.data.materials.append(mat); p.parent = root
        bpy.ops.mesh.primitive_cone_add(radius1=w * 0.55, radius2=w * 0.3, depth=h * 0.22, location=(0.0, 0.0, h * 0.89))
        s = bpy.context.active_object; s.data.materials.append(mat); s.parent = root
    elif stype == "character":
        # Recognizable seated/standing humanoid blockout with head, nose direction indicator, torso, arms, legs
        add_box(root, f"{{oid}}_torso", (0.0, 0.0, h * 0.62), (w * 0.72, d * 0.65, h * 0.34), mat)
        add_box(root, f"{{oid}}_legs", (0.0, 0.0, h * 0.24), (w * 0.62, d * 0.55, h * 0.44), mat)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.11, location=(0.0, 0.0, h * 0.88))
        hd = bpy.context.active_object; hd.data.materials.append(make_mat(f"skin_{{oid}}", (0.88, 0.74, 0.65, 1.0))); hd.parent = root
        # Nose/facing cone pointing along -Y (AVFS +Z)
        add_box(root, f"{{oid}}_facing", (0.0, -0.13, h * 0.88), (0.05, 0.06, 0.04), make_mat(f"face_{{oid}}", (0.95, 0.85, 0.4, 1.0)))
    elif stype == "ring":
        bpy.ops.mesh.primitive_torus_add(major_radius=0.04, minor_radius=0.012, location=(0.0, 0.0, 0.02))
        r = bpy.context.active_object; r.data.materials.append(make_mat(f"ring_{{oid}}", (0.85, 0.88, 0.92, 1.0))); r.parent = root
    elif stype == "door":
        add_box(root, f"{{oid}}_frame", (0.0, 0.0, h * 0.5), (w, d, h), mat)
        add_box(root, f"{{oid}}_panel", (0.0, -0.02, h * 0.48), (w * 0.86, d * 0.6, h * 0.92), make_mat(f"door_p_{{oid}}", (0.92, 0.92, 0.9, 1.0)))
    elif stype == "window":
        add_box(root, f"{{oid}}_frame", (0.0, 0.0, h * 0.5), (w, d, h), mat)
        add_box(root, f"{{oid}}_glass", (0.0, 0.0, h * 0.5), (w * 0.88, d * 0.3, h * 0.86), make_mat(f"win_g_{{oid}}", (0.6, 0.8, 0.95, 1.0)))
    else:
        add_box(root, f"{{oid}}_body", (0.0, 0.0, h * 0.5), (w, d, h), mat)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.light = "STUDIO"
scene.render.resolution_x = DATA["width"]
scene.render.resolution_y = DATA["height"]
scene.render.image_settings.file_format = "PNG"

for obj_data in DATA["scene"]["objects"]:
    build_semantic_object(obj_data)

# Add camera position markers (visible in top_down layout)
cam_marker_mat = make_mat("mat_cam_marker", (0.92, 0.25, 0.25, 1.0))
cam_markers = []
for cam_spec in DATA["scene"]["cameras"]:
    if not cam_spec.get("orthographic"):
        bpy.ops.mesh.primitive_cone_add(radius1=0.14, depth=0.28, location=to_bpos(cam_spec["position"]))
        m = bpy.context.active_object
        m.name = f"marker_{{cam_spec['camera_id']}}"
        m.data.materials.append(cam_marker_mat)
        cam_markers.append(m)

cam_data = bpy.data.cameras.new("RenderCam")
cam_obj = bpy.data.objects.new("RenderCam", cam_data)
bpy.context.collection.objects.link(cam_obj)
scene.camera = cam_obj

def aim_camera(pos, target, lens_mm=35.0, ortho=False):
    bpos = Vector(to_bpos(pos))
    btgt = Vector(to_bpos(target))
    cam_obj.location = bpos
    direction = btgt - bpos
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = 7.5
    else:
        cam_data.type = "PERSP"
        cam_data.lens = float(lens_mm)

out_dir = DATA["out_dir"]
for cam_spec in DATA["scene"]["cameras"]:
    is_ortho = bool(cam_spec.get("orthographic"))
    for m in cam_markers:
        m.hide_render = not is_ortho
    aim_camera(cam_spec["position"], cam_spec["target"], cam_spec.get("lens_mm", 35.0), ortho=is_ortho)
    fname = "top_down.png" if is_ortho else f"{{cam_spec['camera_id'].lower()}}.png"
    scene.render.filepath = f"{{out_dir}}/{{fname}}"
    bpy.ops.render.render(write_still=True)

# Object atlas angle (3/4 elevated view showing all furniture & characters clearly)
for m in cam_markers:
    m.hide_render = True
aim_camera([-3.2, 2.6, -3.2], [0.0, 0.5, 0.5], lens_mm=32.0, ortho=False)
scene.render.filepath = f"{{out_dir}}/object_atlas.png"
bpy.ops.render.render(write_still=True)

# Semantic / Object-ID flat pass & Depth proxy pass from primary camera
primary = next((c for c in DATA["scene"]["cameras"] if not c.get("orthographic")), DATA["scene"]["cameras"][0])
aim_camera(primary["position"], primary["target"], primary.get("lens_mm", 35.0), ortho=False)
scene.display.shading.light = "FLAT"
scene.render.filepath = f"{{out_dir}}/semantic_mask.png"
bpy.ops.render.render(write_still=True)
scene.display.shading.color_type = "OBJECT"
scene.render.filepath = f"{{out_dir}}/object_id_pass.png"
bpy.ops.render.render(write_still=True)
scene.display.shading.color_type = "SINGLE"
scene.display.shading.light = "STUDIO"
scene.render.filepath = f"{{out_dir}}/depth_map.png"
bpy.ops.render.render(write_still=True)
'''


def render_semantic_scene_references(
    projects_root: str | Path,
    project_id: str,
    scene: SemanticScene,
    *,
    width: int = 640,
    height: int = 360,
) -> dict[str, Any]:
    """Render top-down layout, multi-camera views, object atlas, and AI control passes via Blender 4.4."""
    blender = find_blender()
    if blender is None:
        raise FileNotFoundError("Blender 4.4 executable not found; cannot render real 3D semantic references.")

    root = Path(projects_root)
    proj_dir = root / project_id
    out_dir = proj_dir / "renders" / "semantic_scene" / f"v{scene.version}"
    out_dir.mkdir(parents=True, exist_ok=True)
    script_src = _semantic_blender_script(scene, out_dir, width, height)

    with tempfile.TemporaryDirectory(prefix="avfs_sem_") as tmp:
        script_path = Path(tmp) / "render_semantic.py"
        script_path.write_text(script_src, encoding="utf-8")
        proc = subprocess.run(
            [str(blender), "--background", "--factory-startup", "--python", str(script_path)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Blender semantic render failed ({proc.returncode}): {proc.stderr[-400:]}")

    reg = UnifiedAssetRegistry(root)
    registered: dict[str, str] = {}
    expected_keys = ["top_down", "object_atlas", "semantic_mask", "object_id_pass", "depth_map"]
    for cam in scene.cameras:
        if not cam.orthographic:
            expected_keys.append(cam.camera_id.lower())

    for key in expected_keys:
        fpath = out_dir / f"{key}.png"
        if fpath.is_file():
            aid = f"sem_{project_id}_v{scene.version}_{key}"
            asset, _ = reg.register_asset(
                asset_id=aid,
                name=f"{scene.scene_id}_v{scene.version}_{key}",
                asset_type="environment",
                media_type="image",
                source="blender_render",
                source_path=fpath,
                allow_new_version=True,
                metadata={
                    "project_id": project_id,
                    "scene_id": scene.scene_id,
                    "scene_version": scene.version,
                    "view_key": key,
                },
            )
            registered[key] = asset.asset_id

    scene.reference_assets = registered
    save_semantic_scene(proj_dir, scene)
    return {
        "scene_id": scene.scene_id,
        "scene_version": scene.version,
        "output_dir": str(out_dir),
        "reference_assets": registered,
        "scene": scene.to_dict(),
    }
