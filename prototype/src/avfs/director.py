"""Cinematic Camera Director for AVFS supporting 6 shot types and spatial continuity."""
from __future__ import annotations

import math
from typing import Any

SHOT_TYPES: tuple[str, ...] = (
    "establishing",
    "wide",
    "medium",
    "close_up",
    "over_the_shoulder",
    "two_shot",
)


def _clamp_to_bounds(pos: list[float], bounds: tuple[float, float, float]) -> list[float]:
    hw, h, hd = bounds[0] * 0.5 - 0.4, bounds[1] - 0.25, bounds[2] * 0.5 - 0.4
    return [
        round(max(-hw, min(hw, pos[0])), 3),
        round(max(0.45, min(h, pos[1])), 3),
        round(max(-hd, min(hd, pos[2])), 3),
    ]


def direct_shot(
    shot_type: str,
    primary_pos: list[float],
    secondary_pos: list[float] | None = None,
    *,
    scene_bounds: tuple[float, float, float] = (8.0, 3.0, 8.0),
) -> dict[str, Any]:
    """Compute deterministic camera placement and lens for a named cinematic shot type.

    Maintains the 180-degree line-of-action rule by keeping cameras on the -Z audience side.
    """
    if shot_type not in SHOT_TYPES:
        raise ValueError(f"Unknown shot_type '{shot_type}'. Expected one of {SHOT_TYPES}.")

    p = [float(v) for v in primary_pos]
    s = [float(v) for v in secondary_pos] if secondary_pos is not None else None

    if shot_type == "establishing":
        cam_pos = [0.0, 2.15, -3.5]
        target = [0.0, 1.0, 0.4]
        lens = 28.0
    elif shot_type == "wide":
        mid = [(p[i] + s[i]) * 0.5 for i in range(3)] if s else p
        cam_pos = [mid[0], 1.75, min(-2.8, mid[2] - 3.4)]
        target = [mid[0], 1.05, mid[2]]
        lens = 35.0
    elif shot_type == "two_shot":
        mid = [(p[i] + s[i]) * 0.5 for i in range(3)] if s else p
        cam_pos = [mid[0], 1.55, min(-2.0, mid[2] - 2.6)]
        target = [mid[0], 1.18, mid[2]]
        lens = 45.0
    elif shot_type == "medium":
        cam_pos = [p[0] + 0.15, p[1] + 1.48, p[2] - 2.1]
        target = [p[0], p[1] + 1.25, p[2]]
        lens = 50.0
    elif shot_type == "close_up":
        if s is not None:
            mid = [(p[i] + s[i]) * 0.5 for i in range(3)]
            cam_pos = [mid[0] + 0.55, mid[1] + 1.48, mid[2] - 1.75]
            target = [mid[0], mid[1] + 1.35, mid[2]]
            lens = 75.0
        else:
            cam_pos = [p[0] + 0.15, p[1] + 1.56, p[2] - 1.35]
            target = [p[0], p[1] + 1.52, p[2]]
            lens = 85.0
    else:  # over_the_shoulder
        if s is None:
            cam_pos = [p[0] - 0.45, p[1] + 1.58, p[2] - 1.75]
            target = [p[0], p[1] + 1.45, p[2]]
        else:
            # Place camera slightly behind secondary actor's outer (-Z) shoulder, looking at primary
            dx = p[0] - s[0]
            dz = p[2] - s[2]
            dist = max(0.4, math.hypot(dx, dz))
            nx, nz = dx / dist, dz / dist
            # Keep camera on -Z side of the line of action
            side_x = -0.32 if s[0] < p[0] else 0.32
            cam_pos = [s[0] - nx * 0.55 + side_x * 0.4, s[1] + 1.56, min(s[2] - 0.55, s[2] - nz * 0.55)]
            target = [p[0], p[1] + 1.42, p[2]]
        lens = 65.0

    return {
        "position": _clamp_to_bounds(cam_pos, scene_bounds),
        "target": [round(v, 3) for v in target],
        "lens_mm": lens,
    }
