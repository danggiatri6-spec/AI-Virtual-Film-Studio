"""Semantic spatial relationship resolver for AVFS actors and scene objects."""
from __future__ import annotations

import math

from .scene_registry import get_scene_definition, resolve_interaction_point


def yaw_to_target(from_pos: list[float], to_pos: list[float]) -> float:
    """Compute Y-axis rotation in degrees so an actor at from_pos (+Z forward) faces to_pos."""
    dx = to_pos[0] - from_pos[0]
    dz = to_pos[2] - from_pos[2]
    if abs(dx) < 1e-6 and abs(dz) < 1e-6:
        return 0.0
    return round(math.degrees(math.atan2(dx, dz)), 2)


def face_target(actor_pos: list[float], target_pos: list[float]) -> list[float]:
    """Return [0, yaw, 0] rotation facing target_pos."""
    return [0.0, yaw_to_target(actor_pos, target_pos), 0.0]


def stand_beside(
    scene_id: str,
    object_id: str,
    point: str = "front",
    *,
    face_object: bool = True,
) -> tuple[list[float], list[float]]:
    """Resolve world position and rotation to stand beside a named scene object."""
    pos = resolve_interaction_point(scene_id, object_id, point)
    if face_object:
        obj = get_scene_definition(scene_id).objects[object_id]
        rot = face_target(pos, list(obj.position))
    else:
        rot = [0.0, 180.0, 0.0]
    return pos, rot


def sit_on(
    scene_id: str,
    object_id: str,
    seat: str = "left_seat",
) -> tuple[list[float], list[float]]:
    """Resolve world position and rotation to sit on a named furniture prop."""
    pos = resolve_interaction_point(scene_id, object_id, seat)
    # Face toward the room front (-Z) when seated on sofa
    rot = [0.0, 180.0, 0.0]
    return pos, rot


def move_toward(
    actor_pos: list[float],
    target_pos: list[float],
    *,
    keep_distance: float = 0.65,
) -> tuple[list[float], list[float]]:
    """Move actor toward target_pos while maintaining keep_distance (meters)."""
    dx = target_pos[0] - actor_pos[0]
    dz = target_pos[2] - actor_pos[2]
    dist = math.hypot(dx, dz)
    if dist <= max(keep_distance, 1e-4):
        return list(actor_pos), face_target(actor_pos, target_pos)
    travel = dist - keep_distance
    nx, nz = dx / dist, dz / dist
    new_pos = [
        round(actor_pos[0] + nx * travel, 3),
        round(actor_pos[1], 3),
        round(actor_pos[2] + nz * travel, 3),
    ]
    return new_pos, face_target(new_pos, target_pos)


def approach_for_contact(
    actor_pos: list[float],
    partner_pos: list[float],
    *,
    contact_distance: float = 0.38,
) -> tuple[list[float], list[float]]:
    """Move actor to close contact distance with a partner actor."""
    return move_toward(actor_pos, partner_pos, keep_distance=contact_distance)
