import math
from pathlib import Path

from avfs.film import load_film
from avfs.orientation import forward_vector_from_euler_deg
from avfs.render.blender import generate_blender_script
from avfs.timeline import evaluate_scene

ORIENT_FILM = Path(__file__).resolve().parents[1] / "examples" / "facial_orientation_test.json"


def test_forward_vector_conventions():
    assert forward_vector_from_euler_deg([0, 0, 0]) == [0.0, 0.0, 1.0]
    assert forward_vector_from_euler_deg([0, 90, 0]) == [1.0, 0.0, 0.0]
    assert forward_vector_from_euler_deg([0, 180, 0]) == [0.0, 0.0, -1.0]


def test_body_head_eye_independence_and_metadata():
    film = load_film(ORIENT_FILM)
    scene = film["scenes"][0]

    # Shot 1: front-facing camera (-Z)
    s_front = evaluate_scene(scene, 0.5)
    ori_front = s_front["actors"][0]["orientation"]
    assert ori_front["face_visibility"] == "front"
    assert ori_front["head_body_angle_deg"] < 1.0

    # Shot 2: 45-deg three-quarter
    s_3q = evaluate_scene(scene, 2.5)
    assert s_3q["actors"][0]["orientation"]["face_visibility"] == "three_quarter"

    # Shot 3: 90-deg side profile
    s_side = evaluate_scene(scene, 4.0)
    assert s_side["actors"][0]["orientation"]["face_visibility"] == "profile"

    # Shot 4: back view
    s_back = evaluate_scene(scene, 6.5)
    assert s_back["actors"][0]["orientation"]["face_visibility"] == "back"

    # Shot 5: body forward [0,180,0], head turned -60 deg, eyes_only gaze at camera
    s_turn = evaluate_scene(scene, 8.0)
    ori_turn = s_turn["actors"][0]["orientation"]
    assert ori_turn["body_forward"] == [0.0, 0.0, -1.0]
    assert ori_turn["head_body_angle_deg"] > 40.0
    assert ori_turn["gaze_target"] == "camera"

    # Shot 7: Maya & Liam facing and making eye contact
    s_pair = evaluate_scene(scene, 12.5)
    maya_ori = s_pair["actors"][0]["orientation"]
    liam_ori = s_pair["actors"][1]["orientation"]
    # Maya (+X) and Liam (-X) face each other
    dot_faces = sum(a * b for a, b in zip(maya_ori["face_forward"], liam_ori["face_forward"]))
    assert dot_faces < -0.9


def test_blender_script_includes_stylized_facial_materials(tmp_path):
    film = load_film(ORIENT_FILM)
    script = generate_blender_script(film, tmp_path, timestamps=[0.5])
    assert "_eye_white" in script
    assert "_eye_dark" in script
    assert "_mouth" in script
    assert "0.124 * s" in script  # protruding nose tip
