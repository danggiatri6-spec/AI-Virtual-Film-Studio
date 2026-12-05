"""Deterministic Screenplay-to-Performance Planner for AVFS."""
from __future__ import annotations

import re
from typing import Any

from .film import validate_film

_DEFAULT_PROPS = [
    {"id": "sofa", "asset": "props.sofa_gray", "transform": {"position": [0.0, 0.0, 0.8], "rotation": [0.0, 0.0, 0.0]}},
    {"id": "coffee-table", "asset": "props.coffee_table_wood", "transform": {"position": [0.0, 0.0, -1.1], "rotation": [0.0, 0.0, 0.0]}},
    {"id": "door", "asset": "props.door_white", "transform": {"position": [2.5, 0.0, 1.8], "rotation": [0.0, 90.0, 0.0]}},
]


def _classify_beat(line: str) -> str:
    low = line.lower()
    if any(k in low for k in ("embrace", "hug", "拥抱", "抱住")):
        if any(k in low for k in ("hold", "stay", "保持")):
            return "hold_hug"
        if any(k in low for k in ("release", "separate", "step back", "分开", "松开")):
            return "release_hug"
        return "hug"
    if any(k in low for k in ("separate", "part", "step back", "分开", "后退")):
        return "release_hug"
    if any(k in low for k in ("sit", "坐下", "坐在")):
        return "sit"
    if any(k in low for k in ("stand up", "rise", "站起")):
        return "stand_up"
    if any(k in low for k in ("walk", "approach", "closer", "走近", "走向", "靠近")):
        return "walk"
    if any(k in low for k in ("turn", "转身", "转向")):
        return "turn"
    if any(k in low for k in ("look", "gaze", "看", "注视")):
        return "look_at"
    if any(k in low for k in ("reach", "伸手")):
        return "reach"
    return "idle"


