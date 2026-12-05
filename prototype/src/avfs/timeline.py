"""Deterministic timeline evaluation with quaternion SLERP and performance tracks."""
from __future__ import annotations

import math
from typing import Any

_DEFAULTS = {
    "position": [0.0, 0.0, 0.0],
    "rotation": [0.0, 0.0, 0.0],
    "scale": [1.0, 1.0, 1.0],
}


def euler_deg_to_quat(rot_deg: list[float] | tuple[float, float, float]) -> list[float]:
    """Convert XYZ Euler angles in degrees to a normalized [w, x, y, z] quaternion."""
    rx, ry, rz = (math.radians(float(a)) * 0.5 for a in rot_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    # Extrinsic XYZ (equivalent to intrinsic ZYX): q = qz * qy * qx
    w = cx * cy * cz + sx * sy * sz
    x = sx * cy * cz - cx * sy * sz
    y = cx * sy * cz + sx * cy * sz
    z = cx * cy * sz - sx * sy * cz
    return _normalize_quat([w, x, y, z])


def quat_to_euler_deg(q: list[float] | tuple[float, float, float, float]) -> list[float]:
    """Convert a [w, x, y, z] quaternion to XYZ Euler angles in degrees."""
    w, x, y, z = _normalize_quat(list(q))

    sinr_cosp = 2.0 * (w * x + y * z)
    cosr_cosp = 1.0 - 2.0 * (x * x + y * y)
    rx = math.atan2(sinr_cosp, cosr_cosp)

    sinp = max(-1.0, min(1.0, 2.0 * (w * y - z * x)))
    ry = math.asin(sinp)

    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    rz = math.atan2(siny_cosp, cosy_cosp)

    return [math.degrees(rx), math.degrees(ry), math.degrees(rz)]


def quat_slerp(q1: list[float], q2: list[float], alpha: float) -> list[float]:
    """Shortest-path spherical linear interpolation between two [w, x, y, z] quaternions."""
    a = _normalize_quat(q1)
    b = _normalize_quat(q2)
    dot = sum(u * v for u, v in zip(a, b))
    if dot < 0.0:
        b = [-v for v in b]
        dot = -dot
    if dot > 0.9995:
        lerped = [u + (v - u) * alpha for u, v in zip(a, b)]
        return _normalize_quat(lerped)
    dot = max(-1.0, min(1.0, dot))
    theta_0 = math.acos(dot)
    sin_theta_0 = math.sin(theta_0)
    theta = theta_0 * alpha
    sin_theta = math.sin(theta)
    s0 = math.cos(theta) - dot * sin_theta / sin_theta_0
    s1 = sin_theta / sin_theta_0
    return _normalize_quat([s0 * u + s1 * v for u, v in zip(a, b)])


def _normalize_quat(q: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in q))
    if norm < 1e-12:
        return [1.0, 0.0, 0.0, 0.0]
    return [v / norm for v in q]


def _transform(raw: dict[str, Any]) -> dict[str, list[float]]:
    return {key: [float(v) for v in raw.get(key, default)] for key, default in _DEFAULTS.items()}


def _interpolate_transform(a: dict[str, list[float]], b: dict[str, list[float]], alpha: float) -> dict[str, list[float]]:
    qa = euler_deg_to_quat(a["rotation"])
    qb = euler_deg_to_quat(b["rotation"])
    q_interp = quat_slerp(qa, qb, alpha)
    return {
        "position": [x + (y - x) * alpha for x, y in zip(a["position"], b["position"])],
        "rotation": quat_to_euler_deg(q_interp),
        "scale": [x + (y - x) * alpha for x, y in zip(a["scale"], b["scale"])],
    }


def sample_actor(actor: dict[str, Any], time_seconds: float) -> dict[str, list[float]]:
    """Sample actor root transform at an arbitrary time using quaternion SLERP for rotation."""
    if not math.isfinite(time_seconds) or time_seconds < 0:
        raise ValueError("time_seconds must be a finite non-negative number")
    frames = actor.get("keyframes", [])
    if not frames:
        return {k: list(v) for k, v in _DEFAULTS.items()}
    if time_seconds <= frames[0]["time"]:
        return _transform(frames[0].get("transform", {}))
    if time_seconds >= frames[-1]["time"]:
        return _transform(frames[-1].get("transform", {}))
    for left, right in zip(frames, frames[1:]):
        if left["time"] <= time_seconds <= right["time"]:
            alpha = (time_seconds - left["time"]) / (right["time"] - left["time"])
            return _interpolate_transform(
                _transform(left.get("transform", {})),
                _transform(right.get("transform", {})),
                alpha,
            )
    raise RuntimeError("Timeline sampling failed; check keyframe ordering.")


def _sample_pose(frames: list[dict[str, Any]], time_seconds: float) -> dict[str, dict[str, list[float]]]:
    """Sample per-bone pose overrides independently of action clips."""
    bone_names: set[str] = set()
    for f in frames:
        bone_names.update(f.get("pose", {}).keys())
    result: dict[str, dict[str, list[float]]] = {}
    for bone in sorted(bone_names):
        bone_frames = [
            {"time": f["time"], "transform": f["pose"][bone]}
            for f in frames
            if "pose" in f and bone in f["pose"]
        ]
        if bone_frames:
            result[bone] = sample_actor({"keyframes": bone_frames}, time_seconds)
    return result


