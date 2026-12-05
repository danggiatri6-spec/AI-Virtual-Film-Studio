from pathlib import Path

from avfs.actions import ACTION_LIBRARY, HUMANOID_BONES, evaluate_action_clip
from avfs.film import load_film
from avfs.render.blender import generate_blender_script
from avfs.timeline import evaluate_scene, sample_actor_performance

EMBRACE_SCENE = Path(__file__).resolve().parents[1] / "examples" / "living_room_embrace.json"


def test_all_ten_action_clips_registered_and_distinct():
    expected = {"idle", "walk", "turn", "look_at", "sit", "stand_up", "reach", "hug", "hold_hug", "release_hug"}
    assert expected.issubset(set(ACTION_LIBRARY.keys()))
    walk_0 = evaluate_action_clip("walk", 0.25)
    sit_1 = evaluate_action_clip("sit", 1.0)
    hug_1 = evaluate_action_clip("hug", 1.0)
    assert walk_0["thigh_l"]["rotation"][0] > 15.0
    assert sit_1["thigh_l"]["rotation"][0] > 70.0
    assert hug_1["upper_arm_l"]["rotation"][0] > 60.0


def test_bone_pose_keyframes_drive_final_pose():
    actor = {
        "id": "a1",
        "keyframes": [
            {"time": 0.0, "pose": {"head": {"rotation": [0.0, 0.0, 0.0]}}},
            {"time": 2.0, "pose": {"head": {"rotation": [0.0, 40.0, 0.0]}}},
        ],
    }
    perf = sample_actor_performance(actor, 1.0)
    assert abs(perf["final_pose"]["head"]["rotation"][1] - 20.0) < 1e-4


def test_action_blending_between_two_clips():
    actor = {
        "id": "a1",
        "action_tracks": [
            {"clip": "idle", "start": 0.0, "end": 1.0, "blend_out": 0.5, "loop": True},
            {"clip": "hug", "start": 0.5, "end": 1.5, "blend_in": 0.5},
        ],
        "keyframes": [{"time": 0.0, "transform": {"position": [0, 0, 0]}}],
    }
    early = sample_actor_performance(actor, 0.2)
    mid = sample_actor_performance(actor, 0.75)
    late = sample_actor_performance(actor, 1.4)
    assert early["final_pose"]["upper_arm_l"]["rotation"][0] < mid["final_pose"]["upper_arm_l"]["rotation"][0]
    assert mid["final_pose"]["upper_arm_l"]["rotation"][0] < late["final_pose"]["upper_arm_l"]["rotation"][0]


def test_gaze_affects_head_and_neck_orientation():
    base_scene = {
        "id": "s1",
        "duration": 2.0,
        "actors": [
            {
                "id": "a1",
                "keyframes": [
                    {"time": 0.0, "transform": {"position": [0, 0, 0], "rotation": [0, 0, 0]}}
                ],
            }
        ],
    }
    gaze_scene = {
        "id": "s1",
        "duration": 2.0,
        "actors": [
            {
                "id": "a1",
                "keyframes": [
                    {
                        "time": 0.0,
                        "transform": {"position": [0, 0, 0], "rotation": [0, 0, 0]},
                        "gaze": {"target": [2.0, 1.55, 0.0], "weight": 1.0},
                    }
                ],
            }
        ],
    }
    no_gaze = evaluate_scene(base_scene, 0.5)["actors"][0]["final_pose"]
    with_gaze = evaluate_scene(gaze_scene, 0.5)["actors"][0]["final_pose"]
    assert abs(with_gaze["head"]["rotation"][1]) > abs(no_gaze["head"]["rotation"][1]) + 20.0
    assert abs(with_gaze["neck"]["rotation"][1]) > abs(no_gaze.get("neck", {"rotation": [0, 0, 0]})["rotation"][1]) + 10.0


def test_contacts_affect_arm_posture():
    base_scene = {
        "id": "s1",
        "duration": 2.0,
        "props": [{"id": "sofa", "transform": {"position": [0, 0, 1.0]}}],
        "actors": [
            {"id": "a1", "keyframes": [{"time": 0.0, "transform": {"position": [0, 0, 0]}}]}
        ],
    }
    contact_scene = {
        "id": "s1",
        "duration": 2.0,
        "props": [{"id": "sofa", "transform": {"position": [0, 0, 1.0]}}],
        "actors": [
            {
                "id": "a1",
                "keyframes": [
                    {
                        "time": 0.0,
                        "transform": {"position": [0, 0, 0]},
                        "contacts": [{"effector": "right_hand", "target_id": "sofa", "weight": 1.0}],
                    }
                ],
            }
        ],
    }
    no_contact = evaluate_scene(base_scene, 0.5)["actors"][0]["final_pose"]
    with_contact = evaluate_scene(contact_scene, 0.5)["actors"][0]["final_pose"]
    assert with_contact["upper_arm_r"]["rotation"][0] > no_contact["upper_arm_r"]["rotation"][0] + 25.0


def test_living_room_embrace_seven_beats_and_blender_rig(tmp_path):
    film = load_film(EMBRACE_SCENE)
    scene = film["scenes"][0]

    # Beat 1: standing
    s0 = evaluate_scene(scene, 0.5, film.get("action_clips"))
    assert s0["shot_id"] == "wide-living-room"
    # Beat 3: Liam walking
    s3 = evaluate_scene(scene, 4.0, film.get("action_clips"))
    assert s3["shot_id"] == "medium-approach"
    assert any(c["clip"] == "walk" for c in s3["actors"][1]["active_clips"])
    # Beat 5/6: embrace with raised/wrapped arms and close shot
    s7 = evaluate_scene(scene, 7.6, film.get("action_clips"))
    assert s7["shot_id"] == "close-embrace"
    assert any(c["clip"] in ("hug", "hold_hug") for c in s7["actors"][0]["active_clips"])
    assert any(c["clip"] in ("hug", "hold_hug") for c in s7["actors"][1]["active_clips"])
    assert abs(s7["actors"][0]["final_pose"]["forearm_l"]["rotation"][0]) > 25.0
    assert abs(s7["actors"][1]["final_pose"]["forearm_r"]["rotation"][0]) > 25.0
    # Beat 7: separate
    s11 = evaluate_scene(scene, 11.2, film.get("action_clips"))
    assert s11["shot_id"] == "two-shot-release"
    assert s11["actors"][0]["transform"]["position"][0] < -0.5

    script = generate_blender_script(film, tmp_path, fps=24, width=1280, height=720, mp4_path=tmp_path / "out.mp4")
    for bone in HUMANOID_BONES:
        assert f'"{bone}"' in script
