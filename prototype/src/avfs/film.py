"""Loading and validation for the renderer-independent AVFS film format."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .easing import EASES
from .shot_ir import PRODUCTION_MODES, PRODUCTION_STATUSES


class FilmFormatError(ValueError):
    """Raised when a film document is malformed or unreadable."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "FILM_FORMAT_ERROR",
        json_path: str = "",
        suggested_fix: str = "",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.json_path = json_path
        self.suggested_fix = suggested_fix

    def to_issue(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": "error",
            "json_path": self.json_path,
            "message": str(self),
            "suggested_fix": self.suggested_fix,
        }


def load_film(path: str | Path) -> dict[str, Any]:
    """Load and validate an AVFS film JSON document from disk."""
    source = Path(path)
    try:
        raw_text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise FilmFormatError(f"Cannot read film file '{source}': {exc}") from exc
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise FilmFormatError(f"Invalid JSON in '{source}': {exc}") from exc
    if not isinstance(data, dict):
        raise FilmFormatError("Film root must be an object.")
    validate_film(data)
    return data


def validate_film(film: dict[str, Any]) -> None:
    """Validate an in-memory AVFS film dictionary."""
    if not isinstance(film, dict):
        raise FilmFormatError("Film root must be an object.")
    if film.get("format") != "avfs-film" or film.get("version") != 1 or isinstance(film.get("version"), bool):
        raise FilmFormatError("Expected format='avfs-film' and version=1.")
    if "title" in film:
        _string(film, "title", "film")
    _positive_number(film.get("fps"), "fps")

    if "action_clips" in film:
        _validate_action_clips(film["action_clips"])

    scenes = film.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise FilmFormatError("scenes must be a non-empty array.")

    seen_scenes: set[str] = set()
    for scene in scenes:
        _validate_scene(scene, seen_scenes)


def _validate_action_clips(clips: Any) -> None:
    if not isinstance(clips, dict):
        raise FilmFormatError("action_clips must be an object mapping clip ids to definitions.")
    for clip_id, spec in clips.items():
        if not isinstance(clip_id, str) or not clip_id.strip():
            raise FilmFormatError("action_clips keys must be non-empty strings.")
        if not isinstance(spec, dict):
            raise FilmFormatError(f"Action clip '{clip_id}' must be an object.")
        if "duration" in spec:
            _positive_number(spec["duration"], f"action_clips.{clip_id}.duration")
        if "loop" in spec and not isinstance(spec["loop"], bool):
            raise FilmFormatError(f"action_clips.{clip_id}.loop must be a boolean.")


def _validate_scene(scene: Any, seen_scenes: set[str]) -> None:
    if not isinstance(scene, dict):
        raise FilmFormatError("Each scene must be an object.")
    sid = _string(scene, "id", "scene")
    if sid in seen_scenes:
        raise FilmFormatError(f"Duplicate scene id: {sid}")
    seen_scenes.add(sid)

    duration = _positive_number(scene.get("duration"), f"Scene {sid}: duration")

    if "set" in scene:
        scene_set = scene["set"]
        if not isinstance(scene_set, dict):
            raise FilmFormatError(f"Scene {sid}: set must be an object.")
        if "asset" in scene_set:
            _string(scene_set, "asset", f"Scene {sid} set")

    _validate_props(scene.get("props", []), sid)
    _validate_actors(scene.get("actors", []), sid, duration)
    _validate_shots(scene.get("shots", []), sid, duration)
    if "audio_tracks" in scene:
        _validate_audio_tracks(scene["audio_tracks"], sid, duration)


