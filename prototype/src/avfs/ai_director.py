"""AI Director & Shot Production Decision engine for AVFS (MVP-12.2)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .actions import ACTION_LIBRARY
from .render.blender import find_blender
from .shot_ir import ShotIR
from .video_gen import PROVIDER_CAPABILITY_KEYS

PRODUCTION_MODES: tuple[str, ...] = (
    "blender",
    "ai_video",
    "hybrid",
    "external_import",
    "manual_review",
)


@dataclass
class CapabilityProfile:
    """Explicit runtime capabilities; unknown capabilities are never assumed supported."""

    blender_available: bool = False
    software_fallback_available: bool = True
    supported_actions: tuple[str, ...] = field(default_factory=lambda: tuple(sorted(ACTION_LIBRARY.keys())))
    facial_rig_supported: bool = False
    ai_video_provider_available: bool = True
    ai_video_provider_is_mock: bool = True
    provider_capabilities: dict[str, str] = field(
        default_factory=lambda: {k: "unknown" for k in PROVIDER_CAPABILITY_KEYS}
    )

    @classmethod
    def detect(
        cls,
        *,
        ai_video_available: bool = True,
        ai_video_is_mock: bool = True,
        provider_capabilities: dict[str, str] | None = None,
    ) -> CapabilityProfile:
        default_caps = {
            "image_reference": "supported",
            "multiple_references": "unsupported",
            "character_reference": "unknown",
            "first_frame": "supported",
            "last_frame": "unsupported",
            "video_reference": "unsupported",
            "negative_prompt": "unsupported",
            "seed": "supported",
            "duration_control": "supported",
            "resolution_control": "supported",
            "aspect_ratio": "supported",
            "reference_strength": "unknown",
        }
        return cls(
            blender_available=find_blender() is not None,
            software_fallback_available=True,
            supported_actions=tuple(sorted(ACTION_LIBRARY.keys())),
            facial_rig_supported=False,
            ai_video_provider_available=ai_video_available,
            ai_video_provider_is_mock=ai_video_is_mock,
            provider_capabilities=dict(provider_capabilities or default_caps),
        )

    def available_set(self) -> set[str]:
        caps: set[str] = {"shot_blocking", "camera_framing", "continuity_lock", "external_import"}
        if self.blender_available or self.software_fallback_available:
            caps.add("deterministic_3d_render")
            for act in self.supported_actions:
                caps.add(f"action:{act}")
        if self.facial_rig_supported:
            caps.add("facial_lip_sync")
        if self.ai_video_provider_available:
            caps.add("ai_video_generation")
            for k, state in self.provider_capabilities.items():
                if state == "supported":
                    caps.add(f"provider_cap:{k}")
        return caps


@dataclass
class ShotProductionDecision:
    """Structured AI Director production decision for a single shot."""

    shot_id: str
    scene_id: str
    dimensions: dict[str, dict[str, str]]
    selected_mode: str
    decision_reason: str
    required_capabilities: list[str]
    available_capabilities: list[str]
    unsupported_capabilities: list[str]
    degraded_constraints: list[str]
    fallback_plan: str
    confidence: float
    user_override: str | None = None
    requires_confirmation: bool = False
    confirmed: bool = False


@dataclass
class ProductionPlan:
    """Project-level production plan containing decisions for all shots."""

    project_id: str
    revision: int
    decisions: list[ShotProductionDecision]
    created_at: str = ""
    updated_at: str = ""
    planner_source: str = "rule_based"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _detect_required_capabilities(shot: dict[str, Any], shot_ir: ShotIR) -> tuple[list[str], str | None]:
    text = " ".join(
        str(x or "")
        for x in (
            shot.get("description"),
            shot.get("story_beat"),
            shot.get("camera_description"),
            shot.get("visual_style"),
            shot.get("action_intent"),
        )
    ).lower()

    reqs: list[str] = ["shot_blocking", "camera_framing"]
    if shot_ir.continuity_in or shot_ir.continuity_out:
        reqs.append("continuity_lock")

    if any(k in text for k in ("cry", "weep", "lip", "micro-expression", "tears", "哭", "泪", "口型", "微表情")):
        reqs.append("facial_lip_sync")

    if any(k in text for k in ("crowd", "explosion", "fire", "ocean", "storm", "群演", "爆炸", "火焰", "暴雨", "特效")):
        reqs.append("complex_vfx_or_crowd")

    action_hint = shot.get("action_intent")
    if isinstance(action_hint, str) and action_hint.strip():
        reqs.append(f"action:{action_hint.strip()}")

    if "unknown_capability:" in text:
        for tok in text.split():
            if tok.startswith("unknown_capability:"):
                reqs.append(tok)

    if len(shot_ir.input_references) > 1:
        reqs.append("provider_cap:multiple_references")
    elif len(shot_ir.input_references) == 1:
        reqs.append("provider_cap:character_reference")
    if shot.get("last_frame"):
        reqs.append("provider_cap:last_frame")
    if shot.get("negative_prompt"):
        reqs.append("provider_cap:negative_prompt")
    if shot.get("video_reference"):
        reqs.append("provider_cap:video_reference")

    if shot_ir.media_asset:
        reqs.append("external_import")
        return sorted(set(reqs)), "external_import"

    return sorted(set(reqs)), None


def evaluate_shot(
    scene_id: str,
    shot: dict[str, Any],
    *,
    scene_duration: float = 0.0,
    capabilities: CapabilityProfile | None = None,
    user_override: str | None = None,
) -> ShotProductionDecision:
    """Evaluate a single shot across 8 dimensions and produce a conservative ShotProductionDecision."""
    caps = capabilities or CapabilityProfile.detect()
    avail = caps.available_set()
    shot_ir = ShotIR.from_shot(scene_id, shot, default_duration=scene_duration)
    reqs, pre_asset_mode = _detect_required_capabilities(shot, shot_ir)
    unsupported = [r for r in reqs if r not in avail]

    has_facial = "facial_lip_sync" in reqs
    has_vfx = "complex_vfx_or_crowd" in reqs
    has_unknown = any(u not in ("facial_lip_sync", "complex_vfx_or_crowd") for u in unsupported)
    has_continuity = "continuity_lock" in reqs or len(shot_ir.characters) >= 2

    spatial_level = "high" if (len(shot_ir.characters) >= 2 or has_continuity) else "medium"
    body_level = "medium" if any(r.startswith("action:") for r in reqs) else "low"
    facial_level = "high" if has_facial else "low"
    visual_level = "high" if has_vfx else ("medium" if shot_ir.visual_style else "low")
    cont_level = "high" if has_continuity else "medium"

    dimensions: dict[str, dict[str, str]] = {
        "spatial_precision": {
            "level": spatial_level,
            "reason": "Multi-character blocking or continuity lock requires deterministic spatial coordinates."
            if spatial_level == "high"
            else "Standard single-subject framing.",
        },
        "body_action_complexity": {
            "level": body_level,
            "reason": "Uses procedural 19-bone skeletal action clips." if body_level != "low" else "Minimal body motion.",
        },
        "facial_performance_complexity": {
            "level": facial_level,
            "reason": "Requests detailed facial expression/lip-sync beyond stylized head orientation."
            if has_facial
            else "Stylized head/eye orientation is sufficient.",
        },
        "visual_complexity": {
            "level": visual_level,
            "reason": "Requests crowd/VFX/weather beyond procedural 3D set." if has_vfx else "Standard 3D studio scene.",
        },
        "continuity_requirement": {
            "level": cont_level,
            "reason": "Cross-shot spatial and character continuity required." if cont_level == "high" else "Standard scene continuity.",
        },
        "avatar_capability": {
            "level": "medium" if not has_facial else "limited",
            "reason": "19-bone rig + stylized orientation available; no lip-sync facial blendshapes.",
        },
        "provider_capability": {
            "level": "available_mock" if (caps.ai_video_provider_available and caps.ai_video_provider_is_mock) else (
                "available" if caps.ai_video_provider_available else "unavailable"
            ),
            "reason": "AI Video provider adapter ready." if caps.ai_video_provider_available else "No AI Video provider configured.",
        },
        "estimated_retry_cost": {
            "level": "low" if not (has_vfx or has_facial) else "medium",
            "reason": "Local deterministic render has zero API cost; generative pass incurs provider retry cost.",
        },
    }

    degraded: list[str] = []
    requires_confirm = False
    fallback_plan = "Use deterministic 3D preview/render with stylized character orientation."

    if user_override is not None:
        if user_override not in PRODUCTION_MODES:
            raise ValueError(f"Unsupported user_override '{user_override}'. Expected one of {PRODUCTION_MODES}.")
        selected = user_override
        reason = f"User explicitly overrode production mode to '{user_override}'."
        if unsupported:
            degraded.append(f"Unsupported capabilities present: {', '.join(unsupported)}")
    elif pre_asset_mode == "external_import":
        selected = "external_import"
        reason = f"Shot already references imported media asset '{shot_ir.media_asset}'."
    elif has_unknown:
        selected = "manual_review"
        requires_confirm = True
        reason = f"Unknown or unsupported capabilities detected: {', '.join(unsupported)}."
        degraded.append("Cannot auto-dispatch unknown capabilities.")
        fallback_plan = "Review shot requirements manually or override to 'blender' / 'external_import'."
    elif has_facial or has_vfx:
        if caps.ai_video_provider_available:
            if spatial_level == "high" or cont_level == "high":
                selected = "hybrid"
                requires_confirm = True
                reason = "High spatial continuity + complex facial/VFX request; hybrid 3D blocking + AI Video recommended."
                degraded.append("Stylized 3D pass lacks facial blendshapes; generative pass handles visual detail.")
                fallback_plan = "Fall back to deterministic Blender pass without facial close-up."
            else:
                selected = "ai_video"
                reason = "Complex visual/facial shot routed to AI Video provider."
                fallback_plan = "Fall back to deterministic Blender wide shot if provider fails."
        else:
            selected = "manual_review"
            requires_confirm = True
            reason = "Shot requires facial/VFX capabilities unavailable locally and no AI Video provider is configured."
            degraded.append(f"Missing capabilities: {', '.join(unsupported)}")
            fallback_plan = "Confirm degraded deterministic Blender pass or import external clip."
    else:
        selected = "blender"
        reason = "Shot fits deterministic 3D character rig, spatial blocking, and camera framing."
        if not caps.blender_available:
            degraded.append("Blender executable not detected; software deterministic fallback will be used.")

    confidence = 0.92 if not unsupported and selected == "blender" else (0.75 if selected in ("hybrid", "ai_video", "external_import") else 0.45)

    return ShotProductionDecision(
        shot_id=shot_ir.shot_id,
        scene_id=scene_id,
        dimensions=dimensions,
        selected_mode=selected,
        decision_reason=reason,
        required_capabilities=reqs,
        available_capabilities=sorted(avail),
        unsupported_capabilities=unsupported,
        degraded_constraints=degraded,
        fallback_plan=fallback_plan,
        confidence=confidence,
        user_override=user_override,
        requires_confirmation=requires_confirm,
        confirmed=not requires_confirm,
    )


def plan_production(
    project_id: str,
    film: dict[str, Any],
    *,
    revision: int = 1,
    capabilities: CapabilityProfile | None = None,
    overrides: dict[str, str] | None = None,
) -> ProductionPlan:
    """Analyze all shots in an AVFS film document and build a ProductionPlan."""
    caps = capabilities or CapabilityProfile.detect()
    ovr = overrides or {}
    decisions: list[ShotProductionDecision] = []
    for scene in film.get("scenes", []):
        sid = scene["id"]
        dur = float(scene.get("duration", 0.0))
        for shot in scene.get("shots", []):
            decisions.append(
                evaluate_shot(
                    sid,
                    shot,
                    scene_duration=dur,
                    capabilities=caps,
                    user_override=ovr.get(shot["id"]),
                )
            )
    now = _utc_now()
    return ProductionPlan(
        project_id=project_id,
        revision=revision,
        decisions=decisions,
        created_at=now,
        updated_at=now,
        planner_source="rule_based",
    )


def production_plan_to_dict(plan: ProductionPlan) -> dict[str, Any]:
    return asdict(plan)


def recommend_keyframe_layout(
    shot: dict[str, Any],
    decision: ShotProductionDecision,
    *,
    user_count_override: int | None = None,
) -> dict[str, Any]:
    """Recommend keyframe count and sampling strategy based on shot action complexity."""
    body_level = decision.dimensions.get("body_action_complexity", {}).get("level", "low")
    cont_level = decision.dimensions.get("continuity_requirement", {}).get("level", "medium")
    desc = str(shot.get("description") or "").lower()
    has_transition = any(
        k in desc for k in ("stand", "turn", "walk", "embrace", "hug", "sit", "站", "转身", "走", "拥抱", "坐")
    )

    if user_count_override is not None:
        count = max(2, min(16, int(user_count_override)))
        strategy = "action_dense" if has_transition else "uniform"
        reason = f"用户手动指定关键帧数量为 {count} 张。"
    elif has_transition or (body_level == "medium" and cont_level == "high"):
        count = 9
        strategy = "action_dense"
        reason = "包含动作转折、转身或人物交互，建议 9 张关键帧并在转折前后加密采样。"
    elif body_level == "medium":
        count = 6
        strategy = "uniform"
        reason = "普通动作镜头，建议 6 张关键帧。"
    else:
        count = 3
        strategy = "uniform"
        reason = "简单静态或微动镜头，建议 3 张关键帧。"

    return {
        "shot_id": decision.shot_id,
        "recommended_count": count,
        "recommended_strategy": strategy,
        "reason": reason,
        "user_overridden": user_count_override is not None,
    }
