"""Export AVFS film scenes to FilmStudio Core Actor Protocol v0.1 commands."""
from __future__ import annotations

from typing import Any


def export_actor_commands(film: dict[str, Any], scene_id: str | None = None) -> list[dict[str, Any]]:
    """Convert scene actor keyframes into deterministic ActorCommand v0.1 envelopes."""
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise ValueError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]

    commands: list[dict[str, Any]] = []
    seq_by_actor: dict[str, int] = {}
    cmd_index = 1

    # Gather all keyframe events sorted deterministically by (time, actor_id)
    events: list[tuple[float, str, dict[str, Any]]] = []
    for actor in scene.get("actors", []):
        aid = actor["id"]
        for kf in actor.get("keyframes", []):
            events.append((float(kf["time"]), aid, kf))
    events.sort(key=lambda item: (item[0], item[1]))

    for t, aid, kf in events:
        seq = seq_by_actor.get(aid, 0) + 1
        seq_by_actor[aid] = seq
        action = kf.get("action", "move_to")
        params: dict[str, Any] = {
            "scene_id": scene["id"],
            "time_offset_s": t,
        }
        if "transform" in kf:
            params["transform"] = kf["transform"]
        if "emotion" in kf:
            params["emotion"] = kf["emotion"]
        if "gaze" in kf:
            params["gaze"] = kf["gaze"]
        if "contacts" in kf:
            params["contacts"] = kf["contacts"]

        commands.append(
            {
                "protocol_version": "0.1",
                "command_id": f"cmd-{scene['id']}-{cmd_index:06d}",
                "actor_id": aid,
                "sequence": seq,
                "action": action,
                "parameters": params,
                "execute_at_offset_s": t,
            }
        )
        cmd_index += 1

    return commands
