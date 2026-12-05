"""Independent Performance Planning layer with causal actor-to-actor interactions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class PerformanceEvent:
    """Structured performance event linking dramatic motivation to timed actor action."""

    event_id: str
    actor_id: str
    motivation: str
    emotion: str
    target: str | None
    action: str
    start_time: float
    duration: float
    precondition: str
    expected_result: str
    interaction_target: str | None = None
    reaction_type: str = "initiate"  # "initiate" | "accept" | "reject" | "evade" | "observe"
    beat_index: int = 0
    shot_intent: str = "wide"


def plan_performance_events(beats: list[Any], actors: list[str]) -> list[PerformanceEvent]:
    """Convert StoryBeat IR into causal PerformanceEvents with preconditions and reactions."""
    events: list[PerformanceEvent] = []
    actor_posture: dict[str, str] = {aid: "standing" for aid in actors}
    t = 0.0
    ev_idx = 1

    for beat in beats:
        start_t = round(t, 3)
        dur = float(beat.duration_s)
        primary = beat.actors[0] if beat.actors else actors[0]
        other = next((a for a in actors if a != primary), None)

        # Determine causal reaction if beat has a reaction/response cue
        reaction_mode = getattr(beat, "reaction_mode", None) or "initiate"

        for idx, aid in enumerate(beat.actors):
            is_primary = idx == 0
            tgt = beat.target_id if beat.target_id != aid else other
            precond = f"posture=={actor_posture.get(aid, 'standing')}"

            action = beat.action_intent
            react_type = "initiate" if is_primary else "observe"
            motivation = f"{beat.cause} -> {beat.emotion}"

            if not is_primary and reaction_mode in ("reject", "evade"):
                action = "release_hug" if beat.action_intent in ("reach", "hug") else "turn"
                react_type = reaction_mode
                motivation = f"react_{reaction_mode}_to_{primary}"
            elif not is_primary and reaction_mode == "accept":
                action = "hug" if beat.action_intent == "reach" else beat.action_intent
                react_type = "accept"
                motivation = f"accept_{primary}_{beat.action_intent}"

            if action == "sit":
                actor_posture[aid] = "seated"
                expected = "posture==seated"
            elif action in ("stand_up", "walk", "turn", "release_hug"):
                actor_posture[aid] = "standing"
                expected = "posture==standing"
            elif action in ("hug", "hold_hug"):
                actor_posture[aid] = "embracing"
                expected = "posture==embracing"
            else:
                expected = f"completed_{action}"

            events.append(
                PerformanceEvent(
                    event_id=f"ev-{ev_idx:04d}",
                    actor_id=aid,
                    motivation=motivation,
                    emotion=beat.emotion,
                    target=tgt,
                    action=action,
                    start_time=start_t,
                    duration=dur,
                    precondition=precond,
                    expected_result=expected,
                    interaction_target=other if action in ("reach", "hug", "hold_hug", "release_hug") else tgt,
                    reaction_type=react_type,
                    beat_index=beat.beat_index,
                    shot_intent=beat.shot_intent,
                )
            )
            ev_idx += 1

        t = round(t + dur, 3)

    return events
