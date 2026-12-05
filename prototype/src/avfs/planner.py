"""Three-stage Screenplay-to-Performance Planner: StoryBeat IR -> PerformanceEvent -> Film JSON."""
from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from .actions import ACTION_LIBRARY
from .director import SHOT_TYPES, direct_shot, validate_shot_continuity
from .film import validate_film
from .performance import PerformanceEvent, plan_performance_events
from .scene_registry import SCENE_REGISTRY, get_scene_definition, resolve_interaction_point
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
    reaction_mode: str = "initiate"  # "initiate" | "accept" | "reject" | "evade"
    dialogue_speaker_id: str | None = None


@dataclass
class StoryPlan:
    """Structured narrative plan produced by a semantic extractor before performance planning."""

    title: str
    fps: int
    scene_id: str
    actors: list[str]
    beats: list[StoryBeat] = field(default_factory=list)
    planner_source: str = "rule_based"


class SemanticPlannerBackend(Protocol):
    """Interface for screenplay-to-StoryPlan extractors (rule-based or LLM)."""

    def extract_story_plan(self, screenplay_text: str, *, title: str, fps: int) -> StoryPlan: ...


def _classify_action(line: str) -> str:
    low = line.lower()
    if any(k in low for k in ("embrace", "hug", "拥抱", "抱住")):
        if any(k in low for k in ("hold", "stay", "lingers", "保持")):
            return "hold_hug"
        if any(k in low for k in ("release", "separate", "step back", "pull back", "分开", "松开")):
            return "release_hug"
        return "hug"
    if any(k in low for k in ("separate", "part", "step back", "pull back", "hesitates", "refuses", "分开", "后退", "拒绝")):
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


def _classify_reaction_mode(line: str) -> str:
    low = line.lower()
    if any(k in low for k in ("refuses", "reject", "pulls away", "steps back", "拒绝", "退缩")):
        return "reject"
    if any(k in low for k in ("evade", "avoids", "turns away", "躲避", "回避")):
        return "evade"
    if any(k in low for k in ("accept", "welcomes", "leans in", "接受")):
        return "accept"
    return "initiate"


def _classify_emotion(line: str, default: str = "thoughtful") -> str:
    low = line.lower()
    for label, keywords in (
        ("nervous", ("nervous", "hesitant", "tense", "anxious", "紧张", "犹豫")),
        ("sad", ("sad", "quietly", "lonely", "distant", "hurt", "低落", "沉默")),
        ("hopeful", ("hopeful", "relief", "softly", "softens", "期待", "欣慰")),
        ("warm", ("warm", "smile", "tender", "affection", "微笑", "温暖")),
        ("peaceful", ("peaceful", "calm", "gentle", "quiet", "平静", "安心")),
    ):
        if any(k in low for keywords in [keywords] for k in keywords):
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
    if len(actor_ids) >= 2:
        primary = actors[0] if actors else actor_ids[0]
        other = next((a for a in actor_ids if a != primary), None)
        return other, None
    return None, None


def _choose_shot_intent(beat_idx: int, action: str, reaction_mode: str, has_dialogue: bool) -> str:
    if beat_idx == 0:
        return "establishing"
    if reaction_mode in ("reject", "evade"):
        return "reaction"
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


def _extract_dialogue_speaker(line: str) -> tuple[str | None, str | None]:
    """Parse arbitrary screenplay dialogue cues, including Chinese names."""
    match = re.match(r"^\s*([\w\u3400-\u9fff· .'-]{1,32})\s*[:：]\s*(.+?)\s*$", line)
    if not match:
        return None, None
    name = match.group(1).strip().strip(".")
    if not name or name.upper() in {"INT", "EXT", "INT/EXT", "CUT TO", "FADE IN", "FADE OUT"}:
        return None, None
    if len(name.split()) > 4:
        return None, None
    return name, match.group(2).strip()


