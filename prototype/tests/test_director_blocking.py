from __future__ import annotations

import pytest

from avfs.blocking import (
    ActorBlocking,
    BlockingBeat,
    CameraBlocking,
    InteractionBlocking,
    assert_valid_blocking_beat,
    validate_blocking_beat,
)


def _two_person_beat() -> BlockingBeat:
    return BlockingBeat(
        beat_id="beat_01",
        start_s=0.0,
        end_s=2.0,
        actors=[
            ActorBlocking(
                actor_id="maya",
                position=[-0.8, 0.0, 0.4],
                facing_target="liam",
                gaze_target="ring",
                action="hold_prop",
                action_target="ring",
                left_hand_intent="support ring",
                right_hand_intent="present ring toward liam",
                screen_side="left",
            ),
            ActorBlocking(
                actor_id="liam",
                position=[0.8, 0.0, 0.4],
                facing_target="maya",
                gaze_target="ring",
                action="reach",
                action_target="ring",
                right_hand_intent="reach toward ring, stop before contact",
                screen_side="right",
            ),
        ],
        interactions=[
            InteractionBlocking(
                interaction_id="maya_liam_ring",
                initiator_id="liam",
                receiver_id="maya",
                intent="tentative reach toward shared keepsake",
                response="hesitate",
                contact_point="ring",
                emotional_subtext="longing restrained by uncertainty",
            )
        ],
        camera=CameraBlocking(
            shot_type="two_shot",
            axis_id="living_room_dialogue_axis",
            axis_side="A",
            movement="slow_push_in",
        ),
    )


def test_validates_explicit_two_person_blocking_and_round_trips():
    beat = _two_person_beat()
    assert validate_blocking_beat(beat, known_targets={"ring"}) == []
    restored = BlockingBeat.from_dict(beat.to_dict())
    assert restored.actors[0].right_hand_intent == "present ring toward liam"
    assert restored.interactions[0].receiver_id == "maya"
    assert restored.camera.axis_id == "living_room_dialogue_axis"


def test_rejects_duplicate_actor_and_unknown_gaze_target():
    beat = _two_person_beat()
    beat.actors.append(ActorBlocking(actor_id="maya", position=[0, 0, 0]))
    beat.actors[0].gaze_target = "unknown_prop"
    errors = validate_blocking_beat(beat, known_targets={"ring"})
    assert "actor ids must be unique within a blocking beat" in errors
    assert any("gaze_target references unknown target" in error for error in errors)


def test_rejects_invalid_time_vector_and_screen_side():
    beat = _two_person_beat()
    beat.end_s = beat.start_s
    beat.actors[0].position = [0.0, 1.0]
    beat.actors[1].screen_side = "far-left"
    errors = validate_blocking_beat(beat, known_targets={"ring"})
    assert "beat time range must satisfy 0 <= start_s < end_s" in errors
    assert any("position must contain [x, y, z]" in error for error in errors)
    assert any("screen_side must be left, center, or right" in error for error in errors)


def test_assert_valid_raises_with_actionable_errors():
    beat = _two_person_beat()
    beat.interactions[0].receiver_id = "ghost"
    with pytest.raises(ValueError, match="unknown receiver"):
        assert_valid_blocking_beat(beat, known_targets={"ring"})


def test_shot_ir_accepts_blocking_beats_and_remains_backward_compatible():
    from avfs.shot_ir import ShotIR

    legacy = ShotIR.from_shot(
        "living_room",
        {"id": "shot_legacy", "start": 0.0, "end": 1.5, "characters": ["maya"]},
    )
    assert legacy.blocking_beats == []

    beat = _two_person_beat()
    shot = ShotIR.from_shot(
        "living_room",
        {
            "id": "shot_blocked",
            "start": 0.0,
            "end": 2.0,
            "characters": ["maya", "liam"],
            "blocking_beats": [beat.to_dict()],
        },
    )
    assert len(shot.blocking_beats) == 1
    assert shot.blocking_beats[0].actors[1].facing_target == "maya"


def test_shot_ir_rejects_non_list_blocking_payload():
    from avfs.shot_ir import ShotIR

    with pytest.raises(ValueError, match="blocking_beats must be a list"):
        ShotIR.from_shot(
            "living_room",
            {"id": "shot_bad", "start": 0.0, "end": 1.0, "blocking_beats": {}},
        )
