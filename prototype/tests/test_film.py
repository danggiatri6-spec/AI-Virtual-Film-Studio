import math
import pytest
from avfs.film import FilmFormatError, load_film, validate_film


def sample_film():
    return {
        "format": "avfs-film",
        "version": 1,
        "title": "Test Film",
        "fps": 30,
        "scenes": [
            {
                "id": "scene-1",
                "duration": 2.0,
                "set": {"asset": "sets.test"},
                "props": [
                    {"id": "sofa", "asset": "props.sofa", "transform": {"position": [0, 0, 0]}}
                ],
                "actors": [
                    {
                        "id": "actor-1",
                        "asset": "actors.base",
                        "keyframes": [
                            {"time": 0, "transform": {"position": [0, 0, 0]}},
                            {"time": 1, "transform": {"position": [1, 0, 0]}},
                        ],
                    }
                ],
                "shots": [
                    {
                        "id": "shot-1",
                        "start": 0,
                        "end": 2.0,
                        "camera": {"position": [0, 1.5, -3], "target": [0, 1, 0], "lens_mm": 35},
                    }
                ],
            }
        ],
    }


def test_valid_document():
    validate_film(sample_film())


def test_unsorted_keyframes_rejected():
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][1]["time"] = 0
    with pytest.raises(FilmFormatError):
        validate_film(film)


def test_keyframe_beyond_duration_rejected():
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][1]["time"] = 2.5
    with pytest.raises(FilmFormatError, match="exceeds scene duration"):
        validate_film(film)


def test_invalid_vector_rejected():
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][0]["transform"]["position"] = [0, 1]
    with pytest.raises(FilmFormatError):
        validate_film(film)


@pytest.mark.parametrize("bad_val", [math.nan, math.inf, -math.inf, True])
def test_non_finite_or_bool_rejected(bad_val):
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][0]["transform"]["position"] = [bad_val, 0, 0]
    with pytest.raises(FilmFormatError):
        validate_film(film)


def test_duplicate_prop_and_shot_ids_rejected():
    film = sample_film()
    film["scenes"][0]["props"].append({"id": "sofa", "asset": "props.other"})
    with pytest.raises(FilmFormatError, match="duplicate prop"):
        validate_film(film)

    film = sample_film()
    film["scenes"][0]["shots"].append({"id": "shot-1", "start": 0, "end": 1})
    with pytest.raises(FilmFormatError, match="duplicate shot"):
        validate_film(film)


def test_invalid_shot_range_rejected():
    film = sample_film()
    film["scenes"][0]["shots"][0]["end"] = 3.0
    with pytest.raises(FilmFormatError, match="within"):
        validate_film(film)


def test_malformed_nested_objects_rejected():
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][0]["transform"] = "not-an-object"
    with pytest.raises(FilmFormatError):
        validate_film(film)


def test_load_missing_file_raises_film_format_error(tmp_path):
    with pytest.raises(FilmFormatError, match="Cannot read"):
        load_film(tmp_path / "missing.json")


def test_performance_tracks_validation():
    film = sample_film()
    film["action_clips"] = {"walk": {"duration": 1.2, "loop": True}}
    actor = film["scenes"][0]["actors"][0]
    actor["action_tracks"] = [{"clip": "walk", "start": 0.0, "end": 1.5, "blend_in": 0.2, "loop": True}]
    actor["keyframes"][0]["pose"] = {"head": {"rotation": [0, 15, 0]}}
    actor["keyframes"][0]["gaze"] = {"target": [0, 1.5, 1], "weight": 0.8}
    actor["keyframes"][0]["contacts"] = [{"effector": "right_hand", "target_id": "sofa", "anchor": "armrest"}]
    validate_film(film)
