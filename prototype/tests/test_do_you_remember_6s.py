"""6-second Micro-Drama Validation: 《你还记得吗？》 (Do You Remember?)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from avfs import project
from avfs.assets import UnifiedAssetRegistry
from avfs.bible import (
    CharacterProfile,
    CostumeProfile,
    EnvironmentProfile,
    ProjectBible,
    PropProfile,
    SpatialProfile,
    VisualStyleProfile,
    generate_bible_references,
    lock_bible_assets,
    save_bible,
)
from avfs.continuity import audit_asset_continuity
from avfs.keyframe_adapter import KeyframeVideoInput, adapt_keyframe_input_for_provider
from avfs.keyframe_planner import (
    DEFAULT_TIMESTAMPS,
    build_action_preview_video,
    build_keyframe_plan,
    render_keyframe_plan,
)
from avfs.planner import bind_bibles_to_film
from avfs.render.blender import build_actor_render_specs, find_blender
from avfs.video_gen import GeminiVideoGenerationProvider

EXAMPLE_FILM_PATH = Path(__file__).resolve().parents[1] / "examples" / "do_you_remember.json"

BEAT_SEMANTICS: tuple[tuple[float, str], ...] = (
    (0.0, "0-1s: 女主低头看着手中的银色旧戒指，轻声问：「你还记得吗？」（微表情与眼神细节由AI视频生成）"),
    (0.75, "0-1s: 女主目光停留在旧戒指上，神情温柔克制"),
    (1.5, "1-2s: 男主看向旧戒指，眼神突然停住"),
    (2.25, "2-3s: 女主缓缓抬起头，直视对面男主"),
    (3.0, "3-4s: 男主伸手欲触碰旧戒指，却在半空停住（手指微动作由AI视频生成）"),
    (3.75, "3-4s: 男主悬停的手指与复杂目光交汇"),
    (4.5, "4-5s: 女主将银色旧戒指收回手心，露出淡淡的笑容"),
    (5.25, "5-6s: 女主平静微笑注视男主，男主收回手"),
    (6.0, "5-6s: 男主低声回答：「我从来没忘。」（微表情由AI视频生成）"),
)


def build_do_you_remember_bible(project_id: str) -> ProjectBible:
    char_f = CharacterProfile(
        character_id="CHAR_001",
        actor_id="female_lead",
        name="女主",
        age="27岁",
        gender="女",
        hairstyle="黑色中长发",
        hair_color="自然黑",
        outfit="米白色针织衫",
        primary_colors=["米白色"],
        personality="温柔敏感、克制深情",
        immutable_identity_features=["黑色中长发", "清秀鹅蛋脸", "温柔坚定的眼神"],
        costume_variants={"default": "米白色针织衫"},
        current_outfit_state="default",
        temporary_state="手中握着银色旧戒指",
        system_marker_color="#2563EB",
        system_marker_color_name="蓝色",
    )
    char_m = CharacterProfile(
        character_id="CHAR_002",
        actor_id="male_lead",
        name="男主",
        age="29岁",
        gender="男",
        hairstyle="短黑发",
        hair_color="自然黑",
        outfit="深灰色毛衣",
        primary_colors=["深灰色"],
        personality="内敛深沉、压抑愧疚",
        immutable_identity_features=["短黑发", "立体眉眼", "沉稳神态"],
        costume_variants={"default": "深灰色毛衣"},
        current_outfit_state="default",
        temporary_state="坐在女主对面，神情复杂",
        system_marker_color="#16A34A",
        system_marker_color_name="绿色",
    )
    from avfs.bible import _default_character_slots, _default_environment_slots

    char_f.reference_sheets = _default_character_slots()
    char_m.reference_sheets = _default_character_slots()
    env = EnvironmentProfile(
        environment_id="ENV_001",
        scene_id="living_room_01",
        name="夜晚温暖现代客厅",
        indoor_outdoor="室内",
        time_and_weather="夜晚 · 室内暖光",
        dimensions_and_layout="固定现代客厅：左侧沙发、中央茶几、左后方落地灯，男女主对坐",
        furniture_positions={"sofa": [0.0, 0.0, 1.15], "coffee-table": [0.0, 0.0, -0.35]},
        key_prop_positions={"lamp": [-1.5, 0.0, 1.4]},
        lighting_and_sources="暖黄色落地灯与室内柔光，营造亲密怀旧氛围",
        reference_views=_default_environment_slots(),
    )
    prop_ring = PropProfile(
        prop_id="PROP_001",
        object_id="old_ring",
        name="旧戒指",
        description="银色旧戒指，贯穿整个6秒镜头，微旧金属质感",
        dimensions=[0.02, 0.02, 0.02],
        material="silver_metal",
        environment_id="ENV_001",
        initial_position=[-0.7, 0.8, 0.2],
        state_history=[
            {"shot_id": "shot-01-ring-reunion", "time": "0-1s", "state": "held_open_by_female_lead", "location": "female_lead_hand"},
            {"shot_id": "shot-01-ring-reunion", "time": "3-4s", "state": "male_lead_reaches_and_pauses", "location": "female_lead_hand"},
            {"shot_id": "shot-01-ring-reunion", "time": "4-5s", "state": "retracted_into_palm", "location": "female_lead_palm"},
        ],
    )
    return ProjectBible(
        project_id=project_id,
        characters=[char_f, char_m],
        environments=[env],
        props=[prop_ring],
        costumes=[
            CostumeProfile(costume_id="COSTUME_001", character_id="CHAR_001", name="女主米白色针织衫", description="米白色针织衫", outfit="米白色针织衫"),
            CostumeProfile(costume_id="COSTUME_002", character_id="CHAR_002", name="男主深灰色毛衣", description="深灰色毛衣", outfit="深灰色毛衣"),
        ],
        spatial_assets=[
            SpatialProfile(
                spatial_id="SPATIAL_001",
                environment_id="ENV_001",
                description="现代客厅对坐布局",
                furniture_positions={"sofa": [0.0, 0.0, 1.15], "coffee-table": [0.0, 0.0, -0.35]},
                prop_initial_positions={"lamp": [-1.5, 0.0, 1.4], "old_ring": [-0.7, 0.8, 0.2]},
            )
        ],
        visual_styles=[
            VisualStyleProfile(
                style_id="STYLE_001",
                name="温暖电影感写实",
                description="夜晚温暖现代客厅，40mm中景对坐，细腻皮肤与银色戒指反光，微表情与手指动作交由AI视频生成",
            )
        ],
    )


def test_do_you_remember_6s_bible_lock_9_keyframes_and_audit(tmp_path):
    root = tmp_path / "projects"
    film = json.loads(EXAMPLE_FILM_PATH.read_text(encoding="utf-8"))
    project.create_project(root, "do_you_remember", title="你还记得吗？", film=film)

    bible = build_do_you_remember_bible("do_you_remember")
    generate_bible_references(root, "do_you_remember", bible, provider_id="mock")
    lock_bible_assets(bible)
    save_bible(root / "do_you_remember", bible)

    bound_film = bind_bibles_to_film(film, bible)
    shot = bound_film["scenes"][0]["shots"][0]
    assert shot["asset_manifest"]["environment_asset"] == {"asset_id": "ENV_001", "version": 1}
    assert len(shot["asset_manifest"]["character_assets"]) == 2
    assert shot["asset_manifest"]["prop_assets"][0]["asset_id"] == "PROP_001"

    # Distinct fixed marker colors in Blender render specs (#2563EB vs #16A34A)
    specs = build_actor_render_specs(bound_film["scenes"][0])
    assert specs["female_lead"]["color"] != specs["male_lead"]["color"]

    # 6s / 9 keyframes
    plan = build_keyframe_plan("do_you_remember", bound_film, "shot-01-ring-reunion", strategy="uniform", count=9, bible=bible)
    assert len(plan.keyframes) == 9
    assert tuple(kf.timestamp for kf in plan.keyframes) == DEFAULT_TIMESTAMPS
    assert plan.environment_id == "ENV_001"
    assert plan.prop_ids == ["PROP_001"]
    for idx, kf in enumerate(plan.keyframes):
        _, desc = BEAT_SEMANTICS[idx]
        kf.characters[0].semantic_description = desc

    if find_blender() is not None:
        render_keyframe_plan(root, bound_film, plan, width=480, height=270)
        reg = UnifiedAssetRegistry(root)
        for kf in plan.keyframes:
            assert kf.asset_id is not None
            assert reg.resolve_storage_path(kf.asset_id).is_file()
        prev = build_action_preview_video(root, plan, width=480, height=270)
        assert reg.resolve_storage_path(prev["asset_id"]).is_file()

    # Provider capability check (no paid call)
    gm = GeminiVideoGenerationProvider(root, api_key="")
    adapted = adapt_keyframe_input_for_provider(
        KeyframeVideoInput(
            duration=6.0,
            fps=24,
            keyframes=[{"keyframe_id": k.keyframe_id, "timestamp": k.timestamp} for k in plan.keyframes],
            timestamps=list(DEFAULT_TIMESTAMPS),
            action_description=shot["shot_spec"]["video_prompt"],
        ),
        provider_id="gemini",
        capabilities=gm.capabilities(),
    )
    assert adapted["selected_input_mode"] == "segmented"

    audit = audit_asset_continuity(bound_film, bible)
    assert audit["summary"]["FAIL"] == 0
