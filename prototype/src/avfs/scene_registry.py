"""Scene Asset Registry with stable object IDs, fixed coordinates, bounds, and interaction points."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SceneObject:
    """A spatially fixed prop or architectural element inside a registered scene."""

    scene_id: str
    object_id: str
    object_type: str
    asset_key: str
    position: tuple[float, float, float]
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    material: str = "default"
    interaction_points: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    bounds: tuple[float, float, float] = (1.0, 1.0, 1.0)

    def to_film_prop(self) -> dict[str, Any]:
        return {
            "id": self.object_id,
            "asset": self.asset_key,
            "transform": {
                "position": list(self.position),
                "rotation": list(self.rotation),
                "scale": list(self.scale),
            },
        }


@dataclass(frozen=True)
class SceneDefinition:
    """Complete fixed-stage scene layout."""

    scene_id: str
    asset_key: str
    bounds: tuple[float, float, float]
    objects: dict[str, SceneObject]

    def to_film_props(self) -> list[dict[str, Any]]:
        return [obj.to_film_prop() for obj in self.objects.values()]


LIVING_ROOM_01 = SceneDefinition(
    scene_id="living_room_01",
    asset_key="sets.modern_living_room",
    bounds=(8.0, 3.0, 8.0),
    objects={
        "sofa": SceneObject(
            scene_id="living_room_01",
            object_id="sofa",
            object_type="furniture.seating",
            asset_key="props.sofa_gray",
            position=(0.0, 0.0, 0.9),
            rotation=(0.0, 180.0, 0.0),
            scale=(1.0, 1.0, 1.0),
            material="fabric_gray",
            bounds=(2.1, 0.85, 0.9),
            interaction_points={
                "left_seat": (-0.5, 0.0, 0.35),
                "right_seat": (0.5, 0.0, 0.35),
                "front": (0.0, 0.0, 0.05),
                "beside_left": (-1.35, 0.0, 0.5),
                "beside_right": (1.35, 0.0, 0.5),
            },
        ),
        "coffee-table": SceneObject(
            scene_id="living_room_01",
            object_id="coffee-table",
            object_type="furniture.table",
            asset_key="props.coffee_table_wood",
            position=(0.0, 0.0, -0.7),
            rotation=(0.0, 0.0, 0.0),
            scale=(1.0, 1.0, 1.0),
            material="oak_wood",
            bounds=(1.2, 0.45, 0.65),
            interaction_points={
                "front": (0.0, 0.0, -1.25),
                "top_center": (0.0, 0.45, -0.7),
                "beside_left": (-0.9, 0.0, -0.7),
            },
        ),
        "door": SceneObject(
            scene_id="living_room_01",
            object_id="door",
            object_type="architecture.door",
            asset_key="props.door_white",
            position=(2.6, 0.0, 1.6),
            rotation=(0.0, 90.0, 0.0),
            scale=(1.0, 1.0, 1.0),
            material="painted_wood_white",
            bounds=(0.95, 2.1, 0.12),
            interaction_points={
                "threshold": (2.1, 0.0, 1.4),
                "inside": (1.6, 0.0, 1.1),
            },
        ),
        "lamp": SceneObject(
            scene_id="living_room_01",
            object_id="lamp",
            object_type="furniture.lighting",
            asset_key="props.floor_lamp",
            position=(-1.6, 0.0, 1.2),
            rotation=(0.0, 0.0, 0.0),
            scale=(1.0, 1.0, 1.0),
            material="brushed_brass",
            bounds=(0.35, 1.65, 0.35),
            interaction_points={
                "beside": (-1.2, 0.0, 0.9),
            },
        ),
    },
)

SCENE_REGISTRY: dict[str, SceneDefinition] = {
    "living_room_01": LIVING_ROOM_01,
}


def get_scene_definition(scene_id: str) -> SceneDefinition:
    if scene_id not in SCENE_REGISTRY:
        raise ValueError(f"Unknown scene_id in Scene Asset Registry: {scene_id}")
    return SCENE_REGISTRY[scene_id]


def resolve_interaction_point(scene_id: str, object_id: str, point_name: str = "front") -> list[float]:
    """Return the world-space [x, y, z] interaction point for a registered scene object."""
    scene_def = get_scene_definition(scene_id)
    if object_id not in scene_def.objects:
        raise ValueError(f"Object '{object_id}' not found in scene '{scene_id}'.")
    obj = scene_def.objects[object_id]
    if point_name in obj.interaction_points:
        return list(obj.interaction_points[point_name])
    if obj.interaction_points:
        first_key = next(iter(obj.interaction_points))
        return list(obj.interaction_points[first_key])
    return list(obj.position)


def register_scene_assets(registry: Any, scene_id: str = "living_room_01") -> list[str]:
    """Register a scene definition and its props as logical assets in UnifiedAssetRegistry."""
    scene_def = get_scene_definition(scene_id)
    registered: list[str] = []
    try:
        registry.get_asset(scene_def.scene_id)
    except Exception:
        registry.register_asset(
            asset_id=scene_def.scene_id,
            asset_type="scene",
            name=scene_def.scene_id,
            description=f"Registered 3D stage ({scene_def.asset_key})",
            metadata={"bounds": list(scene_def.bounds), "objects": list(scene_def.objects.keys())},
            source="scene_registry",
        )
        registered.append(scene_def.scene_id)

    for obj in scene_def.objects.values():
        try:
            registry.get_asset(obj.asset_key)
        except Exception:
            registry.register_asset(
                asset_id=obj.asset_key,
                asset_type="prop",
                name=obj.object_id,
                description=f"{obj.object_type} in {scene_def.scene_id}",
                metadata={"bounds": list(obj.bounds), "material": obj.material},
                source="scene_registry",
            )
            registered.append(obj.asset_key)
    return registered
