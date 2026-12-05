"""Pure-Python deterministic 3D greybox software renderer (zero external dependencies)."""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path
from typing import Any

from ..assets import resolve_asset
from ..timeline import evaluate_scene

Vec3 = tuple[float, float, float]

# Minimal 5x7 uppercase bitmap font for deterministic HUD overlay
_FONT_5X7: dict[str, tuple[str, ...]] = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01111", "10000", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "10010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10011", "10101", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00100", "00100"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "|": ("00100", "00100", "00100", "00100", "00100", "00100", "00100"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v: Vec3) -> Vec3:
    length = math.sqrt(_dot(v, v))
    if length < 1e-9:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def _rotate_euler_deg(v: Vec3, rot_deg: list[float]) -> Vec3:
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    x, y, z = v
    # X
    cy, sy = math.cos(rx), math.sin(rx)
    y, z = y * cy - z * sy, y * sy + z * cy
    # Y
    cy, sy = math.cos(ry), math.sin(ry)
    x, z = x * cy + z * sy, -x * sy + z * cy
    # Z
    cy, sy = math.cos(rz), math.sin(rz)
    x, y = x * cy - y * sy, x * sy + y * cy
    return (x, y, z)


def _apply_transform(v: Vec3, transform: dict[str, list[float]]) -> Vec3:
    sx, sy, sz = transform.get("scale", [1.0, 1.0, 1.0])
    scaled = (v[0] * sx, v[1] * sy, v[2] * sz)
    rotated = _rotate_euler_deg(scaled, transform.get("rotation", [0.0, 0.0, 0.0]))
    px, py, pz = transform.get("position", [0.0, 0.0, 0.0])
    return (rotated[0] + px, rotated[1] + py, rotated[2] + pz)


def _box_faces(
    center_local: Vec3,
    size: Vec3,
    color: tuple[int, int, int],
    transform: dict[str, list[float]],
) -> list[tuple[list[Vec3], tuple[int, int, int]]]:
    cx, cy, cz = center_local
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    local_verts = [
        (cx - hx, cy - hy, cz - hz),
        (cx + hx, cy - hy, cz - hz),
        (cx + hx, cy + hy, cz - hz),
        (cx - hx, cy + hy, cz - hz),
        (cx - hx, cy - hy, cz + hz),
        (cx + hx, cy - hy, cz + hz),
        (cx + hx, cy + hy, cz + hz),
        (cx - hx, cy + hy, cz + hz),
    ]
    verts = [_apply_transform(v, transform) for v in local_verts]
    indices = [
        (0, 1, 2, 3),  # -Z
        (5, 4, 7, 6),  # +Z
        (4, 0, 3, 7),  # -X
        (1, 5, 6, 2),  # +X
        (3, 2, 6, 7),  # +Y
        (4, 5, 1, 0),  # -Y
    ]
    return [([verts[i] for i in quad], color) for quad in indices]


def _build_prop_geometry(prop: dict[str, Any]) -> list[tuple[list[Vec3], tuple[int, int, int]]]:
    spec = resolve_asset(prop.get("asset"), "prop")
    t = prop["transform"]
    w, h, d = spec.dimensions
    c = spec.color
    if "sofa" in (prop.get("asset") or "") or "sofa" in prop["id"]:
        faces = []
        # Seat base
        faces.extend(_box_faces((0.0, h * 0.28, 0.0), (w, h * 0.56, d), c, t))
        # Backrest
        faces.extend(_box_faces((0.0, h * 0.65, d * 0.35), (w, h * 0.7, d * 0.25), (c[0] - 12, c[1] - 12, c[2] - 12), t))
        # Armrests
        faces.extend(_box_faces((-w * 0.45, h * 0.45, 0.0), (w * 0.1, h * 0.65, d), c, t))
        faces.extend(_box_faces((w * 0.45, h * 0.45, 0.0), (w * 0.1, h * 0.65, d), c, t))
        return faces
    if "table" in (prop.get("asset") or "") or "table" in prop["id"]:
        faces = _box_faces((0.0, h * 0.9, 0.0), (w, h * 0.15, d), c, t)
        leg_c = (max(0, c[0] - 30), max(0, c[1] - 30), max(0, c[2] - 30))
        for lx in (-w * 0.42, w * 0.42):
            for lz in (-d * 0.4, d * 0.4):
                faces.extend(_box_faces((lx, h * 0.42, lz), (0.07, h * 0.84, 0.07), leg_c, t))
        return faces
    return _box_faces((0.0, h * 0.5, 0.0), (w, h, d), c, t)


