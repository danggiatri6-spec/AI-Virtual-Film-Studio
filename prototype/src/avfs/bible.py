"""Character Bible, Environment Bible, Prop Bible, and Color Identification System for AVFS."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .assets import UnifiedAssetRegistry
from .image_gen import ImageGenerationResult, get_image_provider
from .scene_registry import SCENE_REGISTRY, get_scene_definition

ASSET_STATUSES: tuple[str, ...] = ("DRAFT", "GENERATING", "REVIEW", "APPROVED", "LOCKED", "FAILED")

CHARACTER_REFERENCE_SLOTS: tuple[str, ...] = (
    "front_full",
    "side_view",
    "back_view",
    "face_closeup",
    "expression_sheet",
)
ENVIRONMENT_REFERENCE_SLOTS: tuple[str, ...] = (
    "wide_establishing",
    "primary_camera_angle",
    "spatial_layout",
)
PROP_REFERENCE_SLOTS: tuple[str, ...] = ("appearance_ref",)

SYSTEM_MARKER_PALETTE: tuple[dict[str, str], ...] = (
    {"hex": "#2563EB", "name": "蓝色", "en": "Blue"},
    {"hex": "#16A34A", "name": "绿色", "en": "Green"},
    {"hex": "#EA580C", "name": "橙色", "en": "Orange"},
    {"hex": "#9333EA", "name": "紫色", "en": "Purple"},
    {"hex": "#0D9488", "name": "青色", "en": "Teal"},
    {"hex": "#E11D48", "name": "玫红色", "en": "Rose"},
    {"hex": "#CA8A04", "name": "琥珀色", "en": "Amber"},
    {"hex": "#0284C7", "name": "天蓝色", "en": "Sky"},
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (72, 112, 168)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


@dataclass
class ReferenceImageSlot:
    """A single bound reference image slot tracked in UnifiedAssetRegistry."""

    slot: str
    label: str
    asset_id: str | None = None
    version: int = 0
    status: str = "DRAFT"
    provider_id: str | None = None
    model: str = ""
    job_id: str | None = None
    is_mock: bool = False
    is_real_generated: bool = False
    error: str | None = None
    prompt_used: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReferenceImageSlot:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class CharacterProfile:
    """Character Bible record with identity, outfit separation, and unique marker color."""

    character_id: str
    actor_id: str
    name: str
    age: str = "28岁"
    gender: str = "未指定"
    height: str = "170cm"
    build: str = "匀称"
    proportions: str = "7.5头身标准写实比例"
    face_shape: str = "柔和鹅蛋脸"
    skin_tone: str = "自然暖白肤色"
    facial_features: str = "轮廓清晰、神态自然"
    eyes: str = "深棕色杏眼，眼神克制"
    eyebrows: str = "自然微弯眉"
    nose: str = "鼻梁挺直适中"
    mouth: str = "唇形柔和自然"
    hairstyle: str = "微卷及肩短发"
    hair_color: str = "深栗棕色"
    outfit: str = "米白色针织毛衣配深灰色长裤"
    shoes: str = "深棕色短靴"
    accessories: str = "细银色腕表"
    primary_colors: list[str] = field(default_factory=lambda: ["米白", "深灰"])
    personality: str = "内敛敏感、情感克制"
    temperament: str = "温柔而略带防备"
    signature_features: list[str] = field(default_factory=lambda: ["左耳银色小耳钉", "微卷及肩棕发"])
    immutable_identity_features: list[str] = field(
        default_factory=lambda: ["鹅蛋脸型", "深棕色眼睛", "微卷及肩深栗棕发", "真实身高比例"]
    )
    costume_variants: dict[str, str] = field(default_factory=lambda: {"default": "米白色针织毛衣配深灰色长裤"})
    current_outfit_state: str = "default"
    temporary_state: str = "常规状态（微湿发梢）"
    system_marker_color: str = "#2563EB"
    system_marker_color_name: str = "蓝色"
    reference_sheets: dict[str, ReferenceImageSlot] = field(default_factory=dict)
    status: str = "DRAFT"
    version: int = 1
    updated_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["reference_sheets"] = {k: v.to_dict() for k, v in self.reference_sheets.items()}
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CharacterProfile:
        raw_refs = data.get("reference_sheets") or {}
        refs = {k: ReferenceImageSlot.from_dict(v) for k, v in raw_refs.items()}
        kwargs = {k: data[k] for k in cls.__dataclass_fields__ if k in data and k != "reference_sheets"}
        return cls(reference_sheets=refs, **kwargs)

    def approved_reference_asset_ids(self) -> list[str]:
        return [
            slot.asset_id
            for slot in self.reference_sheets.values()
            if slot.asset_id and slot.status in ("REVIEW", "APPROVED", "LOCKED")
        ]


@dataclass
class EnvironmentProfile:
    """Environment Bible record fixing spatial layout, furniture, and camera bounds."""

    environment_id: str
    scene_id: str
    name: str
    indoor_outdoor: str = "室内"
    time_and_weather: str = "夜晚 · 窗外下雨"
    dimensions_and_layout: str = "8m x 3m x 8m 现代公寓客厅，中央偏后为三人布艺沙发，前方为木质茶几，右侧为入户门，后侧为临街雨夜玻璃窗"
    walls_floor_ceiling: str = "暖灰米色墙面、浅橡木地板、白色平顶天花板"
    doors_and_windows: str = "右侧墙面白色入户门 (x=2.6, z=1.6)；后侧落地雨夜玻璃窗 (z=2.8)"
    furniture_positions: dict[str, list[float]] = field(
        default_factory=lambda: {"sofa": [0.0, 0.0, 0.9], "coffee_table": [0.0, 0.0, -0.7]}
    )
    lighting_and_sources: str = "左侧落地暖黄台灯为主光源，窗外冷蓝雨夜环境光形成冷暖对比"
    key_prop_positions: dict[str, list[float]] = field(
        default_factory=lambda: {"door": [2.6, 0.0, 1.6], "lamp": [-1.6, 0.0, 1.2]}
    )
    color_palette_and_materials: str = "暖琥珀黄与冷雨夜蓝灰对比；布艺、橡木、玻璃、微湿地面反光"
    camera_directions: list[str] = field(default_factory=lambda: ["正面中景 (-Z朝+Z)", "斜侧面双人镜头", "沙发过肩镜头"])
    actor_movement_zones: list[str] = field(
        default_factory=lambda: ["沙发就座区 (-0.8..0.8, z=0.35)", "入户门至客厅中央走廊 (x=0.6..2.6, z=0.0..1.6)"]
    )
    immutable_spatial_features: list[str] = field(
        default_factory=lambda: ["沙发位于房间中后方", "茶几位于沙发正前方", "入户门在画面左侧(世界+X)", "雨夜窗户在后方"]
    )
    reference_views: dict[str, ReferenceImageSlot] = field(default_factory=dict)
    status: str = "DRAFT"
    version: int = 1
    updated_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["reference_views"] = {k: v.to_dict() for k, v in self.reference_views.items()}
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EnvironmentProfile:
        raw_refs = data.get("reference_views") or {}
        refs = {k: ReferenceImageSlot.from_dict(v) for k, v in raw_refs.items()}
        kwargs = {k: data[k] for k in cls.__dataclass_fields__ if k in data and k != "reference_views"}
        return cls(reference_views=refs, **kwargs)

    def approved_reference_asset_ids(self) -> list[str]:
        return [
            slot.asset_id
            for slot in self.reference_views.values()
            if slot.asset_id and slot.status in ("REVIEW", "APPROVED", "LOCKED")
        ]


@dataclass
class PropProfile:
    """Prop Bible record tracking geometry, binding environment, and state transitions."""

    prop_id: str
    object_id: str
    name: str
    description: str
    dimensions: list[float] = field(default_factory=lambda: [1.0, 0.8, 0.8])
    material: str = "fabric_gray"
    environment_id: str = "ENV_001"
    initial_position: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    state_history: list[dict[str, Any]] = field(default_factory=list)
    reference_image: ReferenceImageSlot = field(
        default_factory=lambda: ReferenceImageSlot(slot="appearance_ref", label="道具外观参考图")
    )
    status: str = "DRAFT"
    version: int = 1
    updated_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["reference_image"] = self.reference_image.to_dict()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PropProfile:
        ref = ReferenceImageSlot.from_dict(data["reference_image"]) if data.get("reference_image") else ReferenceImageSlot(
            slot="appearance_ref", label="道具外观参考图"
        )
        kwargs = {k: data[k] for k in cls.__dataclass_fields__ if k in data and k != "reference_image"}
        return cls(reference_image=ref, **kwargs)


class LockViolationError(ValueError):
    """Raised when an operation attempts to mutate or overwrite a LOCKED asset without creating a new version."""


@dataclass
class CostumeProfile:
    """Costume Asset decoupled from permanent Character identity."""

    costume_id: str
    character_id: str
    name: str
    description: str
    outfit: str = ""
    shoes: str = ""
    accessories: str = ""
    primary_colors: list[str] = field(default_factory=list)
    reference_images: list[str] = field(default_factory=list)
    status: str = "DRAFT"
    version: int = 1
    locked: bool = False
    parent_asset_id: str | None = None
    creation_time: str = field(default_factory=_utc_now)
    updated_time: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CostumeProfile:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class SpatialProfile:
    """Fixed 3D Spatial Asset for an Environment (world coordinates, doors, windows, furniture, camera zones)."""

    spatial_id: str
    environment_id: str
    description: str
    world_coordinate_system: str = "AVFS_Y_UP_METERS"
    dimensions: list[float] = field(default_factory=lambda: [8.0, 3.0, 8.0])
    doors_and_windows: str = ""
    furniture_positions: dict[str, list[float]] = field(default_factory=dict)
    prop_initial_positions: dict[str, list[float]] = field(default_factory=dict)
    camera_zones: list[str] = field(default_factory=list)
    reference_images: list[str] = field(default_factory=list)
    status: str = "DRAFT"
    version: int = 1
    locked: bool = False
    parent_asset_id: str | None = None
    creation_time: str = field(default_factory=_utc_now)
    updated_time: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpatialProfile:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class VisualStyleProfile:
    """Lighting & Visual Style Asset for project-wide cinematic consistency."""

    style_id: str
    name: str
    description: str
    lighting_scheme: str = "室内暖黄主光源 + 窗外冷蓝雨夜环境光"
    color_grading: str = "暖琥珀高光与冷青蓝阴影对比，电影感低饱和写实"
    lens_language: str = "35mm-50mm 定焦中景与过肩镜头，稳定推拉"
    reference_images: list[str] = field(default_factory=list)
    status: str = "DRAFT"
    version: int = 1
    locked: bool = False
    parent_asset_id: str | None = None
    creation_time: str = field(default_factory=_utc_now)
    updated_time: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VisualStyleProfile:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class ProjectBible:
    """Unified Project Asset Bible managing all 6 asset categories + immutable version history."""

    project_id: str
    characters: list[CharacterProfile] = field(default_factory=list)
    environments: list[EnvironmentProfile] = field(default_factory=list)
    props: list[PropProfile] = field(default_factory=list)
    costumes: list[CostumeProfile] = field(default_factory=list)
    spatial_assets: list[SpatialProfile] = field(default_factory=list)
    visual_styles: list[VisualStyleProfile] = field(default_factory=list)
    version_history: dict[str, dict[str, Any]] = field(default_factory=dict)
    revision_log: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "characters": [c.to_dict() for c in self.characters],
            "environments": [e.to_dict() for e in self.environments],
            "props": [p.to_dict() for p in self.props],
            "costumes": [co.to_dict() for co in self.costumes],
            "spatial_assets": [sp.to_dict() for sp in self.spatial_assets],
            "visual_styles": [vs.to_dict() for vs in self.visual_styles],
            "version_history": dict(self.version_history),
            "revision_log": list(self.revision_log),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProjectBible:
        return cls(
            project_id=data["project_id"],
            characters=[CharacterProfile.from_dict(c) for c in data.get("characters", [])],
            environments=[EnvironmentProfile.from_dict(e) for e in data.get("environments", [])],
            props=[PropProfile.from_dict(p) for p in data.get("props", [])],
            costumes=[CostumeProfile.from_dict(co) for co in data.get("costumes", [])],
            spatial_assets=[SpatialProfile.from_dict(sp) for sp in data.get("spatial_assets", [])],
            visual_styles=[VisualStyleProfile.from_dict(vs) for vs in data.get("visual_styles", [])],
            version_history=dict(data.get("version_history", {})),
            revision_log=list(data.get("revision_log", [])),
        )

    def get_costume_by_id(self, cid: str) -> CostumeProfile | None:
        key = cid.strip().lower()
        return next((c for c in self.costumes if c.costume_id.lower() == key), None)

    def get_costume_for_character(self, character_id: str) -> CostumeProfile | None:
        key = character_id.strip().lower()
        matches = [c for c in self.costumes if c.character_id.lower() == key]
        return matches[-1] if matches else None

    def get_spatial_by_env(self, env_id: str) -> SpatialProfile | None:
        key = env_id.strip().lower()
        return next((s for s in self.spatial_assets if s.environment_id.lower() == key or s.spatial_id.lower() == key), None)

    def get_style_by_id(self, style_id: str) -> VisualStyleProfile | None:
        key = style_id.strip().lower()
        return next((s for s in self.visual_styles if s.style_id.lower() == key), None)

    def get_character_by_id(self, cid_or_actor: str) -> CharacterProfile | None:
        key = cid_or_actor.strip().lower()
        for c in self.characters:
            if c.character_id.lower() == key or c.actor_id.lower() == key or c.name.lower() == key:
                return c
        return None

    def get_environment_by_id(self, eid_or_scene: str) -> EnvironmentProfile | None:
        key = eid_or_scene.strip().lower()
        for e in self.environments:
            if e.environment_id.lower() == key or e.scene_id.lower() == key:
                return e
        return None

    def get_prop_by_id(self, pid_or_obj: str) -> PropProfile | None:
        key = pid_or_obj.strip().lower()
        for p in self.props:
            if p.prop_id.lower() == key or p.object_id.lower() == key:
                return p
        return None


def bible_path(project_dir: str | Path) -> Path:
    return Path(project_dir) / "bible.json"


def load_bible(project_dir: str | Path, project_id: str | None = None) -> ProjectBible | None:
    path = bible_path(project_dir)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if project_id and not data.get("project_id"):
        data["project_id"] = project_id
    return ProjectBible.from_dict(data)


def save_bible(project_dir: str | Path, bible: ProjectBible) -> Path:
    path = bible_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bible.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _default_character_slots() -> dict[str, ReferenceImageSlot]:
    labels = {
        "front_full": "正面全身参考图",
        "side_view": "侧面参考图",
        "back_view": "背面参考图",
        "face_closeup": "面部近景参考图",
        "expression_sheet": "标准表情参考图",
    }
    return {slot: ReferenceImageSlot(slot=slot, label=labels[slot]) for slot in CHARACTER_REFERENCE_SLOTS}


def _default_environment_slots() -> dict[str, ReferenceImageSlot]:
    labels = {
        "wide_establishing": "环境整体广角图",
        "primary_camera_angle": "主要摄影方向参考图",
        "spatial_layout": "空间布局参考图",
    }
    return {slot: ReferenceImageSlot(slot=slot, label=labels[slot]) for slot in ENVIRONMENT_REFERENCE_SLOTS}


def _build_character_defaults(
    *,
    char_id: str,
    actor_id: str,
    name: str,
    marker: dict[str, str],
) -> CharacterProfile:
    low = actor_id.lower()
    if low in ("maya", "anna", "elena"):
        return CharacterProfile(
            character_id=char_id,
            actor_id=actor_id,
            name=name,
            age="27岁",
            gender="女",
            height="166cm",
            build="纤细匀称",
            hairstyle="微卷及肩长发",
            hair_color="深栗棕色",
            outfit="米白色针织毛衣、浅卡其休闲长裤",
            shoes="棕色低跟短靴",
            accessories="细银色项链",
            primary_colors=["米白", "浅卡其"],
            personality="敏感细腻、外冷内柔",
            temperament="克制而有故事感",
            signature_features=["微卷及肩栗棕发", "右眉尾小痣"],
            immutable_identity_features=["鹅蛋脸型", "深棕色杏眼", "微卷及肩栗棕发", "166cm身高比例"],
            costume_variants={"default": "米白色针织毛衣、浅卡其休闲长裤", "rainy_evening": "米白色针织毛衣、深灰居家披肩"},
            current_outfit_state="default",
            temporary_state="刚回到客厅，神情微沉",
            system_marker_color=marker["hex"],
            system_marker_color_name=marker["name"],
            reference_sheets=_default_character_slots(),
        )
    if low in ("liam", "david", "alex"):
        return CharacterProfile(
            character_id=char_id,
            actor_id=actor_id,
            name=name,
            age="30岁",
            gender="男",
            height="181cm",
            build="修长结实",
            proportions="8头身标准写实比例",
            face_shape="轮廓分明的方圆脸",
            skin_tone="自然小麦色",
            facial_features="眉骨立体、目光沉稳",
            eyes="深灰褐色双眼，眼神专注",
            eyebrows="浓密剑眉",
            nose="高挺直鼻",
            mouth="唇线清晰",
            hairstyle="微湿利落短碎发",
            hair_color="自然黑发",
            outfit="深藏青防水长风衣、深灰高领针织衫、黑色长裤",
            shoes="黑色皮靴",
            accessories="黑色皮带腕表",
            primary_colors=["深藏青", "炭黑"],
            personality="深情稳重、行动力强",
            temperament="风尘仆仆却眼神坚定",
            signature_features=["深藏青长风衣", "利落黑短发", "左腕黑色腕表"],
            immutable_identity_features=["立体眉骨", "深灰褐色眼睛", "利落黑短发", "181cm身高比例"],
            costume_variants={"default": "深藏青防水长风衣、深灰高领针织衫、黑色长裤", "indoor_coat_off": "深灰高领针织衫、黑色长裤"},
            current_outfit_state="default",
            temporary_state="刚从雨夜走进客厅，肩头微湿",
            system_marker_color=marker["hex"],
            system_marker_color_name=marker["name"],
            reference_sheets=_default_character_slots(),
        )
    return CharacterProfile(
        character_id=char_id,
        actor_id=actor_id,
        name=name,
        system_marker_color=marker["hex"],
        system_marker_color_name=marker["name"],
        reference_sheets=_default_character_slots(),
    )


def _extract_actors_from_text(screenplay_text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    # Match "Maya:", "LIAM:", "Maya：", etc.
    for match in re.finditer(r"(?m)^\s*([A-Za-z][A-Za-z0-9_]{1,20}|[\u4e00-\u9fff]{1,6})\s*[:：]", screenplay_text):
        raw = match.group(1).strip()
        aid = raw.lower()
        if aid in ("scene", "int", "ext", "cut", "fade", "场景", "镜头", "时间"):
            continue
        if aid not in seen:
            seen.add(aid)
            found.append((aid, raw.title() if raw.isascii() else raw))
    # Also scan known character names in prose
    for cand_id, cand_name in (("maya", "Maya"), ("liam", "Liam"), ("anna", "Anna"), ("david", "David")):
        if re.search(rf"\b{cand_name}\b", screenplay_text, flags=re.IGNORECASE) and cand_id not in seen:
            seen.add(cand_id)
            found.append((cand_id, cand_name))
    if not found:
        found = [("maya", "Maya"), ("liam", "Liam")]
    return found


def _extract_props_from_text_and_scene(
    screenplay_text: str,
    scene_id: str,
    env_id: str,
    film_scene: dict[str, Any] | None,
) -> list[PropProfile]:
    props: list[PropProfile] = []
    seen_ids: set[str] = set()
    idx = 1

    # 1. From scene registry / film_scene props
    reg_scene = SCENE_REGISTRY.get(scene_id)
    raw_props = list((film_scene or {}).get("props", []))
    if not raw_props and reg_scene:
        raw_props = reg_scene.to_film_props()

    prop_names_zh = {
        "sofa": ("沙发", "三人位浅灰布艺沙发，位于客厅中后方，面朝茶几与镜头"),
        "coffee-table": ("茶几", "原木矩形低矮茶几，位于沙发正前方"),
        "coffee_table": ("茶几", "原木矩形低矮茶几，位于沙发正前方"),
        "door": ("入户门", "白色木质入户门，位于客厅右侧入口处"),
        "lamp": ("落地台灯", "暖黄光落地台灯，位于沙发左后方"),
        "window": ("雨夜玻璃窗", "临街落地玻璃窗，窗外雨水滑落"),
    }

    for p in raw_props:
        oid = p["id"]
        if oid in seen_ids:
            continue
        seen_ids.add(oid)
        zh_name, zh_desc = prop_names_zh.get(oid, (oid, f"场景道具 {oid}"))
        pos = list(p.get("position", [0.0, 0.0, 0.0]))
        dims = [1.0, 0.8, 0.8]
        mat = "standard"
        if reg_scene and oid in reg_scene.objects:
            dims = list(reg_scene.objects[oid].bounds)
            mat = reg_scene.objects[oid].material
        props.append(
            PropProfile(
                prop_id=f"PROP_{idx:03d}",
                object_id=oid,
                name=zh_name,
                description=zh_desc,
                dimensions=dims,
                material=mat,
                environment_id=env_id,
                initial_position=pos,
                state_history=[{"shot_id": "initial", "state": "placed_in_scene", "location": oid}],
            )
        )
        idx += 1

    # 2. Additional narrative props mentioned in screenplay text
    low = screenplay_text.lower()
    narrative_candidates = [
        ("window", ("window", "窗", "玻璃"), "雨夜玻璃窗", "临街落地玻璃窗，雨滴不断滑落", [1.8, 2.1, 0.15], "glass_wood", [0.0, 0.0, 2.8]),
        ("phone", ("phone", "手机"), "智能手机", "深色智能手机，屏幕微亮", [0.08, 0.01, 0.16], "glass_metal", [0.0, 0.45, -0.7]),
        ("coffee_cup", ("coffee", "cup", "mug", "咖啡杯", "茶杯"), "陶瓷咖啡杯", "温热陶瓷咖啡杯", [0.09, 0.1, 0.09], "ceramic", [0.2, 0.45, -0.7]),
    ]
    for oid, kws, name, desc, dims, mat, pos in narrative_candidates:
        if oid not in seen_ids and any(k in low for k in kws):
            seen_ids.add(oid)
            props.append(
                PropProfile(
                    prop_id=f"PROP_{idx:03d}",
                    object_id=oid,
                    name=name,
                    description=desc,
                    dimensions=dims,
                    material=mat,
                    environment_id=env_id,
                    initial_position=pos,
                    state_history=[{"shot_id": "initial", "state": "on_table" if oid in ("phone", "coffee_cup") else "fixed", "location": "coffee-table" if oid in ("phone", "coffee_cup") else "wall"}],
                )
            )
            idx += 1

    return props


def extract_bibles_from_script_or_film(
    project_id: str,
    *,
    screenplay_text: str = "",
    film: dict[str, Any] | None = None,
    existing_bible: ProjectBible | None = None,
) -> ProjectBible:
    """Extract Character, Environment, and Prop Bibles from screenplay and/or film JSON."""
    existing_chars = {c.actor_id.lower(): c for c in (existing_bible.characters if existing_bible else [])}
    existing_envs = {e.scene_id.lower(): e for e in (existing_bible.environments if existing_bible else [])}
    used_colors: set[str] = {c.system_marker_color.upper() for c in existing_chars.values()}

    # Collect actors from film first, then screenplay
    actor_pairs: list[tuple[str, str]] = []
    seen_actors: set[str] = set()
    for sc in (film or {}).get("scenes", []):
        for act in sc.get("actors", []):
            aid = str(act["id"]).strip()
            if aid.lower() not in seen_actors:
                seen_actors.add(aid.lower())
                actor_pairs.append((aid, str(act.get("display_name") or aid.title())))

    if screenplay_text.strip():
        for aid, name in _extract_actors_from_text(screenplay_text):
            if aid.lower() not in seen_actors:
                seen_actors.add(aid.lower())
                actor_pairs.append((aid, name))

    if not actor_pairs:
        actor_pairs = [("maya", "Maya"), ("liam", "Liam")]

    characters: list[CharacterProfile] = []
    for idx, (aid, name) in enumerate(actor_pairs, start=1):
        prev = existing_chars.get(aid.lower())
        if prev is not None:
            characters.append(prev)
            continue
        marker = next(
            (m for m in SYSTEM_MARKER_PALETTE if m["hex"].upper() not in used_colors),
            SYSTEM_MARKER_PALETTE[(idx - 1) % len(SYSTEM_MARKER_PALETTE)],
        )
        used_colors.add(marker["hex"].upper())
        characters.append(
            _build_character_defaults(
                char_id=f"CHAR_{idx:03d}",
                actor_id=aid,
                name=name,
                marker=marker,
            )
        )

    # Extract environments
    film_scenes = list((film or {}).get("scenes", []))
    scene_ids: list[str] = [sc["id"] for sc in film_scenes] if film_scenes else ["living_room_01"]
    environments: list[EnvironmentProfile] = []
    for idx, sid in enumerate(scene_ids, start=1):
        prev_env = existing_envs.get(sid.lower())
        if prev_env is not None:
            environments.append(prev_env)
            continue
        reg = get_scene_definition(sid) if sid in SCENE_REGISTRY else None
        env_name = "雨夜客厅" if "living_room" in sid else sid
        if "corridor" in sid:
            env_name = "公寓走廊"
        elif "street" in sid:
            env_name = "雨夜街道"
        furniture_pos = {}
        key_pos = {}
        if reg:
            for oid, obj in reg.objects.items():
                if obj.object_type.startswith("furniture"):
                    furniture_pos[oid] = list(obj.position)
                else:
                    key_pos[oid] = list(obj.position)
        environments.append(
            EnvironmentProfile(
                environment_id=f"ENV_{idx:03d}",
                scene_id=sid,
                name=env_name,
                furniture_positions=furniture_pos or {"sofa": [0.0, 0.0, 0.9], "coffee-table": [0.0, 0.0, -0.7]},
                key_prop_positions=key_pos or {"door": [2.6, 0.0, 1.6], "lamp": [-1.6, 0.0, 1.2]},
                reference_views=_default_environment_slots(),
            )
        )

    first_scene = film_scenes[0] if film_scenes else None
    props = _extract_props_from_text_and_scene(
        screenplay_text,
        environments[0].scene_id,
        environments[0].environment_id,
        first_scene,
    )

    # Extract Costume Assets (decoupled from Character identity)
    existing_costumes = {c.costume_id: c for c in (existing_bible.costumes if existing_bible else [])}
    costumes: list[CostumeProfile] = list(existing_costumes.values())
    if not costumes:
        for idx, ch in enumerate(characters, start=1):
            costumes.append(
                CostumeProfile(
                    costume_id=f"COSTUME_{idx:03d}",
                    character_id=ch.character_id,
                    name=f"{ch.name} 初始服装",
                    description=ch.outfit,
                    outfit=ch.outfit,
                    shoes=ch.shoes,
                    accessories=ch.accessories,
                    primary_colors=list(ch.primary_colors),
                )
            )

    # Extract Spatial Assets (fixed 3D coordinate/layout model per environment)
    spatial_assets: list[SpatialProfile] = list(existing_bible.spatial_assets if existing_bible else [])
    if not spatial_assets:
        for idx, env in enumerate(environments, start=1):
            spatial_assets.append(
                SpatialProfile(
                    spatial_id=f"SPATIAL_{idx:03d}",
                    environment_id=env.environment_id,
                    description=env.dimensions_and_layout,
                    doors_and_windows=env.doors_and_windows,
                    furniture_positions=dict(env.furniture_positions),
                    prop_initial_positions=dict(env.key_prop_positions),
                    camera_zones=list(env.camera_directions),
                )
            )

    # Extract Visual Style Assets
    visual_styles: list[VisualStyleProfile] = list(existing_bible.visual_styles if existing_bible else [])
    if not visual_styles:
        visual_styles.append(
            VisualStyleProfile(
                style_id="STYLE_001",
                name="雨夜写实电影风格",
                description="暖黄室内台灯与冷蓝雨夜窗外光对比，写实电影质感",
                lighting_scheme=environments[0].lighting_and_sources,
            )
        )

    return ProjectBible(
        project_id=project_id,
        characters=characters,
        environments=environments,
        props=props,
        costumes=costumes,
        spatial_assets=spatial_assets,
        visual_styles=visual_styles,
        version_history=dict(existing_bible.version_history if existing_bible else {}),
        revision_log=list(existing_bible.revision_log if existing_bible else []),
    )


def _find_impacted_shots(film: dict[str, Any] | None, *, actor_id: str | None = None, scene_id: str | None = None) -> list[str]:
    impacted: list[str] = []
    for sc in (film or {}).get("scenes", []):
        for shot in sc.get("shots", []):
            if scene_id and sc.get("id") == scene_id:
                impacted.append(shot["id"])
                continue
            if actor_id:
                chars = [str(c).lower() for c in shot.get("characters", [])]
                bindings = [str(b.get("actor_id", "")).lower() for b in shot.get("character_bindings", [])]
                if actor_id.lower() in chars or actor_id.lower() in bindings:
                    impacted.append(shot["id"])
    return list(dict.fromkeys(impacted))


def update_character_profile(
    bible: ProjectBible,
    character_id: str,
    updates: dict[str, Any],
    *,
    film: dict[str, Any] | None = None,
) -> tuple[CharacterProfile, list[str]]:
    """Update a CharacterProfile, enforcing marker color uniqueness and locked-asset warnings."""
    char = bible.get_character_by_id(character_id)
    if char is None:
        raise ValueError(f"Character '{character_id}' not found in Bible.")

    if "system_marker_color" in updates and updates["system_marker_color"]:
        new_hex = str(updates["system_marker_color"]).strip().upper()
        for other in bible.characters:
            if other.character_id != char.character_id and other.system_marker_color.upper() == new_hex:
                raise ValueError(
                    f"System marker color {new_hex} is already assigned to {other.character_id} ({other.name})."
                )
        char.system_marker_color = new_hex
        matched = next((m["name"] for m in SYSTEM_MARKER_PALETTE if m["hex"].upper() == new_hex), new_hex)
        char.system_marker_color_name = str(updates.get("system_marker_color_name") or matched)

    was_locked = char.status == "LOCKED"
    editable_fields = (
        "name",
        "age",
        "gender",
        "height",
        "build",
        "proportions",
        "face_shape",
        "skin_tone",
        "facial_features",
        "eyes",
        "eyebrows",
        "nose",
        "mouth",
        "hairstyle",
        "hair_color",
        "outfit",
        "shoes",
        "accessories",
        "primary_colors",
        "personality",
        "temperament",
        "signature_features",
        "immutable_identity_features",
        "costume_variants",
        "current_outfit_state",
        "temporary_state",
        "status",
    )
    for field_name in editable_fields:
        if field_name in updates and updates[field_name] is not None:
            setattr(char, field_name, updates[field_name])

    impacted: list[str] = []
    if was_locked:
        impacted = _find_impacted_shots(film, actor_id=char.actor_id)
        char.version += 1
        if updates.get("status") != "LOCKED":
            char.status = "REVIEW"
        bible.revision_log.append(
            {
                "timestamp": _utc_now(),
                "asset_id": char.character_id,
                "kind": "character",
                "version": char.version,
                "impacted_shots": impacted,
                "note": f"Modified previously LOCKED character {char.character_id} ({char.name}).",
            }
        )
    char.updated_at = _utc_now()
    return char, impacted


def update_environment_profile(
    bible: ProjectBible,
    environment_id: str,
    updates: dict[str, Any],
    *,
    film: dict[str, Any] | None = None,
) -> tuple[EnvironmentProfile, list[str]]:
    env = bible.get_environment_by_id(environment_id)
    if env is None:
        raise ValueError(f"Environment '{environment_id}' not found in Bible.")
    was_locked = env.status == "LOCKED"
    for field_name in (
        "name",
        "indoor_outdoor",
        "time_and_weather",
        "dimensions_and_layout",
        "walls_floor_ceiling",
        "doors_and_windows",
        "furniture_positions",
        "lighting_and_sources",
        "key_prop_positions",
        "color_palette_and_materials",
        "camera_directions",
        "actor_movement_zones",
        "immutable_spatial_features",
        "status",
    ):
        if field_name in updates and updates[field_name] is not None:
            setattr(env, field_name, updates[field_name])
    impacted: list[str] = []
    if was_locked:
        impacted = _find_impacted_shots(film, scene_id=env.scene_id)
        env.version += 1
        if updates.get("status") != "LOCKED":
            env.status = "REVIEW"
        bible.revision_log.append(
            {
                "timestamp": _utc_now(),
                "asset_id": env.environment_id,
                "kind": "environment",
                "version": env.version,
                "impacted_shots": impacted,
                "note": f"Modified previously LOCKED environment {env.environment_id} ({env.name}).",
            }
        )
    env.updated_at = _utc_now()
    return env, impacted


def update_prop_profile(
    bible: ProjectBible,
    prop_id: str,
    updates: dict[str, Any],
) -> PropProfile:
    prop = bible.get_prop_by_id(prop_id)
    if prop is None:
        raise ValueError(f"Prop '{prop_id}' not found in Bible.")
    for field_name in ("name", "description", "dimensions", "material", "initial_position", "state_history", "status"):
        if field_name in updates and updates[field_name] is not None:
            setattr(prop, field_name, updates[field_name])
    if updates.get("status") != "LOCKED" and prop.status == "LOCKED":
        prop.version += 1
        prop.status = "REVIEW"
    prop.updated_at = _utc_now()
    return prop


def lock_bible_assets(bible: ProjectBible, *, target_ids: list[str] | None = None) -> dict[str, Any]:
    """Approve and lock Character, Environment, and Prop assets."""
    targets = {t.lower() for t in target_ids} if target_ids else None
    locked_ids: list[str] = []

    for c in bible.characters:
        if targets is None or c.character_id.lower() in targets or c.actor_id.lower() in targets:
            c.status = "LOCKED"
            for slot in c.reference_sheets.values():
                if slot.asset_id and slot.status != "FAILED":
                    slot.status = "LOCKED"
            locked_ids.append(c.character_id)

    for e in bible.environments:
        if targets is None or e.environment_id.lower() in targets or e.scene_id.lower() in targets:
            e.status = "LOCKED"
            for slot in e.reference_views.values():
                if slot.asset_id and slot.status != "FAILED":
                    slot.status = "LOCKED"
            locked_ids.append(e.environment_id)

    for p in bible.props:
        if targets is None or p.prop_id.lower() in targets or p.object_id.lower() in targets:
            p.status = "LOCKED"
            if p.reference_image.asset_id and p.reference_image.status != "FAILED":
                p.reference_image.status = "LOCKED"
            locked_ids.append(p.prop_id)

    for co in bible.costumes:
        if targets is None or co.costume_id.lower() in targets or co.character_id.lower() in targets:
            co.status = "LOCKED"
            co.locked = True
            locked_ids.append(co.costume_id)

    for sp in bible.spatial_assets:
        if targets is None or sp.spatial_id.lower() in targets or sp.environment_id.lower() in targets:
            sp.status = "LOCKED"
            sp.locked = True
            locked_ids.append(sp.spatial_id)

    for vs in bible.visual_styles:
        if targets is None or vs.style_id.lower() in targets:
            vs.status = "LOCKED"
            vs.locked = True
            locked_ids.append(vs.style_id)

    return {"locked_ids": locked_ids, "count": len(locked_ids)}


def _build_character_prompt(char: CharacterProfile, slot: str) -> str:
    # Explicitly exclude system_marker_color from AI prompt so outfits are never tinted with tracking colors.
    view_desc = {
        "front_full": "front full-body character reference sheet, standing neutral pose, clean studio background",
        "side_view": "side profile full-body character reference sheet, clean studio background",
        "back_view": "back view full-body character reference sheet, clean studio background",
        "face_closeup": "cinematic facial close-up portrait, neutral soft lighting",
        "expression_sheet": "3x2 facial expression sheet (neutral, thoughtful, surprised, warm smile, worried, relieved)",
    }.get(slot, "character reference sheet")
    return (
        f"[{char.character_id}] {char.name}, {char.age}, {char.gender}, {char.height}, {char.build}. "
        f"Face: {char.face_shape}, {char.skin_tone}, {char.eyes}, {char.hairstyle} ({char.hair_color}). "
        f"Outfit: {char.outfit}, {char.shoes}, {char.accessories}. "
        f"View: {view_desc}. Consistent identity across all angles."
    )


def _build_environment_prompt(env: EnvironmentProfile, slot: str) -> str:
    view_desc = {
        "wide_establishing": "wide establishing architectural interior view showing full room spatial layout",
        "primary_camera_angle": "primary eye-level cinematic camera angle looking toward sofa and doorway",
        "spatial_layout": "top-down / three-quarter spatial layout diagram view showing furniture and door/window placement",
    }.get(slot, "environment reference")
    return (
        f"[{env.environment_id}] {env.name} ({env.indoor_outdoor}, {env.time_and_weather}). "
        f"Layout: {env.dimensions_and_layout}. Materials: {env.walls_floor_ceiling}. "
        f"Lighting: {env.lighting_and_sources}. View: {view_desc}."
    )


def generate_bible_references(
    projects_root: str | Path,
    project_id: str,
    bible: ProjectBible,
    *,
    provider_id: str = "mock",
    target_ids: list[str] | None = None,
    slots: list[str] | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    """Generate reference images for Characters, Environments, and Props and register them in UnifiedAssetRegistry."""
    root = Path(projects_root)
    proj_dir = root / project_id
    work_dir = proj_dir / "bible_renders"
    work_dir.mkdir(parents=True, exist_ok=True)
    provider = get_image_provider(provider_id, work_dir)
    reg = UnifiedAssetRegistry(root)

    targets = {t.lower() for t in target_ids} if target_ids else None
    slot_filter = set(slots) if slots else None
    generated: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    def _run_slot(
        *,
        owner_id: str,
        asset_type: str,
        slot_obj: ReferenceImageSlot,
        prompt: str,
        ref_paths: list[Path],
        aspect_ratio: str,
        color_hint: tuple[int, int, int],
        extra_meta: dict[str, Any],
    ) -> None:
        next_ver = len(slot_obj.history) + 1
        out_file = work_dir / f"{owner_id}_{slot_obj.slot}_v{next_ver}.png"
        slot_obj.status = "GENERATING"
        slot_obj.error = None
        slot_obj.job_id = job_id
        try:
            res: ImageGenerationResult = provider.generate_image(
                prompt=prompt,
                output_path=out_file,
                reference_images=ref_paths,
                aspect_ratio=aspect_ratio,
                color_hint=color_hint,
            )
            asset_id = f"bible_{project_id}_{owner_id.lower()}_{slot_obj.slot}"
            reg_asset, _ = reg.register_asset(
                asset_id=asset_id,
                name=f"{owner_id}_{slot_obj.slot}",
                asset_type=asset_type,
                media_type="image",
                source="mock_generated" if res.is_mock else "ai_generated",
                source_path=res.output_path,
                allow_new_version=True,
                metadata={
                    **extra_meta,
                    "project_id": project_id,
                    "slot": slot_obj.slot,
                    "provider_id": res.provider_id,
                    "model": res.model,
                    "job_id": job_id,
                    "prompt_used": res.prompt,
                    "is_mock": res.is_mock,
                    "is_real_generated": res.is_real_generated,
                    "reference_mode": res.reference_mode,
                    "actual_reference_inputs": res.actual_reference_inputs,
                },
            )
            slot_obj.asset_id = reg_asset.asset_id
            slot_obj.version = reg_asset.version
            slot_obj.status = "REVIEW"
            slot_obj.provider_id = res.provider_id
            slot_obj.model = res.model
            slot_obj.job_id = job_id
            slot_obj.is_mock = res.is_mock
            slot_obj.is_real_generated = res.is_real_generated
            slot_obj.prompt_used = res.prompt
            slot_obj.history.append(
                {
                    "version": reg_asset.version,
                    "asset_id": reg_asset.asset_id,
                    "provider_id": res.provider_id,
                    "model": res.model,
                    "job_id": job_id,
                    "prompt_used": res.prompt,
                    "is_mock": res.is_mock,
                    "is_real_generated": res.is_real_generated,
                    "created_at": _utc_now(),
                }
            )
            generated.append(
                {
                    "owner_id": owner_id,
                    "slot": slot_obj.slot,
                    "asset_id": reg_asset.asset_id,
                    "version": reg_asset.version,
                    "model": res.model,
                    "job_id": job_id,
                    "is_real_generated": res.is_real_generated,
                }
            )
        except Exception as exc:
            slot_obj.status = "FAILED"
            slot_obj.error = str(exc)
            slot_obj.is_real_generated = False
            failed.append({"owner_id": owner_id, "slot": slot_obj.slot, "error": str(exc)})

    for char in bible.characters:
        if targets and char.character_id.lower() not in targets and char.actor_id.lower() not in targets:
            continue
        if char.status == "LOCKED":
            raise LockViolationError(
                f"Character {char.character_id} v{char.version} is LOCKED. Create a new version before regenerating references."
            )
        char.status = "GENERATING"
        anchor_paths: list[Path] = []
        for sname in CHARACTER_REFERENCE_SLOTS:
            if slot_filter and sname not in slot_filter:
                continue
            slot_obj = char.reference_sheets.setdefault(sname, ReferenceImageSlot(slot=sname, label=sname))
            _run_slot(
                owner_id=char.character_id,
                asset_type="character_reference",
                slot_obj=slot_obj,
                prompt=_build_character_prompt(char, sname),
                ref_paths=anchor_paths,
                aspect_ratio="3:4",
                color_hint=_hex_to_rgb(char.system_marker_color),
                extra_meta={"character_id": char.character_id, "actor_id": char.actor_id, "name": char.name},
            )
            if slot_obj.asset_id and slot_obj.status != "FAILED":
                anchor_paths.append(reg.resolve_storage_path(slot_obj.asset_id))
        statuses = {s.status for s in char.reference_sheets.values()}
        char.status = "FAILED" if "FAILED" in statuses and not char.approved_reference_asset_ids() else "REVIEW"

    for env in bible.environments:
        if targets and env.environment_id.lower() not in targets and env.scene_id.lower() not in targets:
            continue
        env.status = "GENERATING"
        env_anchors: list[Path] = []
        for sname in ENVIRONMENT_REFERENCE_SLOTS:
            if slot_filter and sname not in slot_filter:
                continue
            slot_obj = env.reference_views.setdefault(sname, ReferenceImageSlot(slot=sname, label=sname))
            _run_slot(
                owner_id=env.environment_id,
                asset_type="environment",
                slot_obj=slot_obj,
                prompt=_build_environment_prompt(env, sname),
                ref_paths=env_anchors,
                aspect_ratio="16:9",
                color_hint=(92, 108, 128),
                extra_meta={
                    "environment_id": env.environment_id,
                    "scene_id": env.scene_id,
                    "name": env.name,
                    "dimensions_and_layout": env.dimensions_and_layout,
                    "doors_and_windows": env.doors_and_windows,
                    "furniture_positions": env.furniture_positions,
                    "key_prop_positions": env.key_prop_positions,
                    "lighting_and_sources": env.lighting_and_sources,
                    "camera_directions": env.camera_directions,
                },
            )
            if slot_obj.asset_id and slot_obj.status != "FAILED":
                env_anchors.append(reg.resolve_storage_path(slot_obj.asset_id))
        env.status = "FAILED" if not env.approved_reference_asset_ids() else "REVIEW"

    for prop in bible.props:
        if targets and prop.prop_id.lower() not in targets and prop.object_id.lower() not in targets:
            continue
        prop.status = "GENERATING"
        _run_slot(
            owner_id=prop.prop_id,
            asset_type="prop",
            slot_obj=prop.reference_image,
            prompt=f"[{prop.prop_id}] {prop.name}: {prop.description}, material={prop.material}, isolated prop reference.",
            ref_paths=[],
            aspect_ratio="1:1",
            color_hint=(136, 132, 124),
            extra_meta={"prop_id": prop.prop_id, "object_id": prop.object_id, "name": prop.name},
        )
        prop.status = "FAILED" if prop.reference_image.status == "FAILED" else "REVIEW"

    save_bible(proj_dir, bible)
    return {
        "provider_id": provider.provider_id,
        "generated": generated,
        "failed": failed,
        "readiness": check_bible_readiness(bible),
    }


def check_bible_readiness(bible: ProjectBible | None) -> dict[str, Any]:
    """Summarize whether Character and Environment Bibles are ready for storyboard generation."""
    if bible is None:
        return {
            "has_bible": False,
            "ready_for_storyboard": False,
            "characters_total": 0,
            "characters_with_refs": 0,
            "characters_locked": 0,
            "environments_total": 0,
            "environments_with_refs": 0,
            "environments_locked": 0,
            "props_total": 0,
            "props_locked": 0,
            "missing": ["Character Bible", "Environment Bible"],
        }

    chars_with_refs = sum(1 for c in bible.characters if len(c.approved_reference_asset_ids()) > 0)
    chars_locked = sum(1 for c in bible.characters if c.status == "LOCKED")
    envs_with_refs = sum(1 for e in bible.environments if len(e.approved_reference_asset_ids()) > 0)
    envs_locked = sum(1 for e in bible.environments if e.status == "LOCKED")
    props_locked = sum(1 for p in bible.props if p.status == "LOCKED")

    missing: list[str] = []
    if not bible.characters:
        missing.append("Character Bible")
    elif chars_with_refs < len(bible.characters):
        missing.append("Character Reference Images")
    if not bible.environments:
        missing.append("Environment Bible")
    elif envs_with_refs < len(bible.environments):
        missing.append("Environment Reference Images")

    return {
        "has_bible": True,
        "ready_for_storyboard": len(bible.characters) > 0 and len(bible.environments) > 0 and len(missing) == 0,
        "characters_total": len(bible.characters),
        "characters_with_refs": chars_with_refs,
        "characters_locked": chars_locked,
        "environments_total": len(bible.environments),
        "environments_with_refs": envs_with_refs,
        "environments_locked": envs_locked,
        "props_total": len(bible.props),
        "props_locked": props_locked,
        "missing": missing,
    }


def analyze_asset_impact(
    bible: ProjectBible,
    film: dict[str, Any] | None,
    asset_id: str,
    *,
    keyframe_plans: list[dict[str, Any]] | None = None,
    video_jobs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Find all scenes, shots, keyframes, and video jobs referencing an asset."""
    key = asset_id.strip().upper()
    scenes_hit: list[str] = []
    shots_hit: list[str] = []
    for sc in (film or {}).get("scenes", []):
        sid = sc["id"]
        for sh in sc.get("shots", []):
            hit = False
            if str(sh.get("environment") or "").upper() == key:
                hit = True
            if str((sh.get("environment_binding") or {}).get("environment_id") or "").upper() == key:
                hit = True
            if str((sh.get("spatial_binding") or {}).get("spatial_id") or "").upper() == key:
                hit = True
            if str((sh.get("visual_style_binding") or {}).get("style_id") or "").upper() == key:
                hit = True
            for cb in sh.get("character_bindings") or []:
                if str(cb.get("character_id") or "").upper() == key or str(cb.get("costume_id") or "").upper() == key:
                    hit = True
            for pb in sh.get("prop_bindings") or []:
                if str(pb.get("prop_id") or "").upper() == key:
                    hit = True
            if hit:
                if sid not in scenes_hit:
                    scenes_hit.append(sid)
                if sh["id"] not in shots_hit:
                    shots_hit.append(sh["id"])

    keyframes_hit: list[str] = []
    for kp in keyframe_plans or []:
        if kp.get("shot_id") in shots_hit or str(kp.get("environment_id") or "").upper() == key:
            keyframes_hit.append(str(kp.get("shot_id")))

    videos_hit: list[str] = []
    for job in video_jobs or []:
        manifest = (job.get("input_parameters") or {}).get("asset_manifest") or {}
        if manifest.get("shot_id") in shots_hit:
            videos_hit.append(str(job.get("job_id")))

    return {
        "asset_id": asset_id,
        "impacted_scenes": scenes_hit,
        "impacted_shots": shots_hit,
        "impacted_keyframes": list(dict.fromkeys(keyframes_hit)),
        "impacted_videos": list(dict.fromkeys(videos_hit)),
    }


