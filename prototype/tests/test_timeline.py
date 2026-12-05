import math
import pytest
from avfs.film import load_film
from avfs.timeline import (
    euler_deg_to_quat,
    evaluate_scene,
    quat_slerp,
    quat_to_euler_deg,
    sample_actor,
    sample_actor_performance,
    sample_camera,
)


def test_midpoint_interpolation():
    actor = {
        "keyframes": [
            {"time": 0, "transform": {"position": [0, 0, 0]}},
            {"time": 2, "transform": {"position": [2, 4, 6]}},
        ]
    }
    assert sample_actor(actor, 1)["position"] == [1.0, 2.0, 3.0]


def test_endpoint_hold():
    actor = {"keyframes": [{"time": 1, "transform": {"position": [1, 2, 3]}}]}
    assert sample_actor(actor, 0)["position"] == [1.0, 2.0, 3.0]
    assert sample_actor(actor, 4)["position"] == [1.0, 2.0, 3.0]


def test_quaternion_slerp_shortest_path_across_wrap():
    # 350 deg -> 10 deg should interpolate through 0/360 deg, not 180 deg!
    actor = {
        "keyframes": [
            {"time": 0, "transform": {"rotation": [0, 350, 0]}},
            {"time": 2, "transform": {"rotation": [0, 10, 0]}},
        ]
    }
    mid = sample_actor(actor, 1.0)["rotation"]
    # At midpoint, Y rotation should be ~0 deg (within floating point tolerance)
    assert abs(mid[1]) < 1e-6


def test_quat_roundtrip():
    q = euler_deg_to_quat([15.0, -30.0, 45.0])
    e = quat_to_euler_deg(q)
    q2 = euler_deg_to_quat(e)
    dot = abs(sum(a * b for a, b in zip(q, q2)))
    assert math.isclose(dot, 1.0, rel_tol=1e-6, abs_tol=1e-6)


def test_action_tracks_pose_gaze_and_contacts():
    clips = {"walk": {"duration": 1.0, "loop": True}}
    actor = {
        "id": "maya",
        "asset": "actors.female_base",
        "action_tracks": [
            {"clip": "walk", "start": 0.0, "end": 2.0, "blend_in": 0.5, "blend_out": 0.5, "loop": True}
        ],
        "keyframes": [
            {
                "time": 0.0,
                "action": "walk",
                "emotion": "focused",
                "emotion_intensity": 0.7,
                "pose": {"head": {"rotation": [0, 0, 0]}},
                "gaze": {"target": "liam", "weight": 1.0},
                "contacts": [{"effector": "left_foot", "target_id": "floor"}],
            },
            {
                "time": 2.0,
                "action": "stand",
                "emotion": "calm",
                "pose": {"head": {"rotation": [0, 40, 0]}},
            },
        ],
    }
    perf = sample_actor_performance(actor, 0.25, action_clips=clips)
    assert perf["action"] == "walk"
    assert perf["emotion"] == {"label": "focused", "intensity": 0.7}
    assert math.isclose(perf["pose"]["head"]["rotation"][1], 5.0, abs_tol=1e-5)
    assert perf["gaze"] == {"target": "liam", "weight": 1.0}
    assert perf["contacts"] == [{"effector": "left_foot", "target_id": "floor"}]
    assert len(perf["active_clips"]) == 1
    assert math.isclose(perf["active_clips"][0]["weight"], 0.5, abs_tol=1e-6)
    assert math.isclose(perf["active_clips"][0]["phase"], 0.25, abs_tol=1e-6)


def test_camera_cuts_and_keyframes():
    scene = {
        "id": "s1",
        "duration": 6.0,
        "shots": [
            {"id": "wide", "start": 0.0, "end": 3.0, "camera": {"position": [0, 2, -5], "target": [0, 1, 0], "lens_mm": 35}},
            {
                "id": "dolly",
                "start": 3.0,
                "end": 6.0,
                "camera": {
                    "keyframes": [
                        {"time": 3.0, "position": [0, 1.5, -4], "target": [0, 1, 0], "lens_mm": 50},
                        {"time": 6.0, "position": [0, 1.5, -2], "target": [0, 1, 0], "lens_mm": 85},
                    ]
                },
            },
        ],
    }
    c1 = sample_camera(scene, 1.0)
    assert c1["shot_id"] == "wide"
    assert c1["lens_mm"] == 35.0

    c2 = sample_camera(scene, 4.5)
    assert c2["shot_id"] == "dolly"
    assert c2["position"] == [0.0, 1.5, -3.0]
    assert math.isclose(c2["lens_mm"], 67.5)


def test_evaluate_living_room_scene():
    from pathlib import Path
    film = load_film(Path(__file__).resolve().parents[1] / "examples" / "living_room_scene.json")
    state = evaluate_scene(film["scenes"][0], 5.0, film.get("action_clips"))
    assert state["shot_id"] == "medium-embrace"
    assert len(state["props"]) == 3
    assert len(state["actors"]) == 2