class RuleBasedSemanticExtractor:
    """Deterministic rule-based screenplay-to-StoryPlan extractor (offline fallback)."""

    def extract_story_plan(self, screenplay_text: str, *, title: str = "Planned Scene", fps: int = 24) -> StoryPlan:
        lines = [ln.strip() for ln in screenplay_text.splitlines() if ln.strip()]
        if not lines:
            raise ValueError("Screenplay text cannot be empty.")

        scene_id = "living_room_01"
        actors_found: list[str] = []
        speaker_by_line: dict[str, str] = {}
        for raw_line in lines:
            speaker, _dialogue_text = _extract_dialogue_speaker(raw_line)
            if speaker:
                actor_id = re.sub(r"\s+", "_", speaker.strip()).lower()
                if actor_id not in actors_found:
                    actors_found.append(actor_id)
                speaker_by_line[raw_line] = actor_id

        # Backwards-compatible fallback for older sample scripts without dialogue cues.
        if not actors_found:
            for name in ("Maya", "Liam", "Alex", "Elena"):
                if re.search(rf"\b{name}\b", screenplay_text, re.IGNORECASE):
                    actors_found.append(name.lower())
        if not actors_found:
            actors_found = ["actor_1", "actor_2"]

        beats: list[StoryBeat] = []
        prev_cause = "scene_start"
        relationship = "distant"
        beat_idx = 0

        for line in lines:
            if line.upper().startswith(("INT.", "EXT.")) and len(line) < 70:
                continue

            shot_override: str | None = None
            m_shot = re.search(r"\[shot:\s*([a-z_]+)\]", line, re.IGNORECASE)
            if m_shot and m_shot.group(1).lower() in SHOT_TYPES:
                shot_override = m_shot.group(1).lower()
                line = re.sub(r"\[shot:\s*[a-z_]+\]", "", line, flags=re.IGNORECASE).strip()

            dialogue: str | None = None
            dialogue_speaker_id = speaker_by_line.get(line)
            if dialogue_speaker_id:
                _speaker, dialogue = _extract_dialogue_speaker(line)
            else:
                m_dlg = re.search(r'"([^"]+)"', line)
                if m_dlg:
                    dialogue = m_dlg.group(1)

            action = "idle" if dialogue_speaker_id else _classify_action(line)
            reaction_mode = _classify_reaction_mode(line)
            emotion = _classify_emotion(line)
            mentioned = [aid for aid in actors_found if re.search(rf"\b{re.escape(aid)}\b", line, re.IGNORECASE)]
            if dialogue_speaker_id:
                mentioned = [dialogue_speaker_id] + [aid for aid in actors_found if aid != dialogue_speaker_id]
            elif not mentioned:
                mentioned = list(actors_found)
            elif reaction_mode in ("reject", "evade", "accept") and len(actors_found) >= 2 and len(mentioned) == 1:
                # Include the reacting partner so causal reaction event is generated
                other = next(a for a in actors_found if a != mentioned[0])
                mentioned.append(other)

            target_id, target_point = _classify_target(line, mentioned, actors_found)

            if action in ("hug", "hold_hug"):
                relationship = "intimate"
            elif action in ("walk", "turn", "look_at", "reach"):
                relationship = "reconnecting"

            dur = 3.0 if action in ("walk", "hold_hug") else (2.5 if action in ("hug", "sit", "stand_up", "release_hug") else 2.0)
            if dialogue:
                dur = max(dur, 2.5)

            shot_intent = shot_override or _choose_shot_intent(beat_idx, action, reaction_mode, dialogue is not None)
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
                    reaction_mode=reaction_mode,
                    dialogue_speaker_id=dialogue_speaker_id,
                )
            )
            prev_cause = f"after_{action}"
            beat_idx += 1

        if not beats:
            raise ValueError("No actionable story beats found in screenplay.")
        return StoryPlan(title=title, fps=fps, scene_id=scene_id, actors=actors_found, beats=beats, planner_source="rule_based")


