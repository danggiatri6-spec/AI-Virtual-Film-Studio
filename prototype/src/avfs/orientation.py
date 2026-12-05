"""Deterministic 3D body, head, face, and eye-gaze orientation metadata calculations."""
from __future__ import annotations

import math
from typing import Any


def _norm_vec3(v: list[float]) -> list[float]:
    mag = math.sqrt(sum(c * c for c in v))
    if mag < 1e-9:
        return [0.0, 0.0, 1.0]
    return [round(c / mag, 6) for c in v]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _rotate_vec3_euler_deg(vec: list[float], rot_deg: list[float]) -> list[float]:
    """Rotate a 3D vector by extrinsic XYZ Euler degrees."""
    rx, ry, rz = (math.radians(float(a)) for a in rot_deg)
    x, y, z = float(vec[0]), float(vec[1]), float(vec[2])
    # X
    cx, sx = math.cos(rx), math.sin(rx)
    y, z = y * cx - z * sx, y * sx + z * cx
    # Y
    cy, sy = math.cos(ry), math.sin(ry)
    x, z = x * cy + z * sy, -x * sy + z * cy
    # Z
    cz, sz = math.cos(rz), math.sin(rz)
    x, y = x * cz - y * sz, x * sz + y * cz
    return _norm_vec3([x, y, z])


def forward_vector_from_euler_deg(rot_deg: list[float]) -> list[float]:
    """Compute world unit forward vector (+Z local) for an XYZ Euler rotation in degrees."""
    return _rotate_vec3_euler_deg([0.0, 0.0, 1.0], rot_deg)


def _quat_mul(a: list[float], b: list[float]) -> list[float]:
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return [
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ]


def compose_euler_deg(rot_list: list[list[float]]) -> list[float]:
    """Compose a chain of XYZ Euler degree rotations using quaternions."""
    from .timeline import euler_deg_to_quat, quat_to_euler_deg

    q = [1.0, 0.0, 0.0, 0.0]
    for r in rot_list:
        q = _quat_mul(q, euler_deg_to_quat(r))
    return [round(v, 4) for v in quat_to_euler_deg(q)]


def compute_actor_orientation(
    actor_perf: dict[str, Any],
    camera_state: dict[str, Any],
    targets: dict[str, list[float]],
) -> dict[str, Any]:
    """Compute AI-readable orientation metadata for an evaluated actor.

    Note: `face_visibility` and `gaze_direction` are deterministic geometric derivations;
    they do not independently verify visual pixel recognition.
    """
    root_pos = actor_perf["transform"]["position"]
    root_rot = actor_perf["transform"]["rotation"]
    final_pose = actor_perf.get("final_pose", {})

    body_forward = forward_vector_from_euler_deg(root_rot)

    spine_rot = final_pose.get("spine", {}).get("rotation", [0.0, 0.0, 0.0])
    chest_rot = final_pose.get("chest", {}).get("rotation", [0.0, 0.0, 0.0])
    neck_rot = final_pose.get("neck", {}).get("rotation", [0.0, 0.0, 0.0])
    head_rot = final_pose.get("head", {}).get("rotation", [0.0, 0.0, 0.0])

    # Head rotation relative to body, and composed world head rotation
    head_rel_rot = compose_euler_deg([spine_rot, chest_rot, neck_rot, head_rot])
    head_world_rot = compose_euler_deg([root_rot, head_rel_rot])
    head_forward = forward_vector_from_euler_deg(head_world_rot)
    face_forward = list(head_forward)

    dot_bh = max(-1.0, min(1.0, _dot(body_forward, head_forward)))
    head_body_angle_deg = round(math.degrees(math.acos(dot_bh)), 2)

    head_pos = [root_pos[0], root_pos[1] + 1.64, root_pos[2]]
    cam_pos = camera_state.get("position", [0.0, 1.6, -4.0])
    to_cam = _norm_vec3([cam_pos[i] - head_pos[i] for i in range(3)])
    face_cam_dot = round(_dot(face_forward, to_cam), 4)
    if face_cam_dot > 0.65:
        face_visibility = "front"
    elif face_cam_dot > 0.25:
        face_visibility = "three_quarter"
    elif face_cam_dot > -0.25:
        face_visibility = "profile"
    else:
        face_visibility = "back"

    gaze = actor_perf.get("gaze")
    gaze_target_val = gaze["target"] if gaze else None
    gaze_dir = list(face_forward)
    if gaze_target_val is not None:
        if isinstance(gaze_target_val, str):
            tgt_pos = cam_pos if gaze_target_val == "camera" else targets.get(gaze_target_val)
        else:
            tgt_pos = [float(v) for v in gaze_target_val]
        if tgt_pos is not None:
            raw_dir = _norm_vec3([tgt_pos[i] - head_pos[i] for i in range(3)])
            # Clamp eye gaze within natural ~40 deg cone around face_forward
            dot_gf = max(-1.0, min(1.0, _dot(face_forward, raw_dir)))
            angle_deg = math.degrees(math.acos(dot_gf))
            if angle_deg <= 40.0 or angle_deg < 1e-4:
                gaze_dir = raw_dir
            else:
                blend = 40.0 / angle_deg
                gaze_dir = _norm_vec3([face_forward[i] * (1.0 - blend) + raw_dir[i] * blend for i in range(3)])

    return {
        "body_forward": body_forward,
        "head_forward": head_forward,
        "face_forward": face_forward,
        "head_rotation": head_rel_rot,
        "head_body_angle_deg": head_body_angle_deg,
        "face_camera_dot": face_cam_dot,
        "face_visibility": face_visibility,
        "gaze_target": gaze_target_val,
        "gaze_direction": gaze_dir,
        "check_basis": "geometric_metadata",
    }
