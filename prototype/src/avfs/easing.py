"""Deterministic easing curves and stateless value noise adapted from Cel Studio (CartoonAI).

Original source: celstudio/v2/anim.py (MIT License, Copyright (c) 2026 Cel Studio contributors).
"""
from __future__ import annotations

import math
from typing import Callable


def _back_out(u: float, s: float = 1.70158) -> float:
    u -= 1.0
    return u * u * ((s + 1.0) * u + s) + 1.0


def _back_in(u: float, s: float = 1.70158) -> float:
    return u * u * ((s + 1.0) * u - s)


def _elastic(u: float) -> float:
    if u <= 0.0 or u >= 1.0:
        return float(u >= 1.0)
    return 2.0 ** (-9.0 * u) * math.sin((u - 0.08) * 2.0 * math.pi / 0.32) + 1.0


def _bounce(u: float) -> float:
    n, d = 7.5625, 2.75
    if u < 1.0 / d:
        return n * u * u
    if u < 2.0 / d:
        u -= 1.5 / d
        return n * u * u + 0.75
    if u < 2.5 / d:
        u -= 2.25 / d
        return n * u * u + 0.9375
    u -= 2.625 / d
    return n * u * u + 0.984375


EASES: dict[str, Callable[[float], float]] = {
    "linear": lambda u: u,
    "smooth": lambda u: u * u * (3.0 - 2.0 * u),
    "in": lambda u: u * u * u,
    "out": lambda u: 1.0 - (1.0 - u) ** 3,
    "inout": lambda u: 4.0 * u * u * u if u < 0.5 else 1.0 - (-2.0 * u + 2.0) ** 3 / 2.0,
    "sine": lambda u: 0.5 - 0.5 * math.cos(math.pi * u),
    "back": _back_out,
    "soft": lambda u: _back_out(u, 0.9),
    "backin": _back_in,
    "elastic": _elastic,
    "bounce": _bounce,
    "snap": lambda u: 1.0 - 2.0 ** (-9.0 * u) if u < 1.0 else 1.0,
    "step": lambda u: 1.0 if u >= 1.0 else 0.0,
}


def apply_ease(ease_name: str | None, u: float) -> float:
    """Apply a named Cel Studio easing curve to normalized progress u in [0, 1]."""
    clamped = max(0.0, min(1.0, float(u)))
    name = ease_name or "linear"
    if name not in EASES:
        raise ValueError(f"Unknown ease '{name}'. Expected one of {sorted(EASES.keys())}.")
    return EASES[name](clamped)


def hash01(*parts: object) -> float:
    """Stable pseudo-random in [0, 1) from integers/floats/strings (no global state)."""
    h = 2166136261
    for p in parts:
        for byte in repr(p).encode():
            h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    h ^= h >> 15
    h = (h * 2246822519) & 0xFFFFFFFF
    h ^= h >> 13
    return h / 4294967296.0


def noise1(t: float, seed: int = 0) -> float:
    """Smooth value noise, roughly in [-1, 1], unit frequency."""
    i = math.floor(t)
    u = t - i
    u = u * u * (3.0 - 2.0 * u)
    a, b = hash01(seed, i) * 2.0 - 1.0, hash01(seed, i + 1) * 2.0 - 1.0
    return a + (b - a) * u