def _validate_audio_tracks(tracks: Any, sid: str, duration: float) -> None:
    if not isinstance(tracks, list):
        raise FilmFormatError(f"Scene {sid}: audio_tracks must be an array.")
    seen_ids: set[str] = set()
    for tr in tracks:
        tid = _string(tr, "id", f"audio_track in {sid}")
        if tid in seen_ids:
            raise FilmFormatError(f"Scene {sid}: duplicate audio_track {tid}.")
        seen_ids.add(tid)
        _string(tr, "media_asset", f"audio_track {tid} in {sid}")
        start = _finite_number(tr.get("start", 0.0), f"audio_track {tid}: start")
        end = _finite_number(tr.get("end", duration), f"audio_track {tid}: end")
        if not (0.0 <= start < end <= duration):
            raise FilmFormatError(f"Scene {sid}: audio_track {tid} range [{start}, {end}] must be within [0, {duration}].")
        if "trim_start" in tr:
            ts = _finite_number(tr["trim_start"], f"audio_track {tid}: trim_start")
            if ts < 0:
                raise FilmFormatError(f"audio_track {tid}: trim_start must be non-negative.")
        if "volume" in tr:
            vol = _finite_number(tr["volume"], f"audio_track {tid}: volume")
            if vol < 0:
                raise FilmFormatError(f"audio_track {tid}: volume must be non-negative.")


def _validate_props(props: Any, sid: str) -> None:
    if not isinstance(props, list):
        raise FilmFormatError(f"Scene {sid}: props must be an array.")
    prop_ids: set[str] = set()
    for prop in props:
        pid = _string(prop, "id", f"prop in {sid}")
        if pid in prop_ids:
            raise FilmFormatError(f"Scene {sid}: duplicate prop {pid}.")
        prop_ids.add(pid)
        if "asset" in prop:
            _string(prop, "asset", f"Prop {pid} in {sid}")
        if "transform" in prop:
            _validate_transform(prop["transform"], f"Prop {pid}")


def _validate_actors(actors: Any, sid: str, duration: float) -> None:
    if not isinstance(actors, list):
        raise FilmFormatError(f"Scene {sid}: actors must be an array.")
    actor_ids: set[str] = set()
    for actor in actors:
        aid = _string(actor, "id", f"actor in {sid}")
        if aid in actor_ids:
            raise FilmFormatError(f"Scene {sid}: duplicate actor {aid}.")
        actor_ids.add(aid)
        if "asset" in actor:
            _string(actor, "asset", f"Actor {aid} in {sid}")
        if "display_name" in actor and not isinstance(actor["display_name"], str):
            raise FilmFormatError(f"Actor {aid}: display_name must be a string.")

        frames = actor.get("keyframes", [])
        if not isinstance(frames, list):
            raise FilmFormatError(f"Actor {aid}: keyframes must be an array.")
        last = -1.0
        for frame in frames:
            if not isinstance(frame, dict):
                raise FilmFormatError(f"Actor {aid}: each keyframe must be an object.")
            t = _finite_number(frame.get("time"), f"Actor {aid}: keyframe time")
            if t < 0 or t <= last:
                raise FilmFormatError(f"Actor {aid}: keyframe times must be non-negative and strictly increasing.")
            if t > duration:
                raise FilmFormatError(f"Actor {aid}: keyframe time {t} exceeds scene duration {duration}.")
            last = t

            if "transform" in frame:
                _validate_transform(frame["transform"], f"Actor {aid}")
            if "ease" in frame and frame["ease"] not in EASES:
                raise FilmFormatError(f"Actor {aid}: unknown ease '{frame['ease']}'.")
            if "action" in frame:
                _string(frame, "action", f"Actor {aid} keyframe")
            if "emotion" in frame:
                _string(frame, "emotion", f"Actor {aid} keyframe")
            if "emotion_intensity" in frame:
                _unit_number(frame["emotion_intensity"], f"Actor {aid}: emotion_intensity")
            if "pose" in frame:
                _validate_pose(frame["pose"], f"Actor {aid}")
            if "gaze" in frame:
                _validate_gaze(frame["gaze"], f"Actor {aid}")
            if "contacts" in frame:
                _validate_contacts(frame["contacts"], f"Actor {aid}")

        if "action_tracks" in actor:
            _validate_action_tracks(actor["action_tracks"], aid, duration)