def plan_screenplay(
    screenplay_text: str,
    *,
    title: str = "Planned Scene",
    fps: int = 24,
) -> dict[str, Any]:
    """Convert natural-language screenplay text into a validated AVFS film JSON document."""
    lines = [ln.strip() for ln in screenplay_text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("Screenplay text cannot be empty.")

    # Detect actors (support Maya/Liam or custom names; default to Maya & Liam if 2-actor cues exist)
    actors_found: list[str] = []
    for name in ("Maya", "Liam", "Alex", "Elena"):
        if re.search(rf"\b{name}\b", screenplay_text, re.IGNORECASE):
            actors_found.append(name.lower())
    if not actors_found:
        actors_found = ["maya", "liam"]

    actor_states: dict[str, dict[str, Any]] = {}
    for idx, aid in enumerate(actors_found):
        x0 = -0.9 if idx == 0 else 1.0 + (idx - 1) * 0.8
        rot_y = 15.0 if idx == 0 else -90.0
        asset = "actors.female_base" if aid in ("maya", "elena") else "actors.male_base"
        actor_states[aid] = {
            "id": aid,
            "asset": asset,
            "display_name": aid.capitalize(),
            "pos": [x0, 0.0, -0.3],
            "rot": [0.0, rot_y, 0.0],
            "keyframes": [
                {
                    "time": 0.0,
                    "action": "idle",
                    "emotion": "neutral",
                    "transform": {"position": [x0, 0.0, -0.3], "rotation": [0.0, rot_y, 0.0]},
                }
            ],
            "action_tracks": [],
        }

    t = 0.0
    shots: list[dict[str, Any]] = []
    shot_idx = 1

    for line in lines:
        # Skip pure scene headings
        if line.upper().startswith(("INT.", "EXT.")) and len(line) < 60:
            continue

        beat = _classify_beat(line)
        dur = 2.0 if beat in ("walk", "hug", "hold_hug") else 1.5
        start_t = round(t, 3)
        end_t = round(t + dur, 3)

        # Determine which actors are referenced in this beat (or all if plural/general)
        mentioned = [aid for aid in actors_found if re.search(rf"\b{aid}\b", line, re.IGNORECASE)]
        if not mentioned:
            mentioned = list(actors_found)

        for aid in mentioned:
            st = actor_states[aid]
            other = next((o for o in actors_found if o != aid), None)
            pos = list(st["pos"])
            rot = list(st["rot"])

            if beat == "turn" and other:
                rot[1] = 90.0 if pos[0] < actor_states[other]["pos"][0] else -90.0
            elif beat == "walk" and other:
                ox = actor_states[other]["pos"][0]
                pos[0] = round(pos[0] + (ox - pos[0]) * 0.65, 3)
                rot[1] = 90.0 if pos[0] < ox else -90.0
            elif beat == "hug" and other:
                ox = actor_states[other]["pos"][0]
                mid_x = (pos[0] + ox) * 0.5
                sign = -1.0 if pos[0] < ox else 1.0
                pos[0] = round(mid_x + sign * 0.18, 3)
                rot[1] = 90.0 if sign < 0 else -90.0
            elif beat == "release_hug" and other:
                ox = actor_states[other]["pos"][0]
                sign = -1.0 if pos[0] < ox else 1.0
                pos[0] = round(pos[0] + sign * 0.4, 3)
            elif beat == "sit":
                pos = [0.0 if aid == actors_found[0] else 0.5, 0.0, 0.7]
                rot = [0.0, 180.0, 0.0]

            st["pos"] = pos
            st["rot"] = rot

            kf: dict[str, Any] = {
                "time": end_t,
                "action": beat,
                "transform": {"position": pos, "rotation": rot},
            }
            if other:
                kf["gaze"] = {"target": other, "weight": 0.9}
            if beat in ("hug", "hold_hug") and other:
                kf["contacts"] = [{"effector": "both_hands", "target_id": other, "weight": 0.85}]
            elif beat == "sit":
                kf["contacts"] = [{"effector": "both_hands", "target_id": "sofa", "weight": 0.5}]

            if kf["time"] > st["keyframes"][-1]["time"]:
                st["keyframes"].append(kf)

            st["action_tracks"].append(
                {
                    "clip": beat,
                    "start": start_t,
                    "end": end_t,
                    "blend_in": min(0.25, dur * 0.2),
                    "blend_out": min(0.25, dur * 0.2),
                    "loop": beat in ("idle", "walk", "hold_hug"),
                }
            )

        # Pick framing based on beat
        if beat in ("hug", "hold_hug"):
            cam = {"position": [0.0, 1.5, -1.9], "target": [0.0, 1.25, -0.3], "lens_mm": 75}
        elif beat in ("walk", "reach"):
            cam = {"position": [0.2, 1.55, -2.8], "target": [0.0, 1.15, -0.3], "lens_mm": 50}
        else:
            cam = {"position": [0.0, 1.85, -4.4], "target": [0.0, 1.0, -0.2], "lens_mm": 35}

        shots.append({"id": f"shot-{shot_idx:02d}-{beat}", "start": start_t, "end": end_t, "camera": cam})
        shot_idx += 1
        t = end_t

    duration = max(1.0, round(t, 3))
    film: dict[str, Any] = {
        "format": "avfs-film",
        "version": 1,
        "title": title,
        "fps": fps,
        "scenes": [
            {
                "id": "planned-scene",
                "duration": duration,
                "set": {"asset": "sets.modern_living_room", "units": "meters", "origin": "room_center"},
                "props": _DEFAULT_PROPS,
                "actors": [
                    {
                        "id": st["id"],
                        "asset": st["asset"],
                        "display_name": st["display_name"],
                        "action_tracks": st["action_tracks"],
                        "keyframes": st["keyframes"],
                    }
                    for st in actor_states.values()
                ],
                "shots": shots,
            }
        ],
    }
    validate_film(film)
    return film
