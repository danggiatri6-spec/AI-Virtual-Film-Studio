import math
from pathlib import Path

from avfs.film import load_film, validate_film
from avfs.ik import apply_contact_clearance, compute_foot_locking, solve_two_bone_arm_ik
from avfs.planner import plan_screenplay
from avfs.render import render_scene
from avfs.render.blender import generate_blender_script

EMBRACE_SCENE = Path(__file__).resolve().parents[1] / "examples" / "living_room_embrace.json"


def test_two_bone_arm_ik_reaches_target_without_nan():
    ik = solve_two_bone_arm_ik([0.1, 0.05, 0.42], side="l")
    assert all(math.isfinite(v) for v in ik["upper_arm"])
    assert all(math.isfinite(v) for v in ik["forearm"])
    assert ik["forearm"][0] > 10.0  # elbow bends to reach target


def test_contact_clearance_keeps_hand_outside_body_radius():
    actor_pos = [-0.2, 0.0, 0.0]
    partner_center = [0.2, 1.3, 0.0]
    tgt = apply_contact_clearance(actor_pos, partner_center, min_radius=0.22, lateral_sign=1.0)
    dist_xz = math.hypot(tgt[0] - partner_center[0], tgt[2] - partner_center[2])
    assert dist_xz >= 0.20


def test_foot_locking_identifies_stance_during_walk_and_idle():
    pose = {"thigh_l": {"rotation": [20.0, 0.0, 0.0]}, "shin_l": {"rotation": [10.0, 0.0, 0.0]}}
    lock_idle = compute_foot_locking(pose, [{"clip": "idle", "phase": 0.2, "weight": 1.0}])
    assert lock_idle["left_locked"] and lock_idle["right_locked"]
    assert pose["foot_l"]["rotation"][0] < 0.0  # counter-rotated flat

    lock_walk = compute_foot_locking({}, [{"clip": "walk", "phase": 0.25, "weight": 1.0}])
    assert not lock_walk["left_locked"] and lock_walk["right_locked"]


def test_preview_and_final_modes_in_software_renderer(tmp_path):
    film = load_film(EMBRACE_SCENE)
    preview_res = render_scene(film, tmp_path / "prev", backend="software", mode="preview", keyframes_only=True)
    assert preview_res["mode"] == "preview"
    assert preview_res["frame_count"] == 4  # 1 representative frame per shot
    assert preview_res["width"] == 480

    final_res = render_scene(film, tmp_path / "fin", backend="software", mode="final", fps=2, width=320, height=180)
    assert final_res["mode"] == "final"
    assert final_res["frame_count"] == 24


def test_blender_script_uses_smooth_skinned_armature(tmp_path):
    film = load_film(EMBRACE_SCENE)
    script = generate_blender_script(film, tmp_path, timestamps=[0.5, 7.6])
    assert "add_lofted_tube" in script
    assert "vertex_groups" in script
    assert 'modifiers.new("Armature", "ARMATURE")' in script


def test_screenplay_planner_generates_valid_avfs_film():
    script = """
    INT. LIVING ROOM - NIGHT
    Maya stands near the sofa.
    Maya turns toward Liam.
    Liam walks toward Maya.
    Maya and Liam embrace.
    They hold the embrace.
    They separate.
    """
    film = plan_screenplay(script, title="Screenplay Test", fps=24)
    validate_film(film)
    scene = film["scenes"][0]
    assert len(scene["actors"]) == 2
    assert len(scene["shots"]) >= 5
    clips = {t["clip"] for a in scene["actors"] for t in a["action_tracks"]}
    assert {"turn", "walk", "hug", "hold_hug", "release_hug"}.issubset(clips)


def test_screenplay_planner_parses_arbitrary_chinese_dialogue_speakers():
    script = "\\n".join([
        "INT. LIVING ROOM - NIGHT",
        "林晚：你还记得吗？",
        "陈默：我从来没忘。",
    ])
    film = plan_screenplay(script, title="Dialogue Speaker Test", fps=24)
    scene = film["scenes"][0]
    assert len(scene["actors"]) == 2
    dialogue_shots = [shot for shot in scene["shots"] if shot.get("dialogue")]
    assert [shot["dialogue"] for shot in dialogue_shots] == ["你还记得吗？", "我从来没忘。"]
    assert [shot["dialogue_speaker_id"] for shot in dialogue_shots] == ["林晚", "陈默"]
