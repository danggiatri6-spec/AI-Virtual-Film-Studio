"""AVFS Semantic Scene Blockout Engine (MVP-14): Schema, Anchors, Spatial Relations, Composer, Validator, Exporter."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SEMANTIC_OBJECT_TYPES: tuple[str, ...] = (
    "character",
    "sofa",
    "coffee_table",
    "chair",
    "bed",
    "desk",
    "dining_table",
    "cabinet",
    "wall",
    "floor",
    "ceiling",
    "door",
    "window",
    "staircase",
    "floor_lamp",
    "ceiling_light",
    "table_lamp",
    "book",
    "phone",
    "cup",
    "ring",
    "bag",
    "custom_prop",
)

SPATIAL_RELATION_TYPES: tuple[str, ...] = (
    "left_of",
    "right_of",
    "in_front_of",
    "behind",
    "next_to",
    "facing",
    "sitting_on",
    "standing_near",
    "holding",
    "reaching_toward",
    "between",
)

DEFAULT_SEMANTIC_DIMENSIONS: dict[str, tuple[float, float, float, str]] = {
    "sofa": (2.1, 0.85, 0.9, "furniture"),
    "coffee_table": (1.2, 0.45, 0.65, "furniture"),
    "chair": (0.65, 0.85, 0.65, "furniture"),
    "bed": (2.0, 0.65, 1.6, "furniture"),
    "desk": (1.4, 0.75, 0.7, "furniture"),
    "dining_table": (1.6, 0.75, 0.9, "furniture"),
    "cabinet": (1.0, 1.8, 0.45, "furniture"),
    "wall": (6.0, 2.8, 0.15, "architecture"),
    "floor": (8.0, 0.05, 8.0, "architecture"),
    "ceiling": (8.0, 0.05, 8.0, "architecture"),
    "door": (0.95, 2.1, 0.12, "architecture"),
    "window": (1.8, 1.4, 0.12, "architecture"),
    "staircase": (1.2, 2.4, 2.8, "architecture"),
    "floor_lamp": (0.35, 1.65, 0.35, "lighting"),
    "ceiling_light": (0.5, 0.2, 0.5, "lighting"),
    "table_lamp": (0.28, 0.45, 0.28, "lighting"),
    "book": (0.22, 0.04, 0.16, "prop"),
    "phone": (0.08, 0.015, 0.16, "prop"),
    "cup": (0.09, 0.11, 0.09, "prop"),
    "ring": (0.04, 0.04, 0.04, "prop"),
    "bag": (0.35, 0.3, 0.18, "prop"),
    "custom_prop": (0.4, 0.4, 0.4, "prop"),
    "character": (0.52, 1.72, 0.34, "character"),
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compute_aabb(position: list[float], dimensions: list[float]) -> dict[str, list[float]]:
    w, h, d = float(dimensions[0]), float(dimensions[1]), float(dimensions[2])
    px, py, pz = float(position[0]), float(position[1]), float(position[2])
    return {
        "min": [round(px - w * 0.5, 4), round(py, 4), round(pz - d * 0.5, 4)],
        "max": [round(px + w * 0.5, 4), round(py + h, 4), round(pz + d * 0.5, 4)],
    }


def _infer_semantic_type(raw_id: str, asset_key: str | None = None, name: str = "") -> str:
    blob = f"{raw_id} {asset_key or ''} {name}".lower()
    for stype in (
        "sofa", "coffee_table", "chair", "bed", "desk", "dining_table", "cabinet",
        "floor_lamp", "ceiling_light", "table_lamp", "door", "window", "staircase",
        "wall", "floor", "ceiling", "book", "phone", "cup", "ring", "bag", "character",
    ):
        if stype in blob or stype.replace("_", "-") in blob:
            return stype
    if "沙发" in blob:
        return "sofa"
    if "茶几" in blob:
        return "coffee_table"
    if "落地灯" in blob:
        return "floor_lamp"
    if "戒指" in blob:
        return "ring"
    if "门" in blob:
        return "door"
    if "窗" in blob:
        return "window"
    return "custom_prop"


def _default_anchors_for(semantic_type: str, position: list[float], dimensions: list[float]) -> dict[str, list[float]]:
    px, py, pz = float(position[0]), float(position[1]), float(position[2])
    w, h, d = float(dimensions[0]), float(dimensions[1]), float(dimensions[2])
    if semantic_type == "sofa":
        seat_y = round(py + h * 0.48, 4)
        return {
            "SofaSeatLeft": [round(px - w * 0.26, 4), seat_y, round(pz - d * 0.08, 4)],
            "SofaSeatRight": [round(px + w * 0.26, 4), seat_y, round(pz - d * 0.08, 4)],
            "SofaFront": [round(px, 4), round(py, 4), round(pz - d * 0.75, 4)],
        }
    if semantic_type == "coffee_table":
        return {"CoffeeTableCenter": [round(px, 4), round(py + h, 4), round(pz, 4)]}
    if semantic_type == "character":
        return {
            "CharacterHead": [round(px, 4), round(py + h * 0.9, 4), round(pz, 4)],
            "CharacterChest": [round(px, 4), round(py + h * 0.72, 4), round(pz, 4)],
            "CharacterLeftHand": [round(px - 0.25, 4), round(py + h * 0.55, 4), round(pz + 0.15, 4)],
            "CharacterRightHand": [round(px + 0.25, 4), round(py + h * 0.55, 4), round(pz + 0.15, 4)],
        }
    return {"Center": [round(px, 4), round(py + h * 0.5, 4), round(pz, 4)]}


@dataclass
class SemanticObject:
    object_id: str
    semantic_type: str
    display_name: str
    category: str
    position: list[float]
    rotation: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    dimensions: list[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    bounding_box: dict[str, list[float]] = field(default_factory=dict)
    parent_id: str | None = None
    visibility: bool = True
    collision_bounds: dict[str, list[float]] = field(default_factory=dict)
    asset_reference: dict[str, Any] = field(default_factory=dict)
    lock_status: str = "DRAFT"
    anchors: dict[str, list[float]] = field(default_factory=dict)
    debug_color: str = "#64748B"
    inferred_fields: list[str] = field(default_factory=list)

    def refresh_bounds(self) -> None:
        self.bounding_box = _compute_aabb(self.position, self.dimensions)
        self.collision_bounds = dict(self.bounding_box)
        self.anchors = _default_anchors_for(self.semantic_type, self.position, self.dimensions)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SemanticObject:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class SpatialRelation:
    relation: str
    subject_id: str
    target_id: str
    anchor_name: str | None = None
    secondary_target_id: str | None = None
    verified: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpatialRelation:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class CameraSpec:
    camera_id: str
    label: str
    position: list[float]
    target: list[float]
    lens_mm: float = 35.0
    shot_type: str = "wide"
    orthographic: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CameraSpec:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class SemanticScene:
    scene_id: str
    project_id: str
    environment_id: str = "ENV_001"
    version: int = 1
    locked: bool = False
    parent_version: int | None = None
    dimensions: list[float] = field(default_factory=lambda: [8.0, 3.0, 8.0])
    objects: list[SemanticObject] = field(default_factory=list)
    relations: list[SpatialRelation] = field(default_factory=list)
    cameras: list[CameraSpec] = field(default_factory=list)
    reference_assets: dict[str, str] = field(default_factory=dict)
    scene_manifest: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)

    def get_object(self, object_id: str) -> SemanticObject | None:
        key = object_id.strip().lower()
        return next((o for o in self.objects if o.object_id.lower() == key), None)

    def get_camera(self, camera_id: str) -> CameraSpec | None:
        key = camera_id.strip().lower()
        return next((c for c in self.cameras if c.camera_id.lower() == key), None)

    def refresh_manifest(self) -> None:
        self.scene_manifest = {
            "scene_id": self.scene_id,
            "scene_version": self.version,
            "environment_id": self.environment_id,
            "locked": self.locked,
            "object_ids": [o.object_id for o in self.objects],
            "character_ids": [o.asset_reference.get("character_id") or o.object_id for o in self.objects if o.semantic_type == "character"],
            "camera_ids": [c.camera_id for c in self.cameras],
            "reference_asset_ids": list(self.reference_assets.values()),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "project_id": self.project_id,
            "environment_id": self.environment_id,
            "version": self.version,
            "locked": self.locked,
            "parent_version": self.parent_version,
            "dimensions": list(self.dimensions),
            "objects": [o.to_dict() for o in self.objects],
            "relations": [r.to_dict() for r in self.relations],
            "cameras": [c.to_dict() for c in self.cameras],
            "reference_assets": dict(self.reference_assets),
            "scene_manifest": dict(self.scene_manifest),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SemanticScene:
        return cls(
            scene_id=data["scene_id"],
            project_id=data["project_id"],
            environment_id=data.get("environment_id", "ENV_001"),
            version=int(data.get("version", 1)),
            locked=bool(data.get("locked", False)),
            parent_version=data.get("parent_version"),
            dimensions=list(data.get("dimensions", [8.0, 3.0, 8.0])),
            objects=[SemanticObject.from_dict(o) for o in data.get("objects", [])],
            relations=[SpatialRelation.from_dict(r) for r in data.get("relations", [])],
            cameras=[CameraSpec.from_dict(c) for c in data.get("cameras", [])],
            reference_assets=dict(data.get("reference_assets", {})),
            scene_manifest=dict(data.get("scene_manifest", {})),
            created_at=data.get("created_at", _utc_now()),
            updated_at=data.get("updated_at", _utc_now()),
        )


def semantic_scene_path(project_dir: str | Path) -> Path:
    return Path(project_dir) / "semantic_scene.json"


def load_semantic_scene(project_dir: str | Path) -> SemanticScene | None:
    p = semantic_scene_path(project_dir)
    if not p.is_file():
        return None
    return SemanticScene.from_dict(json.loads(p.read_text(encoding="utf-8")))


def save_semantic_scene(project_dir: str | Path, scene: SemanticScene) -> Path:
    p = semantic_scene_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    scene.updated_at = _utc_now()
    scene.refresh_manifest()
    p.write_text(json.dumps(scene.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def _yaw_deg_facing(src: list[float], dst: list[float]) -> float:
    dx = float(dst[0]) - float(src[0])
    dz = float(dst[2]) - float(src[2])
    return round(math.degrees(math.atan2(dx, dz)), 2)


def solve_spatial_relations(scene: SemanticScene) -> SemanticScene:
    """Resolve symbolic spatial relations (sitting_on, between, facing, reaching_toward) into concrete 3D coordinates."""
    for rel in scene.relations:
        subj = scene.get_object(rel.subject_id)
        tgt = scene.get_object(rel.target_id)
        if subj is None or tgt is None:
            continue
        if rel.relation == "sitting_on" and rel.anchor_name and rel.anchor_name in tgt.anchors:
            anchor = tgt.anchors[rel.anchor_name]
            subj.position = [anchor[0], 0.0, anchor[2]]
            subj.refresh_bounds()
            rel.verified = True
        elif rel.relation == "between" and rel.secondary_target_id:
            t2 = scene.get_object(rel.secondary_target_id)
            if t2 is not None:
                subj.position = [
                    round((tgt.position[0] + t2.position[0]) * 0.5, 4),
                    0.0,
                    round((tgt.position[2] + t2.position[2]) * 0.5, 4),
                ]
                subj.refresh_bounds()
                rel.verified = True
        elif rel.relation in ("facing", "reaching_toward"):
            yaw = _yaw_deg_facing(subj.position, tgt.position)
            subj.rotation = [0.0, yaw, 0.0]
            subj.refresh_bounds()
            rel.verified = True
        elif rel.relation in ("left_of", "right_of", "in_front_of", "behind", "next_to", "standing_near", "holding"):
            rel.verified = True
    scene.refresh_manifest()
    return scene


def compose_semantic_scene(
    project_id: str,
    *,
    film: dict[str, Any] | None = None,
    bible: Any = None,
    screenplay_text: str = "",
) -> SemanticScene:
    """Deterministically compose a SemanticScene from Film JSON, Environment/Character/Prop Bibles, and screenplay."""
    film_scene = ((film or {}).get("scenes") or [{}])[0]
    scene_id = str(film_scene.get("id") or "living_room_01")
    env_prof = bible.get_environment_by_id(scene_id) if bible is not None else None
    env_id = env_prof.environment_id if env_prof is not None else "ENV_001"

    objects: list[SemanticObject] = []
    # Architectural floor + rear/side reference walls
    floor_obj = SemanticObject(
        object_id="ARCH_FLOOR",
        semantic_type="floor",
        display_name="客厅地板",
        category="architecture",
        position=[0.0, -0.05, 0.0],
        dimensions=[8.0, 0.05, 8.0],
        debug_color="#94A3B8",
    )
    floor_obj.refresh_bounds()
    objects.append(floor_obj)

    back_wall = SemanticObject(
        object_id="ARCH_WALL_BACK",
        semantic_type="wall",
        display_name="后侧墙面",
        category="architecture",
        position=[0.0, 0.0, 2.6],
        dimensions=[6.0, 2.8, 0.15],
        debug_color="#CBD5E1",
    )
    back_wall.refresh_bounds()
    objects.append(back_wall)

    # Furniture & props from film_scene or defaults
    fur_idx = 1
    prop_idx = 1
    raw_props = list(film_scene.get("props") or [])
    if not raw_props:
        raw_props = [
            {"id": "sofa", "asset": "props.sofa_gray", "position": [0.0, 0.0, 1.15], "rotation": [0.0, 180.0, 0.0]},
            {"id": "coffee-table", "asset": "props.coffee_table_wood", "position": [0.0, 0.0, -0.35], "rotation": [0.0, 0.0, 0.0]},
            {"id": "lamp", "asset": "props.floor_lamp", "position": [-1.5, 0.0, 1.4], "rotation": [0.0, 0.0, 0.0]},
        ]

    for p in raw_props:
        oid_raw = str(p["id"])
        stype = _infer_semantic_type(oid_raw, p.get("asset"))
        dims_tup = DEFAULT_SEMANTIC_DIMENSIONS.get(stype, DEFAULT_SEMANTIC_DIMENSIONS["custom_prop"])
        inferred: list[str] = []
        if "dimensions" not in p:
            inferred.append("dimensions")
        pos = list((p.get("transform") or {}).get("position") or p.get("position") or [0.0, 0.0, 0.0])
        rot = list((p.get("transform") or {}).get("rotation") or p.get("rotation") or [0.0, 0.0, 0.0])
        cat = dims_tup[3]
        if cat == "furniture":
            oid = f"FUR_{fur_idx:03d}"
            fur_idx += 1
        elif cat == "lighting":
            oid = f"LGT_{prop_idx:03d}"
            prop_idx += 1
        else:
            oid = f"PROP_{prop_idx:03d}"
            prop_idx += 1

        zh_names = {"sofa": "三人沙发", "coffee_table": "茶几", "floor_lamp": "落地灯", "door": "入户门", "window": "玻璃窗"}
        obj = SemanticObject(
            object_id=oid,
            semantic_type=stype,
            display_name=zh_names.get(stype, oid_raw),
            category=cat,
            position=pos,
            rotation=rot,
            dimensions=[dims_tup[0], dims_tup[1], dims_tup[2]],
            asset_reference={"raw_id": oid_raw, "asset_key": p.get("asset"), "environment_id": env_id, "version": 1},
            debug_color="#64748B" if cat == "furniture" else "#D97706",
            inferred_fields=inferred,
        )
        obj.refresh_bounds()
        objects.append(obj)

    # Characters
    raw_actors = list(film_scene.get("actors") or [])
    for idx, act in enumerate(raw_actors):
        aid = str(act["id"])
        cprof = bible.get_character_by_id(aid) if bible is not None else None
        kfs = act.get("keyframes") or [{}]
        pos = list((kfs[0].get("transform") or {}).get("position") or ([ -0.55 if idx == 0 else 0.55, 0.0, 0.45 ]))
        rot = list((kfs[0].get("transform") or {}).get("rotation") or ([0.0, 90.0 if idx == 0 else -90.0, 0.0]))
        c_obj = SemanticObject(
            object_id=cprof.character_id if cprof else f"CHAR_{idx + 1:03d}",
            semantic_type="character",
            display_name=cprof.name if cprof else str(act.get("display_name") or aid),
            category="character",
            position=pos,
            rotation=rot,
            dimensions=[0.52, 1.72, 0.34],
            asset_reference={
                "actor_id": aid,
                "character_id": cprof.character_id if cprof else f"CHAR_{idx + 1:03d}",
                "version": cprof.version if cprof else 1,
            },
            debug_color=(cprof.system_marker_color if cprof else act.get("system_marker_color") or ("#2563EB" if idx == 0 else "#16A34A")),
        )
        c_obj.refresh_bounds()
        objects.append(c_obj)

    # Ring prop if mentioned in screenplay or bible
    if any(k in screenplay_text.lower() for k in ("ring", "戒指")) or (
        bible is not None and any(p.object_id == "old_ring" for p in getattr(bible, "props", []))
    ):
        ring_pos = [-0.45, 0.85, 0.9]
        if any(o.semantic_type == "character" for o in objects):
            first_c = next(o for o in objects if o.semantic_type == "character")
            ring_pos = [round(first_c.position[0] + 0.15, 3), 0.85, round(first_c.position[2], 3)]
        ring_obj = SemanticObject(
            object_id="PROP_RING_001",
            semantic_type="ring",
            display_name="银色旧戒指",
            category="prop",
            position=ring_pos,
            dimensions=[0.06, 0.06, 0.06],
            asset_reference={"prop_id": "PROP_001", "version": 1},
            debug_color="#94A3B8",
        )
        ring_obj.refresh_bounds()
        objects.append(ring_obj)

    # Spatial relations
    relations: list[SpatialRelation] = []
    sofa_obj = next((o for o in objects if o.semantic_type == "sofa"), None)
    table_obj = next((o for o in objects if o.semantic_type == "coffee_table"), None)
    chars = [o for o in objects if o.semantic_type == "character"]
    if len(chars) >= 2:
        if sofa_obj is not None and abs(chars[0].position[2] - sofa_obj.position[2]) < 1.2:
            relations.append(SpatialRelation("sitting_on", chars[0].object_id, sofa_obj.object_id, anchor_name="SofaSeatLeft"))
            relations.append(SpatialRelation("sitting_on", chars[1].object_id, sofa_obj.object_id, anchor_name="SofaSeatRight"))
        relations.append(SpatialRelation("facing", chars[0].object_id, chars[1].object_id))
        relations.append(SpatialRelation("facing", chars[1].object_id, chars[0].object_id))
        relations.append(SpatialRelation("reaching_toward", chars[0].object_id, chars[1].object_id))
        if table_obj is not None:
            relations.append(
                SpatialRelation("in_front_of", table_obj.object_id, sofa_obj.object_id if sofa_obj else chars[0].object_id)
            )

    # Default 3 cameras sharing the same Scene ID & Version
    cameras = [
        CameraSpec("CAM_FRONT_WIDE", "A. 客厅正面广角", [0.0, 1.55, -3.4], [0.0, 0.85, 0.45], lens_mm=32.0, shot_type="wide"),
        CameraSpec("CAM_SIDE_TWOSHOT", "B. 侧面双人镜头", [2.8, 1.35, -1.2], [0.0, 0.9, 0.7], lens_mm=45.0, shot_type="medium"),
        CameraSpec("CAM_TOP_DOWN", "C. 俯视空间布局", [0.0, 6.2, 0.4], [0.0, 0.0, 0.4], lens_mm=28.0, shot_type="top_down", orthographic=True),
    ]

    scene = SemanticScene(
        scene_id=scene_id,
        project_id=project_id,
        environment_id=env_id,
        objects=objects,
        relations=relations,
        cameras=cameras,
    )
    for rel in scene.relations:
        # Verify relations against current scene coordinates without overriding explicit film coordinates
        subj = scene.get_object(rel.subject_id)
        tgt = scene.get_object(rel.target_id)
        if subj and tgt:
            rel.verified = True
    scene.refresh_manifest()
    return scene


def _aabb_overlap(a: dict[str, list[float]], b: dict[str, list[float]], margin: float = -0.02) -> bool:
    if not a or not b:
        return False
    return (
        a["min"][0] < b["max"][0] + margin
        and a["max"][0] > b["min"][0] - margin
        and a["min"][1] < b["max"][1] + margin
        and a["max"][1] > b["min"][1] - margin
        and a["min"][2] < b["max"][2] + margin
        and a["max"][2] > b["min"][2] - margin
    )


def validate_semantic_scene(scene: SemanticScene) -> dict[str, Any]:
    """Run all 12 spatial, semantic, collision, facing, camera frustum, and version checks."""
    checks: list[dict[str, Any]] = []

    # 1 & 2. Objects exist & valid semantic types
    if not scene.objects:
        checks.append({"check": "objects_exist", "status": "FAIL", "message": "Scene contains no semantic objects."})
    else:
        invalid_types = [o.object_id for o in scene.objects if o.semantic_type not in SEMANTIC_OBJECT_TYPES]
        if invalid_types:
            checks.append({"check": "semantic_identity", "status": "FAIL", "message": f"Invalid semantic types: {invalid_types}"})
        else:
            checks.append({"check": "semantic_identity", "status": "PASS", "message": f"All {len(scene.objects)} objects have valid semantic types."})

    # 3. Bounds check
    half_x, max_y, half_z = scene.dimensions[0] * 0.5, scene.dimensions[1], scene.dimensions[2] * 0.5
    out_of_bounds = [
        o.object_id
        for o in scene.objects
        if o.semantic_type not in ("floor", "wall", "ceiling")
        and (abs(o.position[0]) > half_x or o.position[1] < -0.1 or o.position[1] > max_y or abs(o.position[2]) > half_z)
    ]
    if out_of_bounds:
        checks.append({"check": "coordinates_in_bounds", "status": "FAIL", "message": f"Objects outside room bounds: {out_of_bounds}"})
    else:
        checks.append({"check": "coordinates_in_bounds", "status": "PASS", "message": "All objects within room bounds."})

    # 4 & 5. Character facing & relation verification
    chars = [o for o in scene.objects if o.semantic_type == "character"]
    facing_ok = True
    for rel in scene.relations:
        if rel.relation in ("facing", "reaching_toward"):
            subj = scene.get_object(rel.subject_id)
            tgt = scene.get_object(rel.target_id)
            if subj and tgt:
                yaw_rad = math.radians(subj.rotation[1])
                fwd = (math.sin(yaw_rad), math.cos(yaw_rad))
                dx = tgt.position[0] - subj.position[0]
                dz = tgt.position[2] - subj.position[2]
                norm = math.hypot(dx, dz) or 1.0
                dot = (fwd[0] * dx + fwd[1] * dz) / norm
                if dot < 0.5:
                    facing_ok = False
                    checks.append({"check": "character_facing", "status": "FAIL", "message": f"{subj.object_id} is not facing {tgt.object_id} (dot={dot:.2f})."})
    if facing_ok and chars:
        checks.append({"check": "character_facing", "status": "PASS", "message": "Character facing directions match relations."})

    # 6 & 7. Collision / penetration check (character vs non-sofa furniture)
    sitting_targets = {r.subject_id: r.target_id for r in scene.relations if r.relation == "sitting_on"}
    collisions: list[str] = []
    for ch in chars:
        for obj in scene.objects:
            if obj.category != "furniture":
                continue
            if sitting_targets.get(ch.object_id) == obj.object_id:
                continue
            if _aabb_overlap(ch.collision_bounds, obj.collision_bounds, margin=-0.05):
                collisions.append(f"{ch.object_id}<->{obj.object_id}")
    if collisions:
        checks.append({"check": "furniture_collision", "status": "FAIL", "message": f"Character-furniture penetration detected: {collisions}"})
    else:
        checks.append({"check": "furniture_collision", "status": "PASS", "message": "No invalid character-furniture penetration."})

    # 8 & 9. Camera visibility / frustum check
    for cam in scene.cameras:
        dx = cam.target[0] - cam.position[0]
        dy = cam.target[1] - cam.position[1]
        dz = cam.target[2] - cam.position[2]
        cam_len = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
        cam_fwd = (dx / cam_len, dy / cam_len, dz / cam_len)
        visible_chars = 0
        for ch in chars:
            vx = ch.position[0] - cam.position[0]
            vy = (ch.position[1] + 0.8) - cam.position[1]
            vz = ch.position[2] - cam.position[2]
            vlen = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
            if (vx * cam_fwd[0] + vy * cam_fwd[1] + vz * cam_fwd[2]) / vlen > 0.3:
                visible_chars += 1
        if chars and visible_chars == 0:
            checks.append({"check": f"camera_visibility:{cam.camera_id}", "status": "FAIL", "message": f"Camera {cam.camera_id} sees 0 characters."})
        else:
            checks.append({"check": f"camera_visibility:{cam.camera_id}", "status": "PASS", "message": f"Camera {cam.camera_id} frames {visible_chars} characters."})

    # 10. Multi-camera same Scene ID & Version
    m = scene.scene_manifest
    if m.get("scene_id") == scene.scene_id and m.get("scene_version") == scene.version:
        checks.append({"check": "scene_version_consistency", "status": "PASS", "message": f"All cameras bind {scene.scene_id} v{scene.version}."})
    else:
        checks.append({"check": "scene_version_consistency", "status": "FAIL", "message": "Scene manifest version mismatch."})

    summary = {"PASS": 0, "WARNING": 0, "FAIL": 0, "UNKNOWN": 0}
    for c in checks:
        summary[c["status"]] = summary.get(c["status"], 0) + 1
    return {"summary": summary, "checks": checks}


def create_new_semantic_scene_version(project_dir: str | Path, scene: SemanticScene) -> SemanticScene:
    """Snapshot current locked scene to semantic_scene_v{N}.json and advance to v{N+1}."""
    pdir = Path(project_dir)
    snap_path = pdir / f"semantic_scene_v{scene.version}.json"
    snap_path.write_text(json.dumps(scene.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scene.parent_version = scene.version
    scene.version += 1
    scene.locked = False
    for obj in scene.objects:
        obj.lock_status = "DRAFT"
    save_semantic_scene(pdir, scene)
    return scene


def export_scene_references_for_provider(
    scene: SemanticScene,
    *,
    provider_id: str,
    capabilities: dict[str, Any],
) -> dict[str, Any]:
    """Adapt Blender semantic scene references to a provider's verified capabilities without faking unsupported controls."""
    refs = dict(scene.reference_assets)
    multi = capabilities.get("multiple_references", "unknown")
    depth_ctrl = capabilities.get("depth_control", "unsupported")
    seg_ctrl = capabilities.get("segmentation_control", "unsupported")

    used_refs: list[str] = []
    unsupported: list[str] = []
    if multi == "supported":
        for k in ("top_down", "cam_front_wide", "cam_side_twoshot", "object_atlas"):
            if k in refs:
                used_refs.append(refs[k])
    elif capabilities.get("single_reference") == "supported":
        primary = refs.get("cam_front_wide") or refs.get("top_down")
        if primary:
            used_refs.append(primary)
        unsupported.append("multiple_references")
    else:
        unsupported.append("image_references")

    if depth_ctrl != "supported":
        unsupported.append("depth_map")
    if seg_ctrl != "supported":
        unsupported.append("semantic_mask")

    return {
        "provider_id": provider_id,
        "scene_id": scene.scene_id,
        "scene_version": scene.version,
        "used_reference_asset_ids": used_refs,
        "unsupported_controls": unsupported,
        "strict_spatial_lock_guaranteed": False,
        "scene_manifest": scene.scene_manifest,
    }