def validate_llm_story_plan(raw: dict[str, Any], *, default_title: str, fps: int) -> StoryPlan:
    """Strictly validate an LLM-generated StoryPlan JSON payload before compilation."""
    if not isinstance(raw, dict):
        raise ValueError("LLM story plan must be a JSON object.")
    scene_id = raw.get("scene_id", "living_room_01")
    if scene_id not in SCENE_REGISTRY:
        raise ValueError(f"LLM story plan references unknown scene_id '{scene_id}'.")
    actors = raw.get("actors")
    if not isinstance(actors, list) or not actors or not all(isinstance(a, str) and a.strip() for a in actors):
        raise ValueError("LLM story plan 'actors' must be a non-empty list of strings.")
    raw_beats = raw.get("beats")
    if not isinstance(raw_beats, list) or not raw_beats:
        raise ValueError("LLM story plan 'beats' must be a non-empty list.")

    beats: list[StoryBeat] = []
    for idx, b in enumerate(raw_beats):
        if not isinstance(b, dict):
            raise ValueError(f"Beat {idx} must be an object.")
        action = b.get("action_intent", "idle")
        if action not in ACTION_LIBRARY:
            raise ValueError(f"Beat {idx}: unsupported action_intent '{action}'.")
        shot = b.get("shot_intent", "wide")
        if shot not in SHOT_TYPES:
            raise ValueError(f"Beat {idx}: unsupported shot_intent '{shot}'.")
        dur = float(b.get("duration_s", 2.0))
        if dur <= 0:
            raise ValueError(f"Beat {idx}: duration_s must be positive.")
        beat_actors = b.get("actors", actors)
        if not isinstance(beat_actors, list) or not all(a in actors for a in beat_actors):
            raise ValueError(f"Beat {idx}: actors must be a subset of top-level actors.")
        reaction = b.get("reaction_mode", "initiate")
        if reaction not in ("initiate", "accept", "reject", "evade"):
            raise ValueError(f"Beat {idx}: invalid reaction_mode '{reaction}'.")

        dialogue_speaker_id = b.get("dialogue_speaker_id")
        if dialogue_speaker_id is not None and dialogue_speaker_id not in actors:
            raise ValueError(f"Beat {idx}: dialogue_speaker_id must reference a declared actor.")

        beats.append(
            StoryBeat(
                beat_index=idx,
                scene_id=scene_id,
                actors=beat_actors,
                relationship=str(b.get("relationship", "neutral")),
                emotion=str(b.get("emotion", "thoughtful")),
                cause=str(b.get("cause", "narrative_progression")),
                action_intent=action,
                target_id=b.get("target_id"),
                target_point=b.get("target_point"),
                shot_intent=shot,
                duration_s=dur,
                dialogue=b.get("dialogue"),
                reaction_mode=reaction,
                dialogue_speaker_id=b.get("dialogue_speaker_id"),
            )
        )

    return StoryPlan(
        title=str(raw.get("title") or default_title),
        fps=fps,
        scene_id=scene_id,
        actors=actors,
        beats=beats,
        planner_source="llm",
    )


