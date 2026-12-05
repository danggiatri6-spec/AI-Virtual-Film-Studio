"""Structured director blocking contract for actors, interactions, and camera intent.

This module is deliberately provider- and renderer-agnostic. It captures the
director's intent before a shot is translated into Blender actions or AI prompts.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ActorBlocking:
    """One actor's spatial and performance state at a blocking beat."""

    actor_id: str
    position: list[float]
    rotation: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    facing_target: str | None = None
    gaze_target: str | None = None
    action: str = "hold"
    action_target: str | None = None
    left_hand_intent: str | None = None
    right_hand_intent: str | None = None
    screen_side: str | None = None
    notes: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ActorBlocking":
        allowed = cls.__dataclass_fields__
        return cls(**{key: data[key] for key in allowed if key in data})


@dataclass
class InteractionBlocking:
    """A causal relationship between two actors or an actor and a prop."""

    interaction_id: str
    initiator_id: str
    receiver_id: str
    intent: str
    response: str = "pending"
    contact_point: str | None = None
    emotional_subtext: str = ""


@dataclass
class CameraBlocking:
    """Camera placement intent, including the dialogue axis constraint."""

    shot_type: str = "medium"
    camera_id: str | None = None
    position: list[float] | None = None
    target: list[float] | None = None
    lens_mm: float | None = None
    axis_id: str | None = None
    axis_side: str | None = None
    movement: str = "static"


@dataclass
class BlockingBeat:
    """A time-bounded director blocking state within a shot."""

    beat_id: str
    start_s: float
    end_s: float
    actors: list[ActorBlocking]
    interactions: list[InteractionBlocking] = field(default_factory=list)
    camera: CameraBlocking = field(default_factory=CameraBlocking)
    environment_state: dict[str, Any] = field(default_factory=dict)
    dramatic_intent: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BlockingBeat":
        return cls(
            beat_id=str(data["beat_id"]),
            start_s=float(data["start_s"]),
            end_s=float(data["end_s"]),
            actors=[ActorBlocking.from_dict(x) for x in data.get("actors", [])],
            interactions=[InteractionBlocking(**x) for x in data.get("interactions", [])],
            camera=CameraBlocking(**data.get("camera", {})),
            environment_state=dict(data.get("environment_state", {})),
            dramatic_intent=str(data.get("dramatic_intent", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_blocking_beat(beat: BlockingBeat, *, known_targets: set[str] | None = None) -> list[str]:
    """Return actionable validation errors; never silently repair director intent."""
    errors: list[str] = []
    if not beat.beat_id.strip():
        errors.append("beat_id must not be empty")
    if beat.start_s < 0 or beat.end_s <= beat.start_s:
        errors.append("beat time range must satisfy 0 <= start_s < end_s")

    actor_ids = [actor.actor_id for actor in beat.actors]
    if any(not actor_id.strip() for actor_id in actor_ids):
        errors.append("actor_id must not be empty")
    if len(actor_ids) != len(set(actor_ids)):
        errors.append("actor ids must be unique within a blocking beat")

    valid_targets = set(actor_ids) | set(known_targets or set())
    for actor in beat.actors:
        if len(actor.position) != 3:
            errors.append(f"{actor.actor_id}: position must contain [x, y, z]")
        if len(actor.rotation) != 3:
            errors.append(f"{actor.actor_id}: rotation must contain [x, y, z]")
        for field_name in ("facing_target", "gaze_target", "action_target"):
            target = getattr(actor, field_name)
            if target and target not in valid_targets:
                errors.append(f"{actor.actor_id}: {field_name} references unknown target '{target}'")
        if actor.screen_side not in (None, "left", "center", "right"):
            errors.append(f"{actor.actor_id}: screen_side must be left, center, or right")

    for interaction in beat.interactions:
        if interaction.initiator_id not in valid_targets:
            errors.append(f"{interaction.interaction_id}: unknown initiator '{interaction.initiator_id}'")
        if interaction.receiver_id not in valid_targets:
            errors.append(f"{interaction.interaction_id}: unknown receiver '{interaction.receiver_id}'")
        if interaction.initiator_id == interaction.receiver_id:
            errors.append(f"{interaction.interaction_id}: initiator and receiver must differ")

    camera = beat.camera
    if camera.position is not None and len(camera.position) != 3:
        errors.append("camera.position must contain [x, y, z]")
    if camera.target is not None and len(camera.target) != 3:
        errors.append("camera.target must contain [x, y, z]")
    if camera.axis_side not in (None, "A", "B", "neutral"):
        errors.append("camera.axis_side must be A, B, or neutral")
    return errors


def assert_valid_blocking_beat(beat: BlockingBeat, *, known_targets: set[str] | None = None) -> None:
    """Raise ValueError with all blocking validation errors."""
    errors = validate_blocking_beat(beat, known_targets=known_targets)
    if errors:
        raise ValueError("Invalid blocking beat: " + "; ".join(errors))
