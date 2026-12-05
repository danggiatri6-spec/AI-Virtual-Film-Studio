import copy
import hashlib
import json
from pathlib import Path

import pytest

from avfs.director import direct_shot, validate_shot_continuity
from avfs.film import load_film, validate_film
from avfs.incremental import diff_shots, render_incremental_shots
from avfs.performance import plan_performance_events
from avfs.planner import LLMDirectorBackend, StoryBeat, plan_screenplay

DRAMA_60S = Path(__file__).resolve().parents[1] / "examples" / "sixty_second_drama.json"


def test_llm_director_backend_validates_and_compiles():
    def fake_llm(_prompt: str) -> str:
        return json.dumps(
            {
                "title": "LLM Planned",
                "scene_id": "living_room_01",
                "actors": ["maya", "liam"],
                "beats": [
                    {
                        "actors": ["maya"],
                        "relationship": "distant",
                        "emotion": "sad",
                        "cause": "scene_start",
                        "action_intent": "sit",
                        "target_id": "sofa",
                        "shot_intent": "establishing",
                        "duration_s": 2.5,
                    },
                    {
                        "actors": ["maya", "liam"],
                        "relationship": "tense",
                        "emotion": "nervous",
                        "cause": "maya_reaches",
                        "action_intent": "reach",
                        "reaction_mode": "reject",
                        "target_id": "liam",
                        "shot_intent": "reaction",
                        "duration_s": 2.0,
                    },
                ],
            }
        )

    backend = LLMDirectorBackend(llm_client=fake_llm, fallback_to_rules=False)
    film = plan_screenplay("ignored", extractor=backend)
    validate_film(film)
    assert film["title"] == "LLM Planned"
    assert len(film["scenes"][0]["shots"]) == 2
    assert film["scenes"][0]["shots"][1]["id"] == "shot-02-reaction"


def test_llm_director_rejects_invalid_action():
    def bad_llm(_prompt: str) -> str:
        return json.dumps(
            {
                "scene_id": "living_room_01",
                "actors": ["maya"],
                "beats": [{"actors": ["maya"], "action_intent": "fly_to_moon", "shot_intent": "wide", "duration_s": 2.0}],
            }
        )

    backend = LLMDirectorBackend(llm_client=bad_llm, fallback_to_rules=False)
    with pytest.raises(ValueError, match="unsupported action_intent"):
        plan_screenplay("ignored", extractor=backend)


def test_performance_event_causal_reaction():
    beats = [
        StoryBeat(0, "living_room_01", ["maya", "liam"], "tense", "hopeful", "start", "reach", "liam", None, "reaction", 2.0, None, "reject"),
        StoryBeat(1, "living_room_01", ["maya", "liam"], "warm", "warm", "after_reach", "reach", "liam", None, "close_up", 2.0, None, "accept"),
    ]
    events = plan_performance_events(beats, ["maya", "liam"])
    assert events[0].actor_id == "maya" and events[0].action == "reach" and events[0].reaction_type == "initiate"
    assert events[1].actor_id == "liam" and events[1].reaction_type == "reject"
    assert events[3].actor_id == "liam" and events[3].reaction_type == "accept" and events[3].action == "hug"


def test_reaction_shot_and_continuity_validation():
    cam = direct_shot("reaction", [-0.5, 0.0, 0.2], [0.6, 0.0, 0.3])
    assert cam["lens_mm"] == 80.0
    issues = validate_shot_continuity([{"id": "s1", "camera": cam}])
    assert issues == []


def test_incremental_production_re_renders_only_modified_shot(tmp_path):
    film_a = load_film(DRAMA_60S)
    out = tmp_path / "inc_out"

    # Initial render of first 3 shots via full incremental pass (software backend for speed)
    film_a["scenes"][0]["shots"] = film_a["scenes"][0]["shots"][:3]
    film_a["scenes"][0]["duration"] = film_a["scenes"][0]["shots"][-1]["end"]

    res1 = render_incremental_shots(film_a, out, backend="software", mode="preview", keyframes_only=True)
    assert len(res1["rendered_shots"]) == 3

    shot1_file = out / "shots" / "shot-01-establishing" / "frame_0000.png"
    shot2_file = out / "shots" / "shot-02-wide" / "frame_0000.png"
    shot3_file = out / "shots" / "shot-03-over_the_shoulder" / "frame_0000.png"
    hash1_before = hashlib.sha256(shot1_file.read_bytes()).hexdigest()
    hash2_before = hashlib.sha256(shot2_file.read_bytes()).hexdigest()
    hash3_before = hashlib.sha256(shot3_file.read_bytes()).hexdigest()

    # Re-run with no changes: 0 shots rendered
    res2 = render_incremental_shots(film_a, out, backend="software", mode="preview", keyframes_only=True)
    assert res2["rendered_shots"] == []
    assert len(res2["skipped_shots"]) == 3

    # Edit ONLY shot-02 camera lens
    film_b = copy.deepcopy(film_a)
    film_b["scenes"][0]["shots"][1]["camera"]["lens_mm"] = 42.0
    diff = diff_shots(film_b, out, render_settings={"backend": "software", "mode": "preview", "width": 480, "height": 270, "fps": 3.0, "keyframes_only": True})
    assert diff["dirty_shots"] == ["shot-02-wide"]

    res3 = render_incremental_shots(film_b, out, backend="software", mode="preview", keyframes_only=True)
    assert res3["rendered_shots"] == ["shot-02-wide"]
    assert set(res3["skipped_shots"]) == {"shot-01-establishing", "shot-03-over_the_shoulder"}

    # Untouched shots remain byte-for-byte identical
    assert hashlib.sha256(shot1_file.read_bytes()).hexdigest() == hash1_before
    assert hashlib.sha256(shot3_file.read_bytes()).hexdigest() == hash3_before
    assert hashlib.sha256(shot2_file.read_bytes()).hexdigest() != hash2_before


def test_sixty_second_drama_structure():
    film = load_film(DRAMA_60S)
    scene = film["scenes"][0]
    assert scene["duration"] >= 55.0
    assert len(scene["shots"]) >= 20
    shot_ids = [s["id"] for s in scene["shots"]]
    assert any("reaction" in sid for sid in shot_ids)
    assert any("over_the_shoulder" in sid for sid in shot_ids)
    assert any("close_up" in sid for sid in shot_ids)
