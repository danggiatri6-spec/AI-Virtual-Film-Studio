"""Deterministic interpolation for actor root transforms."""
from __future__ import annotations
from typing import Any

_DEFAULTS = {"position": [0.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}

def _transform(raw: dict[str, Any]) -> dict[str, list[float]]:
    return {key: [float(v) for v in raw.get(key, default)] for key, default in _DEFAULTS.items()}

def sample_actor(actor: dict[str, Any], time_seconds: float) -> dict[str, list[float]]:
    """Sample at an arbitrary time; hold endpoints and linearly interpolate vectors.

    Rotation is component-wise Euler interpolation in this MVP. A 3D renderer
    adapter should use normalized quaternions and slerp for production.
    """
    if time_seconds < 0:
        raise ValueError("time_seconds cannot be negative")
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
            a, b = _transform(left.get("transform", {})), _transform(right.get("transform", {}))
            return {key: [x + (y - x) * alpha for x, y in zip(a[key], b[key])] for key in _DEFAULTS}
    raise RuntimeError("Timeline sampling failed; check keyframe ordering.")