def _validate_action_tracks(tracks: Any, aid: str, duration: float) -> None:
    if not isinstance(tracks, list):
        raise FilmFormatError(f"Actor {aid}: action_tracks must be an array.")
    for track in tracks:
        if not isinstance(track, dict):
            raise FilmFormatError(f"Actor {aid}: each action_track must be an object.")
        _string(track, "clip", f"Actor {aid} action_track")
        start = _finite_number(track.get("start"), f"Actor {aid}: action_track start")
        end = _finite_number(track.get("end"), f"Actor {aid}: action_track end")
        if not (0.0 <= start < end <= duration):
            raise FilmFormatError(f"Actor {aid}: action_track range [{start}, {end}] must be within [0, {duration}].")
        for blend_key in ("blend_in", "blend_out"):
            if blend_key in track:
                val = _finite_number(track[blend_key], f"Actor {aid}: {blend_key}")
                if val < 0:
                    raise FilmFormatError(f"Actor {aid}: {blend_key} must be non-negative.")
        if "speed" in track:
            _positive_number(track["speed"], f"Actor {aid}: action_track speed")
        if "loop" in track and not isinstance(track["loop"], bool):
            raise FilmFormatError(f"Actor {aid}: action_track loop must be a boolean.")


def _validate_pose(pose: Any, context: str) -> None:
    if not isinstance(pose, dict):
        raise FilmFormatError(f"{context}: pose must be an object mapping bone names to transforms.")
    for bone, transform in pose.items():
        if not isinstance(bone, str) or not bone.strip():
            raise FilmFormatError(f"{context}: pose bone name must be a non-empty string.")
        _validate_transform(transform, f"{context} pose[{bone}]")


def _validate_gaze(gaze: Any, context: str) -> None:
    if not isinstance(gaze, dict):
        raise FilmFormatError(f"{context}: gaze must be an object.")
    target = gaze.get("target")
    if isinstance(target, str):
        if not target.strip():
            raise FilmFormatError(f"{context}: gaze target string must be non-empty.")
    elif isinstance(target, list):
        _validate_vec3(target, f"{context}: gaze target")
    else:
        raise FilmFormatError(f"{context}: gaze target must be an actor/prop id or 3-number vector.")
    if "weight" in gaze:
        _unit_number(gaze["weight"], f"{context}: gaze weight")
    if "mode" in gaze and gaze["mode"] not in ("head_and_eyes", "eyes_only"):
        raise FilmFormatError(f"{context}: gaze mode must be 'head_and_eyes' or 'eyes_only'.")


def _validate_contacts(contacts: Any, context: str) -> None:
    if not isinstance(contacts, list):
        raise FilmFormatError(f"{context}: contacts must be an array.")
    for contact in contacts:
        if not isinstance(contact, dict):
            raise FilmFormatError(f"{context}: each contact must be an object.")
        _string(contact, "effector", f"{context} contact")
        _string(contact, "target_id", f"{context} contact")
        if "anchor" in contact and not isinstance(contact["anchor"], str):
            raise FilmFormatError(f"{context} contact: anchor must be a string.")
        if "weight" in contact:
            _unit_number(contact["weight"], f"{context} contact: weight")


def _validate_shots(shots: Any, sid: str, duration: float) -> None:
    if not isinstance(shots, list):
        raise FilmFormatError(f"Scene {sid}: shots must be an array.")
    shot_ids: set[str] = set()
    for shot in shots:
        if not isinstance(shot, dict):
            raise FilmFormatError(f"Scene {sid}: each shot must be an object.")
        shot_id = _string(shot, "id", f"shot in {sid}")
        if shot_id in shot_ids:
            raise FilmFormatError(f"Scene {sid}: duplicate shot {shot_id}.")
        shot_ids.add(shot_id)

        start = _finite_number(shot.get("start", 0), f"Scene {sid} shot {shot_id}: start")
        end = _finite_number(shot.get("end", duration), f"Scene {sid} shot {shot_id}: end")
        if not (0.0 <= start < end <= duration):
            raise FilmFormatError(f"Scene {sid}: shot {shot_id} range [{start}, {end}] must be within [0, {duration}].")

        if "camera" in shot:
            _validate_camera(shot["camera"], f"Scene {sid} shot {shot_id}", start, end)
        _validate_shot_ir_fields(shot, f"Scene {sid} shot {shot_id}")


