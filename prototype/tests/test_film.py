import pytest
from avfs.film import FilmFormatError, validate_film

def sample_film():
    return {"format": "avfs-film", "version": 1, "fps": 30, "scenes": [{
        "id": "scene-1", "duration": 2,
        "actors": [{"id": "actor-1", "keyframes": [
            {"time": 0, "transform": {"position": [0, 0, 0]}},
            {"time": 1, "transform": {"position": [1, 0, 0]}}
        ]}]
    }]}

def test_valid_document():
    validate_film(sample_film())

def test_unsorted_keyframes_rejected():
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][1]["time"] = 0
    with pytest.raises(FilmFormatError):
        validate_film(film)

def test_invalid_vector_rejected():
    film = sample_film()
    film["scenes"][0]["actors"][0]["keyframes"][0]["transform"]["position"] = [0, 1]
    with pytest.raises(FilmFormatError):
        validate_film(film)
