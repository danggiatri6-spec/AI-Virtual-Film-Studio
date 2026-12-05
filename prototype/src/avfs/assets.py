"""Reusable logical asset registry for AVFS."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AssetSpec:
    """Renderer-independent proxy specification for a logical asset key."""

    key: str
    kind: str  # "set" | "prop" | "actor"
    dimensions: tuple[float, float, float]  # width (X), height (Y), depth (Z) in meters
    color: tuple[int, int, int]
    anchors: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    notes: str = ""


DEFAULT_ASSETS: dict[str, AssetSpec] = {
    "sets.modern_living_room": AssetSpec(
        key="sets.modern_living_room",
        kind="set",
        dimensions=(8.0, 3.0, 8.0),
        color=(215, 212, 205),
        notes="8m x 8m interior living room stage",
    ),
    "props.sofa_gray": AssetSpec(
        key="props.sofa_gray",
        kind="prop",
        dimensions=(2.1, 0.85, 0.9),
        color=(120, 126, 134),
        anchors={"left_seat": (-0.5, 0.45, 0.0), "right_seat": (0.5, 0.45, 0.0)},
        notes="Three-seat greybox sofa",
    ),
    "props.coffee_table_wood": AssetSpec(
        key="props.coffee_table_wood",
        kind="prop",
        dimensions=(1.2, 0.45, 0.65),
        color=(150, 108, 72),
        anchors={"top_center": (0.0, 0.45, 0.0)},
        notes="Rectangular wooden coffee table",
    ),
    "props.door_white": AssetSpec(
        key="props.door_white",
        kind="prop",
        dimensions=(0.95, 2.1, 0.12),
        color=(232, 232, 228),
        anchors={"threshold": (0.0, 0.0, 0.4)},
        notes="Standard interior door",
    ),
    "props.floor_lamp": AssetSpec(
        key="props.floor_lamp",
        kind="prop",
        dimensions=(0.35, 1.65, 0.35),
        color=(218, 192, 132),
        anchors={"beside": (0.4, 0.0, 0.0)},
        notes="Standing floor lamp",
    ),
    "actors.female_base": AssetSpec(
        key="actors.female_base",
        kind="actor",
        dimensions=(0.48, 1.68, 0.32),
        color=(212, 108, 126),
        notes="Female humanoid proxy rig",
    ),
    "actors.male_base": AssetSpec(
        key="actors.male_base",
        kind="actor",
        dimensions=(0.54, 1.78, 0.36),
        color=(86, 136, 196),
        notes="Male humanoid proxy rig",
    ),
}


def resolve_asset(asset_key: str | None, kind_hint: str = "prop") -> AssetSpec:
    """Resolve a logical asset key to a deterministic proxy specification."""
    if asset_key and asset_key in DEFAULT_ASSETS:
        return DEFAULT_ASSETS[asset_key]
    if kind_hint == "actor":
        return AssetSpec(
            key=asset_key or "actors.default",
            kind="actor",
            dimensions=(0.5, 1.72, 0.34),
            color=(140, 170, 140),
        )
    if kind_hint == "set":
        return AssetSpec(
            key=asset_key or "sets.default",
            kind="set",
            dimensions=(8.0, 3.0, 8.0),
            color=(210, 210, 210),
        )
    return AssetSpec(
        key=asset_key or "props.default",
        kind="prop",
        dimensions=(0.8, 0.8, 0.8),
        color=(165, 155, 140),
    )