def _validate_shot_ir_fields(shot: dict[str, Any], context: str) -> None:
    if "production_mode" in shot and shot["production_mode"] not in PRODUCTION_MODES:
        raise FilmFormatError(f"{context}: invalid production_mode '{shot['production_mode']}'.")
    if "production_status" in shot and shot["production_status"] not in PRODUCTION_STATUSES:
        raise FilmFormatError(f"{context}: invalid production_status '{shot['production_status']}'.")
    for list_key in ("characters", "input_references"):
        if list_key in shot:
            val = shot[list_key]
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                raise FilmFormatError(f"{context}: {list_key} must be a list of non-empty strings.")
    for opt_str in ("environment", "camera_description", "visual_style", "story_beat", "media_asset"):
        if opt_str in shot and shot[opt_str] is not None and not isinstance(shot[opt_str], str):
            raise FilmFormatError(f"{context}: {opt_str} must be a string.")
    for opt_dict in ("continuity_in", "continuity_out", "generation_metadata", "media_trim", "transition"):
        if opt_dict in shot and shot[opt_dict] is not None and not isinstance(shot[opt_dict], dict):
            raise FilmFormatError(f"{context}: {opt_dict} must be an object.")


def _validate_camera(camera: Any, context: str, shot_start: float, shot_end: float) -> None:
    if not isinstance(camera, dict):
        raise FilmFormatError(f"{context}: camera must be an object.")
    for vec_key in ("position", "target"):
        if vec_key in camera:
            _validate_vec3(camera[vec_key], f"{context} camera.{vec_key}")
    if "lens_mm" in camera:
        _positive_number(camera["lens_mm"], f"{context} camera.lens_mm")
    if "keyframes" in camera:
        kfs = camera["keyframes"]
        if not isinstance(kfs, list):
            raise FilmFormatError(f"{context}: camera.keyframes must be an array.")
        last = -1.0
        for kf in kfs:
            if not isinstance(kf, dict):
                raise FilmFormatError(f"{context}: each camera keyframe must be an object.")
            t = _finite_number(kf.get("time"), f"{context}: camera keyframe time")
            if t < shot_start or t > shot_end or t <= last:
                raise FilmFormatError(
                    f"{context}: camera keyframe time {t} must be strictly increasing within [{shot_start}, {shot_end}]."
                )
            last = t
            for vec_key in ("position", "target"):
                if vec_key in kf:
                    _validate_vec3(kf[vec_key], f"{context} camera keyframe.{vec_key}")
            if "lens_mm" in kf:
                _positive_number(kf["lens_mm"], f"{context} camera keyframe.lens_mm")


def _validate_transform(transform: Any, context: str) -> None:
    if not isinstance(transform, dict):
        raise FilmFormatError(f"{context}: transform must be an object.")
    for name in ("position", "rotation", "scale"):
        if name in transform:
            _validate_vec3(transform[name], f"{context}: {name}")


def _validate_vec3(vec: Any, context: str) -> None:
    if not isinstance(vec, list) or len(vec) != 3:
        raise FilmFormatError(f"{context} must be a 3-number vector.")
    for v in vec:
        _finite_number(v, context)


def _finite_number(value: Any, context: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise FilmFormatError(f"{context} must be a finite number.")
    return float(value)


def _positive_number(value: Any, context: str) -> float:
    num = _finite_number(value, context)
    if num <= 0:
        raise FilmFormatError(f"{context} must be positive.")
    return num


def _unit_number(value: Any, context: str) -> float:
    num = _finite_number(value, context)
    if not (0.0 <= num <= 1.0):
        raise FilmFormatError(f"{context} must be between 0 and 1.")
    return num


def _string(obj: Any, key: str, context: str) -> str:
    if not isinstance(obj, dict):
        raise FilmFormatError(f"{context} must be an object.")
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FilmFormatError(f"{context}: {key} must be a non-empty string.")
    return value