def create_new_asset_version(
    bible: ProjectBible,
    asset_id: str,
    updates: dict[str, Any],
    *,
    film: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Snapshot the current version of an asset into version_history and create a new version without mutating old shots."""
    key = asset_id.strip().upper()
    target_obj: Any = None
    kind = ""
    if key.startswith("CHAR_"):
        target_obj = bible.get_character_by_id(key)
        kind = "character"
    elif key.startswith("COSTUME_"):
        target_obj = bible.get_costume_by_id(key)
        kind = "costume"
    elif key.startswith("ENV_"):
        target_obj = bible.get_environment_by_id(key)
        kind = "environment"
    elif key.startswith("PROP_"):
        target_obj = bible.get_prop_by_id(key)
        kind = "prop"
    elif key.startswith("SPATIAL_"):
        target_obj = bible.get_spatial_by_env(key)
        kind = "spatial"
    elif key.startswith("STYLE_"):
        target_obj = bible.get_style_by_id(key)
        kind = "visual_style"

    if target_obj is None:
        raise ValueError(f"Asset '{asset_id}' not found in Project Bible.")

    old_ver = int(getattr(target_obj, "version", 1))
    snap_key = f"{key}:v{old_ver}"
    bible.version_history[snap_key] = target_obj.to_dict()

    for k, v in updates.items():
        if hasattr(target_obj, k) and v is not None and k not in ("version", "parent_asset_id", "character_id", "costume_id"):
            setattr(target_obj, k, v)

    target_obj.version = old_ver + 1
    if hasattr(target_obj, "parent_asset_id"):
        target_obj.parent_asset_id = snap_key
    if hasattr(target_obj, "locked"):
        target_obj.locked = False
    target_obj.status = "REVIEW"
    if hasattr(target_obj, "updated_time"):
        target_obj.updated_time = _utc_now()
    elif hasattr(target_obj, "updated_at"):
        target_obj.updated_at = _utc_now()

    impact = analyze_asset_impact(bible, film, key)
    bible.revision_log.append(
        {
            "timestamp": _utc_now(),
            "asset_id": key,
            "kind": kind,
            "old_version": old_ver,
            "new_version": target_obj.version,
            "parent_asset_id": snap_key,
            "impact": impact,
        }
    )
    return {
        "asset_id": key,
        "kind": kind,
        "old_version": old_ver,
        "new_version": target_obj.version,
        "parent_asset_id": snap_key,
        "asset": target_obj.to_dict(),
        "impact": impact,
    }


def apply_asset_upgrade_policy(
    film: dict[str, Any],
    *,
    asset_id: str,
    new_version: int,
    policy: str = "new_shots_only",
    selected_shot_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Apply explicit upgrade policy (`new_shots_only`, `upgrade_selected_shots`, `upgrade_project`) to existing shots."""
    if policy not in ("new_shots_only", "upgrade_selected_shots", "upgrade_project"):
        raise ValueError(f"Unsupported upgrade policy '{policy}'.")
    if policy == "new_shots_only":
        return {"policy": policy, "upgraded_shots": [], "needs_regeneration": []}

    key = asset_id.strip().upper()
    selected = set(selected_shot_ids or [])
    upgraded: list[str] = []
    for sc in film.get("scenes", []):
        for sh in sc.get("shots", []):
            if policy == "upgrade_selected_shots" and sh["id"] not in selected:
                continue
            touched = False
            for cb in sh.get("character_bindings") or []:
                if str(cb.get("character_id") or "").upper() == key:
                    cb["character_version"] = new_version
                    touched = True
                if str(cb.get("costume_id") or "").upper() == key:
                    cb["costume_version"] = new_version
                    touched = True
            eb = sh.get("environment_binding") or {}
            if str(eb.get("environment_id") or "").upper() == key:
                eb["environment_version"] = new_version
                touched = True
            for pb in sh.get("prop_bindings") or []:
                if str(pb.get("prop_id") or "").upper() == key:
                    pb["prop_version"] = new_version
                    touched = True
            if touched:
                sh["needs_regeneration"] = True
                upgraded.append(sh["id"])

    return {"policy": policy, "upgraded_shots": upgraded, "needs_regeneration": upgraded}


def build_asset_manifest(
    *,
    project_id: str,
    shot_id: str,
    shot: dict[str, Any],
    bible: ProjectBible | None = None,
    provider_id: str = "unknown",
    model_id: str = "unknown",
    generation_params: dict[str, Any] | None = None,
    prompt_version: str = "v1",
    global_refs: list[dict[str, Any]] | None = None,
    generation_task_id: str | None = None,
) -> dict[str, Any]:
    """Build a complete traceable AssetManifest for any shot, keyframe, image, or video generation task."""
    char_assets = [
        {
            "asset_id": cb.get("character_id"),
            "version": cb.get("character_version", 1),
            "system_marker_color": cb.get("system_marker_color"),
        }
        for cb in (shot.get("character_bindings") or [])
    ]
    costume_assets = [
        {
            "asset_id": cb.get("costume_id") or f"COSTUME_FOR_{cb.get('character_id')}",
            "version": cb.get("costume_version", 1),
            "character_id": cb.get("character_id"),
        }
        for cb in (shot.get("character_bindings") or [])
    ]
    eb = shot.get("environment_binding") or {}
    env_asset = {
        "asset_id": eb.get("environment_id") or shot.get("environment"),
        "version": eb.get("environment_version", 1),
    }
    prop_assets = [
        {
            "asset_id": pb.get("prop_id"),
            "version": pb.get("prop_version", 1),
            "state": pb.get("state"),
        }
        for pb in (shot.get("prop_bindings") or [])
    ]
    sp_bind = shot.get("spatial_binding") or {}
    vs_bind = shot.get("visual_style_binding") or {}
    return {
        "project_id": project_id,
        "shot_id": shot_id,
        "character_assets": char_assets,
        "costume_assets": costume_assets,
        "environment_asset": env_asset,
        "prop_assets": prop_assets,
        "spatial_asset": {
            "asset_id": sp_bind.get("spatial_id") or (bible.spatial_assets[0].spatial_id if bible and bible.spatial_assets else None),
            "version": sp_bind.get("spatial_version", 1),
        },
        "visual_style_asset": {
            "asset_id": vs_bind.get("style_id") or (bible.visual_styles[0].style_id if bible and bible.visual_styles else None),
            "version": vs_bind.get("style_version", 1),
        },
        "actual_input_references": list(shot.get("input_references") or []),
        "global_assets": [
            {
                "global_asset_id": r.get("global_asset_id"),
                "version_id": r.get("version_id"),
                "local_asset_id": r.get("local_asset_id"),
                "mode": r.get("mode"),
                "project_role": r.get("project_role"),
            }
            for r in (global_refs or [])
        ],
        "generation_task_id": generation_task_id,
        "provider_id": provider_id,
        "model_id": model_id,
        "generation_params": dict(generation_params or {}),
        "prompt_version": prompt_version,
    }


def publish_bible_asset_to_global(
    projects_root: str | Path,
    project_id: str,
    bible: ProjectBible,
    local_asset_id: str,
    *,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Publish a Character, Environment, Prop, Costume, or Visual Style from Project Bible to GlobalAssetLibrary."""
    from .global_assets import GlobalAssetLibrary

    root = Path(projects_root)
    lib = GlobalAssetLibrary(root)
    reg = UnifiedAssetRegistry(root)
    key = local_asset_id.strip().upper()

    file_paths: list[Path] = []
    if key.startswith("CHAR_"):
        obj = bible.get_character_by_id(key)
        if not obj:
            raise ValueError(f"Character '{local_asset_id}' not found.")
        for slot in obj.reference_sheets.values():
            if slot.asset_id and slot.status != "FAILED":
                file_paths.append(reg.resolve_storage_path(slot.asset_id))
        ver = lib.create_asset(
            asset_type="CHARACTER",
            name=obj.name,
            description=f"{obj.age} {obj.gender}, {obj.hairstyle}({obj.hair_color}), {obj.outfit}",
            metadata={"profile": obj.to_dict()},
            file_paths=file_paths,
            tags=tags or [obj.gender, obj.hair_color, "character"],
            source_project_id=project_id,
        )
    elif key.startswith("ENV_"):
        obj = bible.get_environment_by_id(key)
        if not obj:
            raise ValueError(f"Environment '{local_asset_id}' not found.")
        for slot in obj.reference_views.values():
            if slot.asset_id and slot.status != "FAILED":
                file_paths.append(reg.resolve_storage_path(slot.asset_id))
        ver = lib.create_asset(
            asset_type="ENVIRONMENT",
            name=obj.name,
            description=obj.dimensions_and_layout,
            metadata={"profile": obj.to_dict()},
            file_paths=file_paths,
            tags=tags or [obj.indoor_outdoor, obj.time_and_weather, "environment"],
            source_project_id=project_id,
        )
    elif key.startswith("PROP_"):
        obj = bible.get_prop_by_id(key)
        if not obj:
            raise ValueError(f"Prop '{local_asset_id}' not found.")
        if obj.reference_image.asset_id and obj.reference_image.status != "FAILED":
            file_paths.append(reg.resolve_storage_path(obj.reference_image.asset_id))
        ver = lib.create_asset(
            asset_type="PROP",
            name=obj.name,
            description=obj.description,
            metadata={"profile": obj.to_dict()},
            file_paths=file_paths,
            tags=tags or [obj.material, "prop"],
            source_project_id=project_id,
        )
    else:
        raise ValueError(f"Unsupported Bible asset prefix for '{local_asset_id}'.")

    link = lib.link_asset_to_project(
        project_id=project_id,
        local_asset_id=key,
        global_asset_id=ver.global_asset_id,
        version_id=ver.version_id,
        mode="REFERENCE",
    )
    return {"global_version": ver.to_dict(), "project_link": link}


def import_global_asset_into_bible(
    projects_root: str | Path,
    project_id: str,
    bible: ProjectBible,
    global_asset_id: str,
    *,
    version_id: str | None = None,
    mode: str = "REFERENCE",
    project_role: str | None = None,
) -> dict[str, Any]:
    """Import a Global Asset into a Project Bible under REFERENCE or FORK mode with role separation."""
    from .global_assets import GlobalAssetLibrary

    lib = GlobalAssetLibrary(projects_root)
    ver = lib.get_asset_version(global_asset_id, version_id)
    if ver is None:
        raise ValueError(f"Global asset '{global_asset_id}' not found.")

    local_id = ""
    if ver.asset_type == "CHARACTER":
        idx = len(bible.characters) + 1
        local_id = f"CHAR_{idx:03d}"
        prof_data = dict((ver.metadata or {}).get("profile") or {})
        marker = SYSTEM_MARKER_PALETTE[(idx - 1) % len(SYSTEM_MARKER_PALETTE)]
        if prof_data:
            prof_data["character_id"] = local_id
            prof_data["actor_id"] = prof_data.get("actor_id") or ver.name.lower()
            prof_data["system_marker_color"] = marker["hex"]
            prof_data["system_marker_color_name"] = marker["name"]
            prof_data["status"] = "APPROVED" if mode.upper() == "REFERENCE" else "REVIEW"
            cprof = CharacterProfile.from_dict(prof_data)
        else:
            cprof = _build_character_defaults(char_id=local_id, actor_id=ver.name.lower(), name=ver.name, marker=marker)
        bible.characters.append(cprof)
    elif ver.asset_type == "ENVIRONMENT":
        idx = len(bible.environments) + 1
        local_id = f"ENV_{idx:03d}"
        prof_data = dict((ver.metadata or {}).get("profile") or {})
        if prof_data:
            prof_data["environment_id"] = local_id
            prof_data["status"] = "APPROVED" if mode.upper() == "REFERENCE" else "REVIEW"
            eprof = EnvironmentProfile.from_dict(prof_data)
        else:
            eprof = EnvironmentProfile(environment_id=local_id, scene_id=f"scene_{idx:02d}", name=ver.name)
        bible.environments.append(eprof)
    elif ver.asset_type == "PROP":
        idx = len(bible.props) + 1
        local_id = f"PROP_{idx:03d}"
        prof_data = dict((ver.metadata or {}).get("profile") or {})
        if prof_data:
            prof_data["prop_id"] = local_id
            pprof = PropProfile.from_dict(prof_data)
        else:
            pprof = PropProfile(prop_id=local_id, object_id=ver.name.lower().replace(" ", "_"), name=ver.name, description=ver.description)
        bible.props.append(pprof)
    else:
        local_id = f"{ver.asset_type}_{len(bible.revision_log) + 1:03d}"

    link = lib.link_asset_to_project(
        project_id=project_id,
        local_asset_id=local_id,
        global_asset_id=ver.global_asset_id,
        version_id=ver.version_id,
        mode=mode,
        project_role=project_role,
    )
    save_bible(Path(projects_root) / project_id, bible)
    return {"local_asset_id": local_id, "project_link": link, "bible": bible.to_dict()}


def select_slot_version(
    bible: ProjectBible,
    owner_id: str,
    slot_name: str,
    version: int,
) -> ReferenceImageSlot:
    """Select a historical candidate version as the active official version for a reference slot."""
    key = owner_id.strip().upper()
    slot_obj: ReferenceImageSlot | None = None
    if key.startswith("CHAR_"):
        ch = bible.get_character_by_id(key)
        if ch:
            if ch.status == "LOCKED":
                raise LockViolationError(f"Character {key} is LOCKED; unlock or create new version first.")
            slot_obj = ch.reference_sheets.get(slot_name)
    elif key.startswith("ENV_"):
        ev = bible.get_environment_by_id(key)
        if ev:
            if ev.status == "LOCKED":
                raise LockViolationError(f"Environment {key} is LOCKED; unlock or create new version first.")
            slot_obj = ev.reference_views.get(slot_name)
    elif key.startswith("PROP_"):
        pr = bible.get_prop_by_id(key)
        if pr:
            if pr.status == "LOCKED":
                raise LockViolationError(f"Prop {key} is LOCKED; unlock or create new version first.")
            if pr.reference_image.slot == slot_name:
                slot_obj = pr.reference_image

    if slot_obj is None:
        raise ValueError(f"Reference slot '{owner_id}/{slot_name}' not found.")

    match = next((h for h in slot_obj.history if int(h.get("version", 0)) == int(version)), None)
    if match is None:
        raise ValueError(f"Version v{version} not found in history for '{owner_id}/{slot_name}'.")

    slot_obj.version = int(match["version"])
    slot_obj.asset_id = match["asset_id"]
    slot_obj.provider_id = match.get("provider_id")
    slot_obj.model = match.get("model", "")
    slot_obj.job_id = match.get("job_id")
    slot_obj.prompt_used = match.get("prompt_used", "")
    slot_obj.is_mock = bool(match.get("is_mock", False))
    slot_obj.is_real_generated = bool(match.get("is_real_generated", False))
    slot_obj.status = "APPROVED"
    return slot_obj
