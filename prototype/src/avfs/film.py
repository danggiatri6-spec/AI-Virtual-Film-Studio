"""Loading and validation for the renderer-independent AVFS film format."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

class FilmFormatError(ValueError):
    """Raised when a film document is malformed."""

def load_film(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FilmFormatError(f"Invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise FilmFormatError("Film root must be an object.")
    validate_film(data)
    return data

def validate_film(film: dict[str, Any]) -> None:
    if film.get("format") != "avfs-film" or film.get("version") != 1:
        raise FilmFormatError("Expected format='avfs-film' and version=1.")
    fps = film.get("fps")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or fps <= 0:
        raise FilmFormatError("fps must be a positive number.")
    scenes = film.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise FilmFormatError("scenes must be a non-empty array.")
    seen_scenes: set[str] = set()
    for scene in scenes:
        if not isinstance(scene, dict):
            raise FilmFormatError("Each scene must be an object.")
        sid = _string(scene, "id", "scene")
        if sid in seen_scenes:
            raise FilmFormatError(f"Duplicate scene id: {sid}")
        seen_scenes.add(sid)
        duration = scene.get("duration")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration <= 0:
            raise FilmFormatError(f"Scene {sid}: duration must be positive.")
        actors = scene.get("actors", [])
        if not isinstance(actors, list):
            raise FilmFormatError(f"Scene {sid}: actors must be an array.")
        actor_ids: set[str] = set()
        for actor in actors:
            aid = _string(actor, "id", f"actor in {sid}")
            if aid in actor_ids:
                raise FilmFormatError(f"Scene {sid}: duplicate actor {aid}.")
            actor_ids.add(aid)
            frames = actor.get("keyframes", [])
            if not isinstance(frames, list):
                raise FilmFormatError(f"Actor {aid}: keyframes must be an array.")
            last = -1.0
            for frame in frames:
                t = frame.get("time")
                if not isinstance(t, (int, float)) or isinstance(t, bool) or t < 0 or t <= last:
                    raise FilmFormatError(f"Actor {aid}: keyframe times must be non-negative and strictly increasing.")
                last = float(t)
                transform = frame.get("transform", {})
                for name in ("position", "rotation", "scale"):
                    if name in transform:
                        vec = transform[name]
                        if not isinstance(vec, list) or len(vec) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vec):
                            raise FilmFormatError(f"Actor {aid}: {name} must be a 3-number vector.")
        shots = scene.get("shots", [])
        if not isinstance(shots, list):
            raise FilmFormatError(f"Scene {sid}: shots must be an array.")
        for shot in shots:
            _string(shot, "id", f"shot in {sid}")
            start, end = shot.get("start", 0), shot.get("end", duration)
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or not 0 <= start < end <= duration:
                raise FilmFormatError(f"Scene {sid}: shot range must be within scene duration.")

def _string(obj: Any, key: str, context: str) -> str:
    if not isinstance(obj, dict):
        raise FilmFormatError(f"{context} must be an object.")
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FilmFormatError(f"{context}: {key} must be a non-empty string.")
    return value