def _sample_action_tracks(
    actor: dict[str, Any],
    time_seconds: float,
    action_clips: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate active reusable action clip tracks at time_seconds."""
    clips = action_clips or {}
    active: list[dict[str, Any]] = []
    for track in actor.get("action_tracks", []):
        start = float(track["start"])
        end = float(track["end"])
        if not (start <= time_seconds <= end):
            continue
        clip_id = track["clip"]
        clip_def = clips.get(clip_id, {})
        speed = float(track.get("speed", 1.0))
        loop = bool(track.get("loop", clip_def.get("loop", False)))
        clip_duration = float(clip_def.get("duration", max(end - start, 1e-6)))
        elapsed = (time_seconds - start) * speed
        local_time = (elapsed % clip_duration) if loop and clip_duration > 0 else min(elapsed, clip_duration)

        weight = 1.0
        blend_in = float(track.get("blend_in", 0.0))
        blend_out = float(track.get("blend_out", 0.0))
        if blend_in > 0 and (time_seconds - start) < blend_in:
            weight = min(weight, (time_seconds - start) / blend_in)
        if blend_out > 0 and (end - time_seconds) < blend_out:
            weight = min(weight, (end - time_seconds) / blend_out)

        active.append(
            {
                "clip": clip_id,
                "local_time": local_time,
                "phase": (local_time / clip_duration) if clip_duration > 0 else 0.0,
                "weight": max(0.0, min(1.0, weight)),
                "loop": loop,
            }
        )
    return active


def sample_actor_performance(
    actor: dict[str, Any],
    time_seconds: float,
    action_clips: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Sample full deterministic actor performance state at time_seconds."""
    root = sample_actor(actor, time_seconds)
    root["rotation_quat"] = euler_deg_to_quat(root["rotation"])

    frames = actor.get("keyframes", [])
    latest_frame: dict[str, Any] | None = None
    for f in frames:
        if f["time"] <= time_seconds:
            latest_frame = f
        else:
            break
    if latest_frame is None and frames:
        latest_frame = frames[0]

    return {
        "id": actor["id"],
        "asset": actor.get("asset"),
        "display_name": actor.get("display_name", actor["id"]),
        "transform": root,
        "action": latest_frame.get("action") if latest_frame else None,
        "emotion": {
            "label": latest_frame.get("emotion") if latest_frame else None,
            "intensity": float(latest_frame.get("emotion_intensity", 1.0)) if latest_frame and "emotion" in latest_frame else 0.0,
        },
        "pose": _sample_pose(frames, time_seconds),
        "gaze": latest_frame.get("gaze") if latest_frame else None,
        "contacts": list(latest_frame.get("contacts", [])) if latest_frame else [],
        "active_clips": _sample_action_tracks(actor, time_seconds, action_clips),
    }


def sample_camera(scene: dict[str, Any], time_seconds: float) -> dict[str, Any]:
    """Resolve the active shot and camera parameters at time_seconds."""
    if not math.isfinite(time_seconds) or time_seconds < 0:
        raise ValueError("time_seconds must be a finite non-negative number")
    shots = scene.get("shots", [])
    active_shot: dict[str, Any] | None = None
    for shot in shots:
        start = float(shot.get("start", 0.0))
        end = float(shot.get("end", scene["duration"]))
        if start <= time_seconds < end:
            active_shot = shot
            break
    if active_shot is None and shots:
        # Handle exact end-of-scene timestamp
        for shot in reversed(shots):
            end = float(shot.get("end", scene["duration"]))
            if math.isclose(time_seconds, end, rel_tol=0.0, abs_tol=1e-9):
                active_shot = shot
                break

    default_cam = {"position": [0.0, 1.6, -4.0], "target": [0.0, 1.0, 0.0], "lens_mm": 35.0}
    if active_shot is None:
        return {"shot_id": None, **default_cam}

    cam = active_shot.get("camera", {})
    pos = [float(v) for v in cam.get("position", default_cam["position"])]
    target = [float(v) for v in cam.get("target", default_cam["target"])]
    lens = float(cam.get("lens_mm", default_cam["lens_mm"]))

    kfs = cam.get("keyframes", [])
    if kfs:
        if time_seconds <= kfs[0]["time"]:
            kf = kfs[0]
            pos = [float(v) for v in kf.get("position", pos)]
            target = [float(v) for v in kf.get("target", target)]
            lens = float(kf.get("lens_mm", lens))
        elif time_seconds >= kfs[-1]["time"]:
            kf = kfs[-1]
            pos = [float(v) for v in kf.get("position", pos)]
            target = [float(v) for v in kf.get("target", target)]
            lens = float(kf.get("lens_mm", lens))
        else:
            for left, right in zip(kfs, kfs[1:]):
                if left["time"] <= time_seconds <= right["time"]:
                    alpha = (time_seconds - left["time"]) / (right["time"] - left["time"])
                    lp = left.get("position", pos)
                    rp = right.get("position", pos)
                    lt = left.get("target", target)
                    rt = right.get("target", target)
                    ll = float(left.get("lens_mm", lens))
                    rl = float(right.get("lens_mm", lens))
                    pos = [a + (b - a) * alpha for a, b in zip(lp, rp)]
                    target = [a + (b - a) * alpha for a, b in zip(lt, rt)]
                    lens = ll + (rl - ll) * alpha
                    break

    return {
        "shot_id": active_shot["id"],
        "position": pos,
        "target": target,
        "lens_mm": lens,
    }


def evaluate_scene(
    scene: dict[str, Any],
    time_seconds: float,
    action_clips: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate the complete deterministic scene state at time_seconds."""
    camera = sample_camera(scene, time_seconds)
    props = [
        {
            "id": p["id"],
            "asset": p.get("asset"),
            "transform": _transform(p.get("transform", {})),
        }
        for p in scene.get("props", [])
    ]
    actors = [
        sample_actor_performance(actor, time_seconds, action_clips)
        for actor in scene.get("actors", [])
    ]
    return {
        "scene_id": scene["id"],
        "time": float(time_seconds),
        "shot_id": camera["shot_id"],
        "camera": camera,
        "props": props,
        "actors": actors,
    }