def _build_actor_geometry(actor: dict[str, Any]) -> list[tuple[list[Vec3], tuple[int, int, int]]]:
    spec = resolve_asset(actor.get("asset"), "actor")
    t = actor["transform"]
    w, h, d = spec.dimensions
    c = spec.color
    head_c = (min(255, c[0] + 35), min(255, c[1] + 35), min(255, c[2] + 35))
    visor_c = (245, 235, 140)
    limb_c = (max(0, c[0] - 25), max(0, c[1] - 25), max(0, c[2] - 25))

    faces = []
    # Legs
    faces.extend(_box_faces((-w * 0.18, h * 0.24, 0.0), (w * 0.24, h * 0.48, d * 0.55), limb_c, t))
    faces.extend(_box_faces((w * 0.18, h * 0.24, 0.0), (w * 0.24, h * 0.48, d * 0.55), limb_c, t))
    # Torso
    faces.extend(_box_faces((0.0, h * 0.64, 0.0), (w * 0.68, h * 0.36, d * 0.65), c, t))
    # Arms (raised forward slightly during embrace)
    arm_z = d * 0.45 if "embrace" in (actor.get("action") or "") else 0.0
    faces.extend(_box_faces((-w * 0.44, h * 0.64, arm_z), (w * 0.18, h * 0.32, d * 0.45), c, t))
    faces.extend(_box_faces((w * 0.44, h * 0.64, arm_z), (w * 0.18, h * 0.32, d * 0.45), c, t))
    # Head + facing visor (+Z local)
    faces.extend(_box_faces((0.0, h * 0.91, 0.0), (w * 0.42, h * 0.18, d * 0.55), head_c, t))
    faces.extend(_box_faces((0.0, h * 0.92, d * 0.30), (w * 0.26, h * 0.06, d * 0.12), visor_c, t))
    return faces


def _build_floor_grid() -> list[tuple[list[Vec3], tuple[int, int, int]]]:
    faces = []
    for gx in range(-4, 4):
        for gz in range(-4, 4):
            even = (gx + gz) % 2 == 0
            col = (205, 202, 196) if even else (192, 189, 183)
            quad = [
                (float(gx), 0.0, float(gz)),
                (float(gx + 1), 0.0, float(gz)),
                (float(gx + 1), 0.0, float(gz + 1)),
                (float(gx), 0.0, float(gz + 1)),
            ]
            faces.append((quad, col))
    return faces


def _fill_polygon(buf: bytearray, width: int, height: int, pts: list[tuple[float, float]], color: tuple[int, int, int]) -> None:
    ys = [p[1] for p in pts]
    min_y = max(0, int(math.floor(min(ys))))
    max_y = min(height - 1, int(math.ceil(max(ys))))
    if min_y > max_y:
        return
    r, g, b = color
    n = len(pts)
    for y in range(min_y, max_y + 1):
        yf = y + 0.5
        xs: list[float] = []
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if (y0 <= yf < y1) or (y1 <= yf < y0):
                xs.append(x0 + (yf - y0) * (x1 - x0) / (y1 - y0))
        if len(xs) < 2:
            continue
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            x_start = max(0, int(math.ceil(xs[i] - 0.5)))
            x_end = min(width - 1, int(math.floor(xs[i + 1] - 0.5)))
            if x_start <= x_end:
                row_offset = y * width * 3
                for x in range(x_start, x_end + 1):
                    idx = row_offset + x * 3
                    buf[idx] = r
                    buf[idx + 1] = g
                    buf[idx + 2] = b


def _draw_text(buf: bytearray, width: int, height: int, x0: int, y0: int, text: str, color: tuple[int, int, int]) -> None:
    cx = x0
    r, g, b = color
    for ch in text.upper():
        glyph = _FONT_5X7.get(ch, _FONT_5X7[" "])
        for row_i, row in enumerate(glyph):
            py = y0 + row_i * 2
            if not (0 <= py < height - 1):
                continue
            for col_i, bit in enumerate(row):
                if bit == "1":
                    px = cx + col_i * 2
                    for dy in (0, 1):
                        for dx in (0, 1):
                            if 0 <= px + dx < width and 0 <= py + dy < height:
                                idx = ((py + dy) * width + (px + dx)) * 3
                                buf[idx] = r
                                buf[idx + 1] = g
                                buf[idx + 2] = b
        cx += 12


def write_png(path: Path, width: int, height: int, rgb: bytes | bytearray) -> None:
    """Write an uncompressed RGB buffer to a deterministic PNG file."""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter type 0
        start = y * stride
        raw.extend(rgb[start : start + stride])

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    png_bytes = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png_bytes)


