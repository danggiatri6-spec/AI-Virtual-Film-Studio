import pytest

from avfs.easing import EASES, apply_ease, hash01, noise1
from avfs.film import FilmFormatError, validate_film
from avfs.timeline import sample_actor


def test_all_cel_studio_eases_boundary_and_determinism():
    assert len(EASES) == 13
    for name in EASES:
        assert abs(apply_ease(name, 0.0) - (0.0 if name != "step" else 0.0)) < 1e-6
        assert abs(apply_ease(name, 1.0) - 1.0) < 1e-6


def test_hash01_and_noise1_deterministic():
    assert hash01("shot-01", "cam") == hash01("shot-01", "cam")
    assert 0.0 <= hash01("a", 1) < 1.0
    assert -1.0 <= noise1(1.25, seed=7) <= 1.0


def test_timeline_keyframe_ease_and_validation():
    actor = {
        "id": "maya",
        "keyframes": [
            {"time": 0.0, "transform": {"position": [0.0, 0.0, 0.0]}},
            {"time": 1.0, "ease": "in", "transform": {"position": [8.0, 0.0, 0.0]}},
        ],
    }
    # Cubic ease-in at t=0.5 => u^3 = 0.125 => x = 1.0
    pos = sample_actor(actor, 0.5)["position"]
    assert abs(pos[0] - 1.0) < 1e-6

    bad_film = {
        "format": "avfs-film",
        "version": 1,
        "fps": 24,
        "scenes": [
            {
                "id": "s1",
                "duration": 2.0,
                "actors": [
                    {
                        "id": "a1",
                        "keyframes": [
                            {"time": 0.0, "ease": "nonexistent_curve", "transform": {"position": [0, 0, 0]}}
                        ],
                    }
                ],
            }
        ],
    }
    with pytest.raises(FilmFormatError, match="unknown ease"):
        validate_film(bad_film)