class LLMDirectorBackend:
    """Pluggable LLM AI Director that outputs a strictly validated StoryPlan IR.

    Supports any OpenAI-compatible chat completions endpoint via AVFS_LLM_API_KEY /
    AVFS_LLM_BASE_URL / AVFS_LLM_MODEL, or an injected `llm_client` callable.
    Falls back cleanly to RuleBasedSemanticExtractor when no LLM is configured.
    """

    def __init__(
        self,
        *,
        llm_client: Callable[[str], str] | None = None,
        fallback_to_rules: bool = True,
    ) -> None:
        self.llm_client = llm_client
        self.fallback_to_rules = fallback_to_rules

    def _call_openai_compatible(self, prompt: str) -> str:
        api_key = os.environ.get("AVFS_LLM_API_KEY")
        if not api_key:
            raise RuntimeError("AVFS_LLM_API_KEY is not set.")
        base_url = os.environ.get("AVFS_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model = os.environ.get("AVFS_LLM_MODEL", "gpt-4o-mini")
        body = json.dumps(
            {
                "model": model,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a 3D Film Director. Output ONLY valid JSON matching StoryPlan: "
                            "{title, scene_id:'living_room_01', actors:[...], beats:[{actors, relationship, "
                            "emotion, cause, action_intent, reaction_mode, target_id, dialogue_speaker_id, shot_intent, duration_s}]}. "
                            f"Allowed actions: {sorted(ACTION_LIBRARY.keys())}. Allowed shots: {list(SHOT_TYPES)}."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]

    def extract_story_plan(self, screenplay_text: str, *, title: str = "Planned Scene", fps: int = 24) -> StoryPlan:
        has_key = bool(os.environ.get("AVFS_LLM_API_KEY"))
        if self.llm_client is None and not has_key:
            if self.fallback_to_rules:
                return RuleBasedSemanticExtractor().extract_story_plan(screenplay_text, title=title, fps=fps)
            raise RuntimeError("No LLM client or AVFS_LLM_API_KEY configured.")

        raw_text = self.llm_client(screenplay_text) if self.llm_client is not None else self._call_openai_compatible(screenplay_text)
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"LLM returned invalid JSON: {exc}") from exc
        return validate_llm_story_plan(parsed, default_title=title, fps=fps)


def compile_story_plan_to_film(plan: StoryPlan) -> dict[str, Any]:
    """Compile StoryPlan -> PerformanceEvents -> validated AVFS film JSON."""
    scene_def = get_scene_definition(plan.scene_id)
    perf_events: list[PerformanceEvent] = plan_performance_events(plan.beats, plan.actors)

    actor_states: dict[str, dict[str, Any]] = {}
    for idx, aid in enumerate(plan.actors):
        if idx == 0:
            pos, rot = sit_on(plan.scene_id, "sofa", "left_seat") if any(
                e.action == "sit" and e.actor_id == aid and e.beat_index == 0 for e in perf_events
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

    # Group events by beat_index for shot generation
    events_by_beat: dict[int, list[PerformanceEvent]] = {}
    for ev in perf_events:
        events_by_beat.setdefault(ev.beat_index, []).append(ev)

    shots: list[dict[str, Any]] = []
    max_end = 1.0

    for beat in plan.beats:
        beat_events = events_by_beat.get(beat.beat_index, [])
        start_t = beat_events[0].start_time if beat_events else 0.0
        end_t = round(start_t + beat.duration_s, 3)
        max_end = max(max_end, end_t)

        for ev in beat_events:
            st = actor_states[ev.actor_id]
            pos = list(st["pos"])
            rot = list(st["rot"])
            other = next((a for a in plan.actors if a != ev.actor_id), None)
            tgt_id = ev.target if ev.target != ev.actor_id else other

            if ev.action == "sit" and tgt_id in scene_def.objects:
                pos, rot = sit_on(plan.scene_id, tgt_id, beat.target_point or "left_seat")
            elif ev.action == "stand_up":
                pos, rot = stand_beside(plan.scene_id, "sofa", "front", face_object=False)
                if other:
                    rot = face_target(pos, actor_states[other]["pos"])
            elif ev.action == "turn" and tgt_id:
                tgt_pos = (
                    actor_states[tgt_id]["pos"]
                    if tgt_id in actor_states
                    else resolve_interaction_point(plan.scene_id, tgt_id, beat.target_point or "front")
                )
                rot = face_target(pos, tgt_pos)
                if ev.reaction_type in ("reject", "evade"):
                    rot = [0.0, round((rot[1] + 140.0) % 360.0 - 180.0, 2), 0.0]
            elif ev.action == "walk" and tgt_id:
                if tgt_id in actor_states:
                    pos, rot = move_toward(pos, actor_states[tgt_id]["pos"], keep_distance=0.85)
                elif tgt_id in scene_def.objects:
                    pt = resolve_interaction_point(plan.scene_id, tgt_id, beat.target_point or "front")
                    pos, rot = move_toward(pos, pt, keep_distance=0.15)
            elif ev.action == "hug" and other:
                pos, rot = approach_for_contact(pos, actor_states[other]["pos"], contact_distance=0.38)
            elif ev.action == "release_hug" and other:
                ox = actor_states[other]["pos"][0]
                sign = -1.0 if pos[0] <= ox else 1.0
                pos = [round(ox + sign * 0.72, 3), pos[1], pos[2]]
                rot = face_target(pos, actor_states[other]["pos"])

            st["pos"] = pos
            st["rot"] = rot

            kf: dict[str, Any] = {
                "time": end_t,
                "action": ev.action,
                "emotion": ev.emotion,
                "transform": {"position": pos, "rotation": rot},
            }
            if tgt_id and (tgt_id in actor_states or tgt_id in scene_def.objects):
                kf["gaze"] = {"target": tgt_id, "weight": 0.95}
            if ev.action in ("hug", "hold_hug") and other:
                kf["contacts"] = [{"effector": "both_hands", "target_id": other, "weight": 0.85}]
            elif ev.action == "sit" and tgt_id in scene_def.objects:
                kf["contacts"] = [{"effector": "both_hands", "target_id": tgt_id, "weight": 0.4}]

            if kf["time"] > st["keyframes"][-1]["time"]:
                st["keyframes"].append(kf)

            st["action_tracks"].append(
                {
                    "clip": ev.action,
                    "start": start_t,
                    "end": end_t,
                    "blend_in": min(0.25, ev.duration * 0.2),
                    "blend_out": min(0.25, ev.duration * 0.2),
                    "loop": ev.action in ("idle", "walk", "hold_hug"),
                }
            )

        primary_id = beat.actors[0]
        secondary_id = next((a for a in plan.actors if a != primary_id), None)
        cam = direct_shot(
            beat.shot_intent,
            actor_states[primary_id]["pos"],
            actor_states[secondary_id]["pos"] if secondary_id else None,
            scene_bounds=scene_def.bounds,
        )
        shots.append(
            {
                "id": f"shot-{beat.beat_index + 1:02d}-{beat.shot_intent}",
                "start": start_t,
                "end": end_t,
                "camera": cam,
                "dialogue": beat.dialogue,
                "dialogue_speaker_id": beat.dialogue_speaker_id,
                "story_beat": beat.cause,
            }
        )

    continuity_issues = validate_shot_continuity(shots, scene_def.bounds)
    if continuity_issues:
        raise ValueError("Shot continuity validation failed: " + "; ".join(continuity_issues))

    film: dict[str, Any] = {
        "format": "avfs-film",
        "version": 1,
        "title": plan.title,
        "fps": plan.fps,
        "scenes": [
            {
                "id": plan.scene_id,
                "duration": max(1.0, round(max_end, 3)),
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
    backend = extractor or LLMDirectorBackend(fallback_to_rules=True)
    story_plan = backend.extract_story_plan(screenplay_text, title=title, fps=fps)
    return compile_story_plan_to_film(story_plan)


def bind_bibles_to_film(film: dict[str, Any], bible: Any) -> dict[str, Any]:
    """Bind Character, Environment, and Prop Bible assets, IDs, and marker colors into every shot."""
    from .timeline import evaluate_scene

    for scene in film.get("scenes", []):
        sid = scene["id"]
        env = bible.get_environment_by_id(sid) or (bible.environments[0] if bible.environments else None)
        env_refs = env.approved_reference_asset_ids() if env else []

        # Propagate system marker colors onto scene actors
        for actor in scene.get("actors", []):
            cprof = bible.get_character_by_id(actor["id"])
            if cprof is not None:
                actor["character_id"] = cprof.character_id
                actor["system_marker_color"] = cprof.system_marker_color

        for idx, shot in enumerate(scene.get("shots", []), start=1):
            t_mid = (float(shot.get("start", 0.0)) + float(shot.get("end", 0.0))) * 0.5
            ev = evaluate_scene(scene, t_mid, action_clips=film.get("action_clips"))
            ev_actors = {a["id"]: a for a in ev.get("actors", [])}

            char_bindings: list[dict[str, Any]] = []
            char_ids_in_shot: list[str] = []
            ref_asset_ids: list[str] = []
            for actor in scene.get("actors", []):
                aid = actor["id"]
                cprof = bible.get_character_by_id(aid)
                ev_act = ev_actors.get(aid, {})
                pos = list((ev_act.get("transform") or {}).get("position", [0.0, 0.0, 0.0]))
                rot = list((ev_act.get("transform") or {}).get("rotation", [0.0, 0.0, 0.0]))
                if cprof is not None:
                    c_refs = cprof.approved_reference_asset_ids()
                    ref_asset_ids.extend(c_refs)
                    char_ids_in_shot.append(cprof.character_id)
                    costume = bible.get_costume_for_character(cprof.character_id) if hasattr(bible, "get_costume_for_character") else None
                    char_bindings.append(
                        {
                            "character_id": cprof.character_id,
                            "character_version": getattr(cprof, "version", 1),
                            "costume_id": costume.costume_id if costume else f"COSTUME_FOR_{cprof.character_id}",
                            "costume_version": costume.version if costume else 1,
                            "actor_id": aid,
                            "name": cprof.name,
                            "system_marker_color": cprof.system_marker_color,
                            "reference_asset_ids": c_refs,
                            "outfit_version": cprof.current_outfit_state,
                            "outfit_description": costume.outfit if costume else cprof.costume_variants.get(cprof.current_outfit_state, cprof.outfit),
                            "action": shot.get("story_beat") or shot.get("description") or "scene_action",
                            "emotion_intent": (ev_act.get("expression") or {}).get("emotion", "thoughtful"),
                            "position": pos,
                            "orientation": rot,
                            "spatial_relation": f"in {env.name if env else sid}",
                        }
                    )

            ref_asset_ids.extend(env_refs)
            prop_bindings: list[dict[str, Any]] = []
            for prop in getattr(bible, "props", []):
                if env and prop.environment_id != env.environment_id:
                    continue
                p_ref = prop.reference_image.asset_id if prop.reference_image.asset_id else None
                if p_ref:
                    ref_asset_ids.append(p_ref)
                latest_state = prop.state_history[-1] if prop.state_history else {"state": "placed_in_scene", "location": prop.object_id}
                prop_bindings.append(
                    {
                        "prop_id": prop.prop_id,
                        "prop_version": getattr(prop, "version", 1),
                        "object_id": prop.object_id,
                        "name": prop.name,
                        "reference_asset_id": p_ref,
                        "state": latest_state.get("state", "placed_in_scene"),
                        "location": latest_state.get("location", prop.object_id),
                    }
                )

            dur = round(max(0.0, float(shot.get("end", 0.0)) - float(shot.get("start", 0.0))), 3)
            cam = shot.get("camera") or {}
            shot["characters"] = [b["actor_id"] for b in char_bindings]
            shot["character_bindings"] = char_bindings
            shot["environment"] = env.environment_id if env else sid
            shot["environment_binding"] = {
                "environment_id": env.environment_id if env else sid,
                "environment_version": getattr(env, "version", 1) if env else 1,
                "scene_id": sid,
                "name": env.name if env else sid,
                "reference_asset_ids": env_refs,
                "camera_direction": f"pos={cam.get('position')} -> target={cam.get('target')}",
                "furniture_and_prop_positions": env.furniture_positions if env else {},
                "lighting_and_time": env.lighting_and_sources if env else "",
                "environment_state": env.time_and_weather if env else "",
            }
            spatial_obj = bible.get_spatial_by_env(env.environment_id) if env and hasattr(bible, "get_spatial_by_env") else None
            style_obj = bible.visual_styles[0] if getattr(bible, "visual_styles", None) else None
            shot["spatial_binding"] = {
                "spatial_id": spatial_obj.spatial_id if spatial_obj else None,
                "spatial_version": spatial_obj.version if spatial_obj else 1,
            }
            shot["visual_style_binding"] = {
                "style_id": style_obj.style_id if style_obj else None,
                "style_version": style_obj.version if style_obj else 1,
            }
            shot["prop_bindings"] = prop_bindings
            shot["input_references"] = list(dict.fromkeys(ref_asset_ids))
            from .bible import build_asset_manifest
            shot["asset_manifest"] = build_asset_manifest(
                project_id=getattr(bible, "project_id", ""),
                shot_id=shot["id"],
                shot=shot,
                bible=bible,
                provider_id="storyboard_planner",
                model_id="avfs_planner",
            )
            char_desc = "; ".join(f"{b['name']}({b['outfit_description']})" for b in char_bindings)
            shot["shot_spec"] = {
                "shot_number": idx,
                "duration": dur,
                "shot_size": shot.get("id", "").split("-")[-1] if "-" in str(shot.get("id", "")) else "medium",
                "camera_position": cam.get("position", [0.0, 1.6, -3.5]),
                "camera_angle": f"lens={cam.get('lens_mm', 35.0)}mm",
                "action": shot.get("description") or shot.get("story_beat") or "",
                "character_relationship": " / ".join(char_ids_in_shot),
                "narrative_purpose": shot.get("story_beat") or f"Shot {idx}",
                "composition": f"{env.name if env else sid}, {len(char_bindings)} characters",
                "video_prompt": f"[{env.name if env else sid}] {char_desc}. {shot.get('description') or ''}".strip(),
            }
    return film


def plan_storyboard_with_bibles(
    screenplay_text: str,
    *,
    bible: Any,
    allow_skip_review: bool = False,
    title: str = "Planned Scene",
    fps: int = 24,
    extractor: SemanticPlannerBackend | None = None,
) -> dict[str, Any]:
    """Enforce Character & Environment Bible gate before formal storyboard generation."""
    from .bible import check_bible_readiness

    if bible is None or not getattr(bible, "characters", None) or not getattr(bible, "environments", None):
        raise ValueError(
            "Cannot generate formal storyboard: Character Bible and Environment Bible must be created first."
        )
    readiness = check_bible_readiness(bible)
    if not allow_skip_review and not readiness["ready_for_storyboard"]:
        missing = ", ".join(readiness["missing"])
        raise ValueError(
            f"Bible assets are incomplete ({missing}). Generate references or pass allow_skip_review=True for draft mode."
        )
    film = plan_screenplay(screenplay_text, title=title, fps=fps, extractor=extractor)
    return bind_bibles_to_film(film, bible)
