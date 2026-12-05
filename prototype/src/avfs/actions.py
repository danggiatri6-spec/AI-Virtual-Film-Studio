"""Reusable procedural action clip library and quaternion pose blending."""
from __future__ import annotations

import math
from typing import Any


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_vec3(a: list[float], b: list[float], t: float) -> list[float]:
    return [_lerp(x, y, t) for x, y in zip(a, b)]


def _sample_bone_keyframes(
    keyframes: list[tuple[float, dict[str, dict[str, list[float]]]]],
    phase: float,
) -> dict[str, dict[str, list[float]]]:
    """Interpolate a clip's normalized-phase (0..1) bone keyframes."""
    phase = max(0.0, min(1.0, phase))
    if not keyframes:
        return {}
    if phase <= keyframes[0][0]:
        return {b: {k: list(v) for k, v in tr.items()} for b, tr in keyframes[0][1].items()}
    if phase >= keyframes[-1][0]:
        return {b: {k: list(v) for k, v in tr.items()} for b, tr in keyframes[-1][1].items()}

    left = keyframes[0]
    right = keyframes[-1]
    for k0, k1 in zip(keyframes, keyframes[1:]):
        if k0[0] <= phase <= k1[0]:
            left, right = k0, k1
            break

    span = max(1e-6, right[0] - left[0])
    alpha = (phase - left[0]) / span
    all_bones = set(left[1].keys()) | set(right[1].keys())
    out: dict[str, dict[str, list[float]]] = {}
    for bone in all_bones:
        l_tr = left[1].get(bone, {})
        r_tr = right[1].get(bone, {})
        bone_out: dict[str, list[float]] = {}
        if "rotation" in l_tr or "rotation" in r_tr:
            lr = l_tr.get("rotation", [0.0, 0.0, 0.0])
            rr = r_tr.get("rotation", [0.0, 0.0, 0.0])
            bone_out["rotation"] = _lerp_vec3(lr, rr, alpha)
        if "position" in l_tr or "position" in r_tr:
            lp = l_tr.get("position", [0.0, 0.0, 0.0])
            rp = r_tr.get("position", [0.0, 0.0, 0.0])
            bone_out["position"] = _lerp_vec3(lp, rp, alpha)
        out[bone] = bone_out
    return out


# Canonical bone names for the AVFS humanoid rig
HUMANOID_BONES: tuple[str, ...] = (
    "pelvis",
    "spine",
    "chest",
    "neck",
    "head",
    "shoulder_l",
    "upper_arm_l",
    "forearm_l",
    "hand_l",
    "shoulder_r",
    "upper_arm_r",
    "forearm_r",
    "hand_r",
    "thigh_l",
    "shin_l",
    "foot_l",
    "thigh_r",
    "shin_r",
    "foot_r",
)


# Natural resting arms-down offsets (upper arms slightly out from torso)
_RELAXED_ARMS = {
    "upper_arm_l": {"rotation": [4.0, 0.0, -8.0]},
    "forearm_l": {"rotation": [12.0, 0.0, 0.0]},
    "upper_arm_r": {"rotation": [4.0, 0.0, 8.0]},
    "forearm_r": {"rotation": [12.0, 0.0, 0.0]},
}


ACTION_LIBRARY: dict[str, dict[str, Any]] = {
    "idle": {
        "duration": 2.4,
        "loop": True,
        "description": "Natural standing idle with subtle breathing and weight shift.",
    },
    "walk": {
        "duration": 1.0,
        "loop": True,
        "description": "Bipedal walk cycle with opposing arm/leg swing and pelvis bob.",
    },
    "turn": {
        "duration": 1.0,
        "loop": False,
        "description": "Upper-body lead turn with slight step weight shift.",
    },
    "look_at": {
        "duration": 1.0,
        "loop": False,
        "description": "Attentive head/neck engagement posture.",
    },
    "sit": {
        "duration": 1.2,
        "loop": False,
        "description": "Lower pelvis and bend hips/knees into seated posture.",
    },
    "seated": {
        "duration": 1.0,
        "loop": True,
        "description": "Static seated posture on sofa or chair.",
    },
    "stand_up": {
        "duration": 1.2,
        "loop": False,
        "description": "Rise from seated posture back to standing.",
    },
    "reach": {
        "duration": 1.0,
        "loop": False,
        "description": "Extend arms forward toward a target with slight torso lean.",
    },
    "hug": {
        "duration": 1.4,
        "loop": False,
        "description": "Open arms and wrap into an embrace with forward lean and head tilt.",
    },
    "hold_hug": {
        "duration": 2.0,
        "loop": True,
        "description": "Sustained embrace with gentle breathing sway.",
    },
    "release_hug": {
        "duration": 1.2,
        "loop": False,
        "description": "Unwrap arms and return smoothly to relaxed standing.",
    },
}


