from pathlib import Path

from avfs.director import SHOT_TYPES, direct_shot
from avfs.film import load_film, validate_film
from avfs.planner import RuleBasedSemanticExtractor, compile_story_plan_to_film, plan_screenplay
from avfs.scene_registry import get_scene_definition, resolve_interaction_point
from avfs.spatial import approach_for_contact, face_target, move_toward, sit_on, stand_beside
from avfs.timeline import evaluate_scene

REUNION_JSON = Path(__file__).resolve().parents[1] / "examples" / "quiet_reunion.json"


def test_scene_asset_registry_living_room_01():
    scene_def = get_scene_definition("living_room_01")
    assert set(scene_def.objects.keys()) == {"sofa", "coffee-table", "door", "lamp"}
    seat = resolve_interaction_point("living_room_01", "sofa", "left_seat")
    assert len(seat) == 3
    assert seat[0] < 0


def test_semantic_spatial_relations():
    pos, rot = sit_on("living_room_01", "sofa", "left_seat")
    assert pos[2] > 0
    assert rot == [0.0, 180.0, 0.0]

    door_pos, door_rot = stand_beside("living_room_01", "door", "inside")
    assert door_pos[0] > 1.0
    assert len(door_rot) == 3

    new_pos, _ = move_toward([1.6, 0.0, 1.1], [0.0, 0.0, 0.0], keep_distance=0.8)
    assert new_pos[0] < 1.6
    c_pos, _ = approach_for_contact([0.8, 0.0, 0.0], [0.0, 0.0, 0.0], contact_distance=0.38)
    assert abs(c_pos[0] - 0.38) < 0.01
    assert len(face_target(c_pos, [0.0, 0.0, 0.0])) == 3


def test_camera_director_all_six_shot_types():
    for shot_type in SHOT_TYPES:
        cam = direct_shot(shot_type, [-0.5, 0.0, 0.2], [0.6, 0.0, 0.3], scene_bounds=(8.0, 3.0, 8.0))
        assert cam["lens_mm"] > 0
        # 180-degree continuity: camera stays on audience -Z side
        assert cam["position"][2] < 0.5
        assert -4.0 <= cam["position"][0] <= 4.0


def test_story_plan_ir_and_compiler():
    extractor = RuleBasedSemanticExtractor()
    plan = extractor.extract_story_plan(
        "Maya sits on the sofa.\nLiam walks toward Maya.\nMaya and Liam embrace.",
        title="IR Test",
        fps=24,
    )
    assert len(plan.beats) == 3
    assert plan.beats[0].action_intent == "sit"
    assert plan.beats[0].target_id == "sofa"
    assert plan.beats[2].action_intent == "hug"
    film = compile_story_plan_to_film(plan)
    validate_film(film)


def test_quiet_reunion_30s_short_drama_consistency():
    film = load_film(REUNION_JSON)
    scene = film["scenes"][0]
    assert scene["duration"] >= 25.0
    assert len(scene["actors"]) == 2
    assert len(scene["props"]) == 4
    assert len(scene["shots"]) >= 10

    # Furniture must remain fixed across all shots
    s_start = evaluate_scene(scene, 0.5)
    s_mid = evaluate_scene(scene, 14.0)
    s_end = evaluate_scene(scene, scene["duration"] - 0.5)
    assert s_start["props"] == s_mid["props"] == s_end["props"]
