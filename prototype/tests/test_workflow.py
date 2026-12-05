import copy
import hashlib
from pathlib import Path

from avfs.film import load_film
from avfs.render import render_scene
from avfs.timeline import evaluate_scene

EXAMPLE_SCENE = Path(__file__).resolve().parents[1] / "examples" / "living_room_scene.json"


def _sha256_files(paths: list[str]) -> list[str]:
    return [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths]


def test_workflow_1_deterministic_repeatability(tmp_path):
    film = load_film(EXAMPLE_SCENE)
    run_a = render_scene(film, tmp_path / "a", backend="software", fps=1, width=160, height=90)
    run_b = render_scene(film, tmp_path / "b", backend="software", fps=1, width=160, height=90)
    assert _sha256_files(run_a["frames"]) == _sha256_files(run_b["frames"])


def test_workflow_2_keyframe_edit_localized(tmp_path):
    film_a = load_film(EXAMPLE_SCENE)
    film_b = copy.deepcopy(film_a)
    # Modify Maya's keyframe at t=5.0 (index 2); frames at t=0,1,2 should be unaffected
    film_b["scenes"][0]["actors"][0]["keyframes"][2]["transform"]["position"] = [-0.3, 0.0, 0.5]

    run_a = render_scene(film_a, tmp_path / "a", backend="software", fps=1, width=160, height=90)
    run_b = render_scene(film_b, tmp_path / "b", backend="software", fps=1, width=160, height=90)

    hashes_a = _sha256_files(run_a["frames"])
    hashes_b = _sha256_files(run_b["frames"])
    # t=0, 1, 2 (indices 0, 1, 2) are before the t=2->5 segment
    assert hashes_a[:3] == hashes_b[:3]
    # t=5 (index 5) must differ
    assert hashes_a[5] != hashes_b[5]


def test_workflow_3_prop_placement_fixed_across_shots():
    film = load_film(EXAMPLE_SCENE)
    scene = film["scenes"][0]
    s1 = evaluate_scene(scene, 1.0)
    s2 = evaluate_scene(scene, 5.0)
    s3 = evaluate_scene(scene, 8.0)
    assert s1["props"] == s2["props"] == s3["props"]


def test_workflow_4_camera_cuts_follow_film_document():
    film = load_film(EXAMPLE_SCENE)
    scene = film["scenes"][0]
    assert evaluate_scene(scene, 0.0)["shot_id"] == "wide-two-shot"
    assert evaluate_scene(scene, 2.9)["shot_id"] == "wide-two-shot"
    assert evaluate_scene(scene, 3.0)["shot_id"] == "medium-embrace"
    assert evaluate_scene(scene, 6.9)["shot_id"] == "medium-embrace"
    assert evaluate_scene(scene, 7.0)["shot_id"] == "close-embrace"
    assert evaluate_scene(scene, 10.0)["shot_id"] == "close-embrace"