def evaluate_action_clip(clip_id: str, phase: float) -> dict[str, dict[str, list[float]]]:
    """Evaluate a named reusable action clip at normalized phase in [0, 1]."""
    p = max(0.0, min(1.0, float(phase)))
    two_pi = 2.0 * math.pi

    if clip_id == "idle":
        breath = math.sin(p * two_pi)
        sway = math.sin(p * two_pi * 0.5)
        return {
            "pelvis": {"position": [0.0, 0.008 * breath, 0.0], "rotation": [0.0, 1.5 * sway, 0.0]},
            "spine": {"rotation": [1.5 * breath, 0.0, 0.0]},
            "chest": {"rotation": [-1.5 * breath, 0.0, 0.0]},
            "head": {"rotation": [1.0 * breath, 2.0 * sway, 0.0]},
            **_RELAXED_ARMS,
        }

    if clip_id == "walk":
        s = math.sin(p * two_pi)
        c = math.cos(p * two_pi)
        bob = abs(math.sin(p * two_pi)) * 0.035
        return {
            "pelvis": {"position": [0.0, bob, 0.0], "rotation": [3.0, -5.0 * s, 2.0 * c]},
            "spine": {"rotation": [4.0, 4.0 * s, 0.0]},
            "chest": {"rotation": [2.0, 6.0 * s, 0.0]},
            "head": {"rotation": [-3.0, -4.0 * s, 0.0]},
            "thigh_l": {"rotation": [32.0 * s, 0.0, 0.0]},
            "shin_l": {"rotation": [max(0.0, -38.0 * c + 12.0), 0.0, 0.0]},
            "foot_l": {"rotation": [-12.0 * s, 0.0, 0.0]},
            "thigh_r": {"rotation": [-32.0 * s, 0.0, 0.0]},
            "shin_r": {"rotation": [max(0.0, 38.0 * c + 12.0), 0.0, 0.0]},
            "foot_r": {"rotation": [12.0 * s, 0.0, 0.0]},
            "upper_arm_l": {"rotation": [-24.0 * s, 0.0, -8.0]},
            "forearm_l": {"rotation": [22.0 + 10.0 * max(0.0, -s), 0.0, 0.0]},
            "upper_arm_r": {"rotation": [24.0 * s, 0.0, 8.0]},
            "forearm_r": {"rotation": [22.0 + 10.0 * max(0.0, s), 0.0, 0.0]},
        }

    if clip_id == "turn":
        bell = math.sin(p * math.pi)
        return {
            "pelvis": {"position": [0.0, 0.015 * bell, 0.0], "rotation": [0.0, 8.0 * bell, 0.0]},
            "chest": {"rotation": [2.0 * bell, 14.0 * bell, 0.0]},
            "head": {"rotation": [0.0, 18.0 * bell, 0.0]},
            "thigh_l": {"rotation": [12.0 * bell, 0.0, 0.0]},
            "shin_l": {"rotation": [18.0 * bell, 0.0, 0.0]},
            **_RELAXED_ARMS,
        }

    if clip_id == "look_at":
        ease = math.sin(p * math.pi * 0.5)
        return {
            "spine": {"rotation": [2.0 * ease, 0.0, 0.0]},
            "neck": {"rotation": [2.0 * ease, 0.0, 0.0]},
            "head": {"rotation": [-2.0 * ease, 0.0, 0.0]},
            **_RELAXED_ARMS,
        }

    if clip_id == "sit":
        return _sample_bone_keyframes(
            [
                (0.0, {**_RELAXED_ARMS, "pelvis": {"position": [0.0, 0.0, 0.0]}}),
                (
                    1.0,
                    {
                        "pelvis": {"position": [0.0, -0.42, -0.05], "rotation": [-6.0, 0.0, 0.0]},
                        "spine": {"rotation": [8.0, 0.0, 0.0]},
                        "thigh_l": {"rotation": [84.0, 0.0, -4.0]},
                        "shin_l": {"rotation": [-84.0, 0.0, 0.0]},
                        "thigh_r": {"rotation": [84.0, 0.0, 4.0]},
                        "shin_r": {"rotation": [-84.0, 0.0, 0.0]},
                        "upper_arm_l": {"rotation": [26.0, 0.0, -10.0]},
                        "forearm_l": {"rotation": [48.0, 0.0, 0.0]},
                        "upper_arm_r": {"rotation": [26.0, 0.0, 10.0]},
                        "forearm_r": {"rotation": [48.0, 0.0, 0.0]},
                    },
                ),
            ],
            p,
        )

    if clip_id == "seated":
        return evaluate_action_clip("sit", 1.0)

    if clip_id == "stand_up":
        return evaluate_action_clip("sit", 1.0 - p)

    if clip_id == "reach":
        return _sample_bone_keyframes(
            [
                (0.0, {**_RELAXED_ARMS}),
                (
                    1.0,
                    {
                        "spine": {"rotation": [8.0, 0.0, 0.0]},
                        "chest": {"rotation": [8.0, 0.0, 0.0]},
                        "shoulder_l": {"rotation": [0.0, 12.0, 0.0]},
                        "upper_arm_l": {"rotation": [68.0, -10.0, -8.0]},
                        "forearm_l": {"rotation": [24.0, 0.0, 0.0]},
                        "shoulder_r": {"rotation": [0.0, -12.0, 0.0]},
                        "upper_arm_r": {"rotation": [68.0, 10.0, 8.0]},
                        "forearm_r": {"rotation": [24.0, 0.0, 0.0]},
                    },
                ),
            ],
            p,
        )

    if clip_id == "hug":
        return _sample_bone_keyframes(
            [
                (0.0, {**_RELAXED_ARMS}),
                (
                    0.4,
                    {
                        "spine": {"rotation": [6.0, 0.0, 0.0]},
                        "chest": {"rotation": [6.0, 0.0, 0.0]},
                        "upper_arm_l": {"rotation": [55.0, 0.0, -48.0]},
                        "forearm_l": {"rotation": [28.0, 0.0, 0.0]},
                        "upper_arm_r": {"rotation": [55.0, 0.0, 48.0]},
                        "forearm_r": {"rotation": [28.0, 0.0, 0.0]},
                    },
                ),
                (
                    1.0,
                    {
                        "pelvis": {"position": [0.0, -0.02, 0.0], "rotation": [4.0, 0.0, 0.0]},
                        "spine": {"rotation": [10.0, 0.0, 0.0]},
                        "chest": {"rotation": [8.0, 0.0, 0.0]},
                        "neck": {"rotation": [4.0, -12.0, -6.0]},
                        "head": {"rotation": [4.0, -14.0, -8.0]},
                        "shoulder_l": {"rotation": [0.0, 18.0, 0.0]},
                        "upper_arm_l": {"rotation": [76.0, -34.0, -16.0]},
                        "forearm_l": {"rotation": [78.0, 0.0, 26.0]},
                        "hand_l": {"rotation": [10.0, 0.0, 0.0]},
                        "shoulder_r": {"rotation": [0.0, -18.0, 0.0]},
                        "upper_arm_r": {"rotation": [72.0, 34.0, 16.0]},
                        "forearm_r": {"rotation": [76.0, 0.0, -26.0]},
                        "hand_r": {"rotation": [10.0, 0.0, 0.0]},
                    },
                ),
            ],
            p,
        )

    if clip_id == "hold_hug":
        sway = math.sin(p * two_pi)
        breath = math.cos(p * two_pi)
        return {
            "pelvis": {"position": [0.0, -0.02 + 0.005 * breath, 0.0], "rotation": [4.0, 2.0 * sway, 1.5 * sway]},
            "spine": {"rotation": [10.0 + 1.5 * breath, 0.0, 0.0]},
            "chest": {"rotation": [8.0 + 1.5 * breath, 0.0, 0.0]},
            "neck": {"rotation": [4.0, -12.0, -6.0]},
            "head": {"rotation": [4.0, -14.0 + 2.0 * sway, -8.0]},
            "shoulder_l": {"rotation": [0.0, 18.0, 0.0]},
            "upper_arm_l": {"rotation": [76.0, -34.0, -16.0]},
            "forearm_l": {"rotation": [78.0, 0.0, 26.0]},
            "hand_l": {"rotation": [10.0, 0.0, 0.0]},
            "shoulder_r": {"rotation": [0.0, -18.0, 0.0]},
            "upper_arm_r": {"rotation": [72.0, 34.0, 16.0]},
            "forearm_r": {"rotation": [76.0, 0.0, -26.0]},
            "hand_r": {"rotation": [10.0, 0.0, 0.0]},
        }

    if clip_id == "release_hug":
        return evaluate_action_clip("hug", 1.0 - p)

    # Unknown clip fallback: neutral relaxed idle
    return dict(_RELAXED_ARMS)