def render_frame_rgb(
    scene_state: dict[str, Any],
    width: int = 640,
    height: int = 360,
    *,
    frame_index: int = 0,
    hud: bool = True,
) -> bytearray:
    """Render a single evaluated scene state to an RGB24 bytearray."""
    # Sky / studio backdrop gradient
    buf = bytearray(width * height * 3)
    for y in range(height):
        t = y / max(1, height - 1)
        bg = (int(34 + 26 * t), int(38 + 28 * t), int(48 + 30 * t))
        row_start = y * width * 3
        for x in range(width):
            idx = row_start + x * 3
            buf[idx] = bg[0]
            buf[idx + 1] = bg[1]
            buf[idx + 2] = bg[2]

    cam = scene_state["camera"]
    eye: Vec3 = tuple(cam["position"])  # type: ignore[assignment]
    target: Vec3 = tuple(cam["target"])  # type: ignore[assignment]
    forward = _norm(_sub(target, eye))
    right = _norm(_cross(forward, (0.0, 1.0, 0.0)))
    up = _cross(right, forward)

    # 36mm full-frame horizontal sensor
    lens_mm = float(cam.get("lens_mm", 35.0))
    focal_px = (lens_mm / 36.0) * width
    cx_img = width * 0.5
    cy_img = height * 0.5
    light_dir = _norm((0.4, 0.85, -0.5))

    all_faces: list[tuple[list[Vec3], tuple[int, int, int]]] = []
    all_faces.extend(_build_floor_grid())
    for prop in scene_state.get("props", []):
        all_faces.extend(_build_prop_geometry(prop))
    for actor in scene_state.get("actors", []):
        all_faces.extend(_build_actor_geometry(actor))

    draw_list: list[tuple[float, list[tuple[float, float]], tuple[int, int, int]]] = []
    for quad, base_color in all_faces:
        cam_pts: list[Vec3] = []
        behind = False
        for v in quad:
            rel = _sub(v, eye)
            cz = _dot(rel, forward)
            if cz <= 0.15:
                behind = True
                break
            cx = _dot(rel, right)
            cy = _dot(rel, up)
            cam_pts.append((cx, cy, cz))
        if behind:
            continue

        # Simple directional + ambient shading
        e1 = _sub(quad[1], quad[0])
        e2 = _sub(quad[2], quad[0])
        normal = _norm(_cross(e1, e2))
        ndotl = abs(_dot(normal, light_dir))
        shade = 0.42 + 0.58 * ndotl
        shaded = (
            max(0, min(255, int(base_color[0] * shade))),
            max(0, min(255, int(base_color[1] * shade))),
            max(0, min(255, int(base_color[2] * shade))),
        )
        proj = [(cx_img + (cx / cz) * focal_px, cy_img - (cy / cz) * focal_px) for cx, cy, cz in cam_pts]
        avg_depth = sum(p[2] for p in cam_pts) / len(cam_pts)
        draw_list.append((avg_depth, proj, shaded))

    # Painter's algorithm (far to near)
    draw_list.sort(key=lambda item: item[0], reverse=True)
    for _, proj, color in draw_list:
        _fill_polygon(buf, width, height, proj, color)

    if hud:
        shot_label = scene_state.get("shot_id") or "NONE"
        hud_text = f"SHOT:{shot_label} T={scene_state['time']:.2f}S F={frame_index:04d}"
        _draw_text(buf, width, height, 10, 10, hud_text, (240, 240, 240))

    return buf


def render_with_software(
    film: dict[str, Any],
    output_dir: str | Path,
    *,
    scene_id: str | None = None,
    width: int = 480,
    height: int = 270,
    fps: float | None = None,
    timestamps: list[float] | None = None,
    hud: bool = True,
) -> dict[str, Any]:
    """Render a scene to a deterministic PNG sequence using the software 3D renderer."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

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
        sample_times = [min(float(scene["duration"]), idx / render_fps) for idx in range(total_frames)]

    frame_paths: list[str] = []
    for idx, t in enumerate(sample_times):
        state = evaluate_scene(scene, t, action_clips=action_clips)
        rgb = render_frame_rgb(state, width=width, height=height, frame_index=idx, hud=hud)
        frame_file = out / f"frame_{idx:04d}.png"
        write_png(frame_file, width, height, rgb)
        frame_paths.append(str(frame_file))

    return {
        "backend": "software",
        "scene_id": scene["id"],
        "fps": render_fps,
        "width": width,
        "height": height,
        "frame_count": len(frame_paths),
        "output_dir": str(out),
        "frames": frame_paths,
    }
