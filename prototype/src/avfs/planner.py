"""Two-stage Screenplay-to-Performance Planner: StoryBeat IR + Deterministic Compiler."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from .director import SHOT_TYPES, direct_shot
from .film import validate_film
from .scene_registry import get_scene_definition, resolve_interaction_point
from .spatial import approach_for_contact, face_target, move_toward, sit_on, stand_beside


@dataclass
class StoryBeat:
    """Intermediate representation of a single dramatic beat."""

    beat_index: int
    scene_id: str
    actors: list[str]
    relationship: str
    emotion: str
    cause: str
    action_intent: str
    target_id: str | None = None
    target_point: str | None = None
    shot_intent: str = "wide"
    duration_s: float = 2.0
    dialogue: str | None = None


@dataclass
class StoryPlan:
    """Structured narrative plan produced by a semantic extractor before compilation."""

    title: str
    fps: int
    scene_id: str
    actors: list[str]
    beats: list[StoryBeat] = field(default_factory=list)


class SemanticPlannerBackend(Protocol):
    """Interface for screenplay-to-StoryPlan extractors (rule-based or future AI LLM)."""

    def extract_story_plan(self, screenplay_text: str, *, title: str, fps: int) -> StoryPlan: ...


def _classify_action(line: str) -> str:
    low = line.lower()
    if any(k in low for k in ("embrace", "hug", "拥抱", "抱住")):
        if any(k in low for k in ("hold", "stay", "lingers", "保持")):
            return "hold_hug"
        if any(k in low for k in ("release", "separate", "step back", "pull back", "分开", "松开")):
            return "release_hug"
        return "hug"
    if any(k in low for k in ("separate", "part", "step back", "pull back", "分开", "后退")):
        return "release_hug"
    if any(k in low for k in ("sit", "seated", "坐下", "坐在")):
        return "sit"
    if any(k in low for k in ("stand up", "rises", "rise", "stands up", "站起")):
        return "stand_up"
    if any(k in low for k in ("walk", "approach", "closer", "enters", "enter", "steps", "走近", "走向", "靠近", "走进")):
        return "walk"
    if any(k in low for k in ("turn", "转身", "转向")):
        return "turn"
    if any(k in low for k in ("look", "gaze", "stares", "watches", "看", "注视")):
        return "look_at"
    if any(k in low for k in ("reach", "伸手")):
        return "reach"
    return "idle"


def _classify_emotion(line: str, default: str = "thoughtful") -> str:
    low = line.lower()
    for label, keywords in (
        ("nervous", ("nervous", "hesitant", "tense", "anxious", "紧张", "犹豫")),
        ("sad", ("sad", "quietly", "lonely", "distant", "低落", "沉默")),
        ("hopeful", ("hopeful", "relief", "softly", "期待", "欣慰")),
        ("warm", ("warm", "smile", "tender", "affection", "微笑", "温暖")),
        ("peaceful", ("peaceful", "calm", "gentle", "平静", "安心")),
    ):
        if any(k in low for k in keywords):
            return label
    return default


def _classify_target(line: str, actors: list[str], actor_ids: list[str]) -> tuple[str | None, str | None]:
    low = line.lower()
    if "sofa" in low or "couch" in low or "沙发" in low:
        return "sofa", "left_seat" if "sit" in low or "坐" in low else "front"
    if "coffee table" in low or "table" in low or "茶几" in low:
        return "coffee-table", "front"
    if "door" in low or "门" in low:
        return "door", "threshold"
    if "lamp" in low or "灯" in low:
        return "lamp", "beside"
    # Otherwise target the other actor if mentioned or implied
    if len(actor_ids) >= 2:
        primary = actors[0] if actors else actor_ids[0]
        other = next((a for a in actor_ids if a != primary), None)
        return other, None
    return None, None


def _choose_shot_intent(beat_idx: int, action: str, has_dialogue: bool) -> str:
    if beat_idx == 0:
        return "establishing"
    if action in ("hug", "hold_hug"):
        return "close_up"
    if action == "release_hug":
        return "two_shot"
    if action == "walk":
        return "wide"
    if action in ("look_at", "turn") or has_dialogue:
        return "over_the_shoulder" if beat_idx % 2 == 1 else "medium"
    if action in ("sit", "stand_up"):
        return "medium"
    return "two_shot"


class RuleBasedSemanticExtractor:
    """Deterministic rule-based screenplay-to-StoryPlan extractor (no external LLM calls)."""

    def extract_story_plan(self, screenplay_text: str, *, title: str = "Planned Scene", fps: int = 24) -> StoryPlan:
        lines = [ln.strip() for ln in screenplay_text.splitlines() if ln.strip()]
        if not lines:
            raise ValueError("Screenplay text cannot be empty.")

        scene_id = "living_room_01"
        actors_found: list[str] = []
        for name in ("Maya", "Liam", "Alex", "Elena"):
            if re.search(rf"\b{name}\b", screenplay_text, re.IGNORECASE):
                actors_found.append(name.lower())
        if not actors_found:
            actors_found = ["maya", "liam"]

        beats: list[StoryBeat] = []
        prev_cause = "scene_start"
        relationship = "distant"
        beat_idx = 0

        for line in lines:
            if line.upper().startswith(("INT.", "EXT.")) and len(line) < 70:
                continue

            # Explicit shot tag override e.g. [shot: close_up]
            shot_override: str | None = None
            m_shot = re.search(r"\[shot:\s*([a-z_]+)\]", line, re.IGNORECASE)
            if m_shot and m_shot.group(1).lower() in SHOT_TYPES:
                shot_override = m_shot.group(1).lower()
                line = re.sub(r"\[shot:\s*[a-z_]+\]", "", line, flags=re.IGNORECASE).strip()

            # Optional dialogue extraction in quotes
            dialogue: str | None = None
            m_dlg = re.search(r'"([^"]+)"', line)
            if m_dlg:
                dialogue = m_dlg.group(1)

            action = _classify_action(line)
            emotion = _classify_emotion(line)
            mentioned = [aid for aid in actors_found if re.search(rf"\b{aid}\b", line, re.IGNORECASE)]
            if not mentioned:
                mentioned = list(actors_found)

            target_id, target_point = _classify_target(line, mentioned, actors_found)

            if action in ("hug", "hold_hug"):
                relationship = "intimate"
            elif action in ("walk", "turn", "look_at", "reach"):
                relationship = "reconnecting"

            dur = 3.0 if action in ("walk", "hold_hug") else (2.5 if action in ("hug", "sit", "stand_up", "release_hug") else 2.0)
            if dialogue:
                dur = max(dur, 2.5)

            shot_intent = shot_override or _choose_shot_intent(beat_idx, action, dialogue is not None)
            beats.append(
                StoryBeat(
                    beat_index=beat_idx,
                    scene_id=scene_id,
                    actors=mentioned,
                    relationship=relationship,
                    emotion=emotion,
                    cause=prev_cause,
                    action_intent=action,
                    target_id=target_id,
                    target_point=target_point,
                    shot_intent=shot_intent,
                    duration_s=dur,
                    dialogue=dialogue,
                )
            )
            prev_cause = f"after_{action}"
            beat_idx += 1

        if not beats:
            raise ValueError("No actionable story beats found in screenplay.")
        return StoryPlan(title=title, fps=fps, scene_id=scene_id, actors=actors_found, beats=beats)


def compile_story_plan_to_film(plan: StoryPlan) -> dict[str, Any]:
    """Compile a StoryPlan IR into a validated AVFS film JSON using Scene Registry, Spatial, and Camera Director."""
    scene_def = get_scene_definition(plan.scene_id)
    actor_states: dict[str, dict[str, Any]] = {}

    for idx, aid in enumerate(plan.actors):
        if idx == 0:
            pos, rot = sit_on(plan.scene_id, "sofa", "left_seat") if any(
                b.action_intent == "sit" and aid in b.actors and b.beat_index == 0 for b in plan.beats
            ) else stand_beside(plan.scene_id, "sofa", "front")
        else:
            pos, rot = stand_beside(plan.scene_id, "door", "inside")
        asset = "actors.female_base" if aid in ("maya", "elena") else "actors.male_base"
        actor_states[aid] = {
            "id": aid,
            "asset": asset,
            "display_name": aid.capitalize(),
            "pos": pos,
            "rot": rot,
            "keyframes": [
                {
                    "time": 0.0,
                    "action": "idle",
                    "emotion": "thoughtful",
                    "transform": {"position": pos, "rotation": rot},
                }
            ],
            "action_tracks": [],
        }

    t = 0.0
    shots: list[dict[str, Any]] = []

    for beat in plan.beats:
        start_t = round(t, 3)
        end_t = round(t + beat.duration_s, 3)

        for aid in beat.actors:
            st = actor_states[aid]
            pos = list(st["pos"])
            rot = list(st["rot"])
            other = next((a for a in plan.actors if a != aid), None)
            tgt_id = beat.target_id if beat.target_id != aid else other

            if beat.action_intent == "sit" and tgt_id in scene_def.objects:
                pos, rot = sit_on(plan.scene_id, tgt_id, beat.target_point or "left_seat")
            elif beat.action_intent == "stand_up":
                pos, rot = stand_beside(plan.scene_id, "sofa", "front", face_object=False)
                if other:
                    rot = face_target(pos, actor_states[other]["pos"])
            elif beat.action_intent == "turn" and tgt_id:
                tgt_pos = (
                    actor_states[tgt_id]["pos"]
                    if tgt_id in actor_states
                    else resolve_interaction_point(plan.scene_id, tgt_id, beat.target_point or "front")
                )
                rot = face_target(pos, tgt_pos)
            elif beat.action_intent == "walk" and tgt_id:
                if tgt_id in actor_states:
                    pos, rot = move_toward(pos, actor_states[tgt_id]["pos"], keep_distance=0.85)
                elif tgt_id in scene_def.objects:
                    pt = resolve_interaction_point(plan.scene_id, tgt_id, beat.target_point or "front")
                    pos, rot = move_toward(pos, pt, keep_distance=0.15)
            elif beat.action_intent == "hug" and other:
                pos, rot = approach_for_contact(pos, actor_states[other]["pos"], contact_distance=0.38)
            elif beat.action_intent == "release_hug" and other:
                pos, rot = move_toward(pos, actor_states[other]["pos"], keep_distance=0.95)
                # Step slightly back from partner
                ox = actor_states[other]["pos"][0]
                sign = -1.0 if pos[0] <= ox else 1.0
                pos = [round(ox + sign * 0.65, 3), pos[1], pos[2]]
                rot = face_target(pos, actor_states[other]["pos"])

            st["pos"] = pos
            st["rot"] = rot

            kf: dict[str, Any] = {
                "time": end_t,
                "action": beat.action_intent,
                "emotion": beat.emotion,
                "transform": {"position": pos, "rotation": rot},
            }
            if tgt_id and (tgt_id in actor_states or tgt_id in scene_def.objects):
                kf["gaze"] = {"target": tgt_id, "weight": 0.95}
            if beat.action_intent in ("hug", "hold_hug") and other:
                kf["contacts"] = [{"effector": "both_hands", "target_id": other, "weight": 0.85}]
            elif beat.action_intent == "sit" and tgt_id in scene_def.objects:
                kf["contacts"] = [{"effector": "both_hands", "target_id": tgt_id, "weight": 0.4}]

            if kf["time"] > st["keyframes"][-1]["time"]:
                st["keyframes"].append(kf)

            st["action_tracks"].append(
                {
                    "clip": beat.action_intent,
                    "start": start_t,
                    "end": end_t,
                    "blend_in": min(0.25, beat.duration_s * 0.2),
                    "blend_out": min(0.25, beat.duration_s * 0.2),
                    "loop": beat.action_intent in ("idle", "walk", "hold_hug"),
                }
            )

        primary_id = beat.actors[0]
        secondary_id = next((a for a in plan.actors if a != primary_id), None)
        primary_pos = actor_states[primary_id]["pos"]
        secondary_pos = actor_states[secondary_id]["pos"] if secondary_id else None
        cam = direct_shot(
            beat.shot_intent,
            primary_pos,
            secondary_pos,
            scene_bounds=scene_def.bounds,
        )
        shots.append(
            {
                "id": f"shot-{beat.beat_index + 1:02d}-{beat.shot_intent}",
                "start": start_t,
                "end": end_t,
                "camera": cam,
            }
        )
        t = end_t

    film: dict[str, Any] = {
        "format": "avfs-film",
        "version": 1,
        "title": plan.title,
        "fps": plan.fps,
        "scenes": [
            {
                "id": plan.scene_id,
                "duration": max(1.0, round(t, 3)),
                "set": {"asset": scene_def.asset_key, "units": "meters", "origin": "room_center"},
                "props": scene_def.to_film_props(),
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


def plan_screenplay(
    screenplay_text: str,
    *,
    title: str = "Planned Scene",
    fps: int = 24,
    extractor: SemanticPlannerBackend | None = None,
) -> dict[str, Any]:
    """Convert natural-language screenplay text into a validated AVFS film JSON document."""
    backend = extractor or RuleBasedSemanticExtractor()
    story_plan = backend.extract_story_plan(screenplay_text, title=title, fps=fps)
    return compile_story_plan_to_film(story_plan)
