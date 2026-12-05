"""Deterministic two-bone analytical arm IK, body-clearance constraints, and foot locking."""
from __future__ import annotations

import math
from typing import Any


def apply_contact_clearance(
    actor_pos: list[float],
    target_center: list[float],
    *,
    min_radius: float = 0.20,
    lateral_sign: float = 0.0,
    wrap_depth: float = 0.10,
) -> list[float]:
    """Project a contact target onto the outer surface of a target body envelope.

    Prevents hands/arms from passing through a partner's torso or prop core during
    reaches and embraces by offsetting along the outward radial and lateral directions.
    """
    dx = actor_pos[0] - target_center[0]
    dz = actor_pos[2] - target_center[2]
    horiz = math.sqrt(dx * dx + dz * dz)
    if horiz < 1e-5:
        nx, nz = 0.0, -1.0
    else:
        nx, nz = dx / horiz, dz / horiz

    # Perpendicular lateral axis in XZ plane (to wrap left/right around the torso)
    tx, tz = -nz, nx

    # Place hand target on the side/back of the partner's upper torso/shoulder
    out_x = target_center[0] + nx * (min_radius - wrap_depth) + tx * (lateral_sign * min_radius * 0.95)
    out_z = target_center[2] + nz * (min_radius - wrap_depth) + tz * (lateral_sign * min_radius * 0.95)
    return [out_x, target_center[1], out_z]


def solve_two_bone_arm_ik(
    local_delta: list[float],
    *,
    upper_len: float = 0.28,
    lower_len: float = 0.26,
    side: str = "l",
) -> dict[str, list[float]]:
    """Analytic two-bone IK solver for an arm in actor-local space (+X left, +Y up, +Z forward).

    Returns bone Euler rotations (degrees) for upper_arm and forearm.
    """
    lx, ly, lz = local_delta
    raw_dist = math.sqrt(lx * lx + ly * ly + lz * lz)
    min_d = max(0.08, abs(upper_len - lower_len) + 0.02)
    max_d = upper_len + lower_len - 1e-3
    d = max(min_d, min(max_d, raw_dist))

    # Law of cosines for elbow interior angle -> flexion angle
    cos_elbow = (upper_len * upper_len + lower_len * lower_len - d * d) / (2.0 * upper_len * lower_len)
    cos_elbow = max(-1.0, min(1.0, cos_elbow))
    elbow_interior = math.acos(cos_elbow)
    elbow_flex_deg = math.degrees(math.pi - elbow_interior)

    # Shoulder elevation offset from the triangle
    cos_sh = (upper_len * upper_len + d * d - lower_len * lower_len) / (2.0 * upper_len * d)
    cos_sh = max(-1.0, min(1.0, cos_sh))
    sh_offset_deg = math.degrees(math.acos(cos_sh))

    horiz = max(1e-4, math.sqrt(lx * lx + lz * lz))
    aim_pitch_deg = 90.0 - math.degrees(math.atan2(ly, horiz))
    aim_yaw_deg = math.degrees(math.atan2(lx, lz))

    # Keep yaw within comfortable anatomical shoulder range
    aim_yaw_deg = max(-75.0, min(75.0, aim_yaw_deg))
    shoulder_pitch_deg = max(-20.0, min(135.0, aim_pitch_deg - sh_offset_deg * 0.55))

    if side == "l":
        abduct_roll = -14.0
        forearm_roll = 18.0
    else:
        abduct_roll = 14.0
        forearm_roll = -18.0

    return {
        "upper_arm": [shoulder_pitch_deg, aim_yaw_deg, abduct_roll],
        "forearm": [elbow_flex_deg, 0.0, forearm_roll],
    }


def compute_foot_locking(
    final_pose: dict[str, dict[str, list[float]]],
    active_clips: list[dict[str, Any]],
) -> dict[str, bool]:
    """Stabilize stance feet and pelvis height to reduce foot sliding and floor penetration."""
    left_locked = True
    right_locked = True

    for clip in active_clips:
        cid = clip["clip"]
        if cid == "walk" and clip["weight"] > 0.3:
            phase = clip["phase"]
            # In walk cycle, sin(2*pi*phase) > 0 => left leg forward/swing; < 0 => right leg swing
            s = math.sin(2.0 * math.pi * phase)
            left_locked = s <= 0.15
            right_locked = s >= -0.15
        elif cid == "turn" and clip["weight"] > 0.4:
            # Pivot on right foot while left foot steps
            left_locked = False
            right_locked = True

    # Ensure pelvis doesn't drop below ground clearance for standing/walking/hugging
    pelvis = final_pose.setdefault("pelvis", {"position": [0.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0]})
    p_pos = pelvis.setdefault("position", [0.0, 0.0, 0.0])

    # Estimate thigh/shin pitch drop for planted legs and keep foot level
    for side, locked, thigh_k, shin_k, foot_k in (
        ("l", left_locked, "thigh_l", "shin_l", "foot_l"),
        ("r", right_locked, "thigh_r", "shin_r", "foot_r"),
    ):
        if not locked:
            continue
        th_rx = final_pose.get(thigh_k, {}).get("rotation", [0.0, 0.0, 0.0])[0]
        sh_rx = final_pose.get(shin_k, {}).get("rotation", [0.0, 0.0, 0.0])[0]
        # Counter-rotate foot so sole stays parallel to floor
        foot = final_pose.setdefault(foot_k, {"position": [0.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0]})
        f_rot = foot.setdefault("rotation", [0.0, 0.0, 0.0])
        f_rot[0] = max(-35.0, min(35.0, -(th_rx + sh_rx) * 0.5))

    # Clamp pelvis drop if standing/walking (not sitting)
    is_sitting = any(c["clip"] == "sit" and c["weight"] > 0.3 for c in active_clips)
    if not is_sitting and p_pos[1] < -0.04:
        p_pos[1] = -0.04

    return {"left_locked": left_locked, "right_locked": right_locked}
