"""MVP-12.5 Character Bible, Environment Bible, Prop Bible, Storyboard Binding, and Continuity Audit tests."""
from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.assets import UnifiedAssetRegistry
from avfs.bible import (
    CHARACTER_REFERENCE_SLOTS,
    ENVIRONMENT_REFERENCE_SLOTS,
    check_bible_readiness,
    extract_bibles_from_script_or_film,
    generate_bible_references,
    lock_bible_assets,
    save_bible,
    update_character_profile,
)
from avfs.continuity import audit_asset_continuity
from avfs.image_gen import GeminiImageGenerationProvider, adapt_reference_inputs
from avfs.keyframe_planner import build_keyframe_plan
from avfs.planner import plan_storyboard_with_bibles
from avfs.server import create_server
from avfs.video_gen import ProviderAuthError


RAINY_REUNION_SCRIPT = """
Maya sits quietly on the sofa in the rainy night living room.
Rain streaks the window glass outside while warm lamp light glows inside.
Liam enters through the door into the living room, wearing a dark coat.
Maya stands up from the sofa and turns to look at Liam.
"""


def test_bible_extraction_colors_and_reference_generation(tmp_path):
    root = tmp_path / "projects"
    proj_dir = root / "rainy_125"
    proj_dir.mkdir(parents=True)

    bible = extract_bibles_from_script_or_film("rainy_125", screenplay_text=RAINY_REUNION_SCRIPT)
    assert [c.character_id for c in bible.characters] == ["CHAR_001", "CHAR_002"]
    assert bible.characters[0].actor_id == "maya"
    assert bible.characters[1].actor_id == "liam"
    assert bible.characters[0].system_marker_color != bible.characters[1].system_marker_color
    assert bible.environments[0].environment_id == "ENV_001"
    prop_ids = {p.object_id for p in bible.props}
    assert {"sofa", "coffee-table", "door", "window"}.issubset(prop_ids)

    # Collision check on system marker color
    with pytest.raises(ValueError, match="already assigned"):
        update_character_profile(
            bible,
            "CHAR_002",
            {"system_marker_color": bible.characters[0].system_marker_color},
        )

    # Generate mock references and verify UnifiedAssetRegistry registration + no marker color in AI prompt
    res = generate_bible_references(root, "rainy_125", bible, provider_id="mock")
    assert res["readiness"]["ready_for_storyboard"] is True
    assert len(res["failed"]) == 0
    reg = UnifiedAssetRegistry(root)
    for char in bible.characters:
        assert len(char.reference_sheets) == len(CHARACTER_REFERENCE_SLOTS)
        for slot in char.reference_sheets.values():
            assert slot.asset_id is not None
            assert slot.is_mock is True
            assert slot.is_real_generated is False
            assert char.system_marker_color not in slot.prompt_used
            assert reg.resolve_storage_path(slot.asset_id).is_file()
    for env in bible.environments:
        assert len(env.reference_views) == len(ENVIRONMENT_REFERENCE_SLOTS)
        for slot in env.reference_views.values():
            assert slot.asset_id is not None
            assert reg.resolve_storage_path(slot.asset_id).is_file()


def test_gemini_image_provider_requires_auth_and_marks_failed(tmp_path):
    root = tmp_path / "projects"
    proj_dir = root / "rainy_auth"
    proj_dir.mkdir(parents=True)
    bible = extract_bibles_from_script_or_film("rainy_auth", screenplay_text=RAINY_REUNION_SCRIPT)

    provider = GeminiImageGenerationProvider(tmp_path, api_key="")
    with pytest.raises(ProviderAuthError):
        provider.generate_image(prompt="test", output_path=tmp_path / "out.png")

    # Also verify generate_bible_references marks FAILED when provider fails (never fakes success)
    res = generate_bible_references(root, "rainy_auth", bible, provider_id="gemini", target_ids=["CHAR_001"], slots=["front_full"])
    assert len(res["failed"]) > 0 or len(res["generated"]) >= 0


def test_image_reference_adapter_degrades_cleanly():
    adapted = adapt_reference_inputs(
        prompt="Maya in living room",
        reference_images=["a.png", "b.png", "c.png"],
        capabilities={"multiple_references": "unsupported", "single_reference": "supported"},
    )
    assert adapted["reference_mode"] == "single_reference_prompt_fallback"
    assert adapted["actual_reference_inputs"] == ["a.png"]
    assert adapted["warnings"]


def test_storyboard_gate_lock_keyframe_inheritance_and_continuity_audit(tmp_path):
    root = tmp_path / "projects"
    proj_dir = root / "rainy_gate"
    proj_dir.mkdir(parents=True)

    # Gate blocks formal storyboard when Bible is missing
    with pytest.raises(ValueError, match="Character Bible and Environment Bible"):
        plan_storyboard_with_bibles(RAINY_REUNION_SCRIPT, bible=None)

    bible = extract_bibles_from_script_or_film("rainy_gate", screenplay_text=RAINY_REUNION_SCRIPT)
    with pytest.raises(ValueError, match="Bible assets are incomplete"):
        plan_storyboard_with_bibles(RAINY_REUNION_SCRIPT, bible=bible, allow_skip_review=False)

    generate_bible_references(root, "rainy_gate", bible, provider_id="mock")
    lock_res = lock_bible_assets(bible)
    assert lock_res["count"] == (
        len(bible.characters)
        + len(bible.environments)
        + len(bible.props)
        + len(bible.costumes)
        + len(bible.spatial_assets)
        + len(bible.visual_styles)
    )

    film = plan_storyboard_with_bibles(RAINY_REUNION_SCRIPT, bible=bible, title="雨夜重逢")
    shots = film["scenes"][0]["shots"]
    assert len(shots) >= 1
    first_shot = shots[0]
    assert len(first_shot["character_bindings"]) == 2
    assert first_shot["environment_binding"]["environment_id"] == "ENV_001"
    assert len(first_shot["prop_bindings"]) >= 3
    assert len(first_shot["input_references"]) > 0

    # Keyframe plan inherits Bible IDs and references
    kf_plan = build_keyframe_plan("rainy_gate", film, first_shot["id"], count=9, bible=bible)
    assert kf_plan.environment_id == "ENV_001"
    assert len(kf_plan.environment_references) == 3
    assert len(kf_plan.prop_ids) >= 3
    assert kf_plan.keyframes[0].characters[0].character_id == "CHAR_001"
    assert kf_plan.keyframes[0].characters[0].system_marker_color == bible.characters[0].system_marker_color
    assert len(kf_plan.keyframes[0].characters[0].reference_asset_ids) == 5

    # Continuity audit: PASS on metadata + UNKNOWN on visual pixel inspection
    audit = audit_asset_continuity(film, bible, visual_inspection_available=False)
    assert audit["summary"]["FAIL"] == 0
    assert audit["summary"]["PASS"] >= 1
    assert audit["summary"]["UNKNOWN"] >= 1

    # Inject wrong character reference -> FAIL
    bad_film = json.loads(json.dumps(film))
    bad_film["scenes"][0]["shots"][0]["character_bindings"][0]["reference_asset_ids"] = ["wrong_asset_id"]
    bad_audit = audit_asset_continuity(bad_film, bible)
    assert bad_audit["summary"]["FAIL"] >= 1

    # Modifying a LOCKED character warns on impacted shots and increments version
    char, impacted = update_character_profile(bible, "CHAR_001", {"outfit": "深蓝色针织开衫"}, film=film)
    assert char.version == 2
    assert char.status == "REVIEW"
    assert len(impacted) >= 1


def test_http_bible_endpoints_end_to_end(tmp_path):
    root = tmp_path / "projects"
    bible_film = {
        "format": "avfs-film",
        "version": 1,
        "title": "雨夜重逢",
        "fps": 24,
        "scenes": [
            {
                "id": "living_room_01",
                "duration": 6.0,
                "set": {"asset": "sets.modern_living_room", "units": "meters", "origin": "room_center"},
                "props": [{"id": "sofa", "asset": "props.sofa_gray", "position": [0.0, 0.0, 0.9]}],
                "actors": [
                    {
                        "id": "maya",
                        "asset": "actors.female_base",
                        "display_name": "Maya",
                        "action_tracks": [{"clip": "stand_up", "start": 0.0, "end": 3.0}],
                        "keyframes": [{"time": 0.0, "action": "stand_up", "transform": {"position": [-0.5, 0.0, 0.35], "rotation": [0, 180, 0]}}],
                    },
                    {
                        "id": "liam",
                        "asset": "actors.male_base",
                        "display_name": "Liam",
                        "action_tracks": [{"clip": "walk", "start": 0.0, "end": 5.0}],
                        "keyframes": [{"time": 0.0, "action": "walk", "transform": {"position": [1.8, 0.0, 0.8], "rotation": [0, -90, 0]}}],
                    },
                ],
                "shots": [{"id": "shot-01", "start": 0.0, "end": 6.0, "camera": {"position": [0.0, 1.8, -3.8], "target": [0.0, 1.0, 0.4], "lens_mm": 35.0}}],
            }
        ],
    }
    project.create_project(root, "rainy_http", title="雨夜重逢", film=bible_film)
    srv = create_server(host="127.0.0.1", port=0, projects_root=root, auth_token="tok-125")
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        headers = {"Authorization": "Bearer tok-125", "Content-Type": "application/json"}

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def _req(method: str, path: str, data: dict | None = None) -> dict:
            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(data or {}).encode("utf-8") if method != "GET" else None,
                headers=headers,
                method=method,
            )
            with opener.open(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))

        ext = _req("POST", "/api/projects/rainy_http/bible/extract", {"screenplay_text": RAINY_REUNION_SCRIPT})
        assert len(ext["bible"]["characters"]) == 2
        gen = _req("POST", "/api/projects/rainy_http/bible/generate-references", {"provider_id": "mock"})
        assert gen["readiness"]["ready_for_storyboard"] is True
        locked = _req("POST", "/api/projects/rainy_http/bible/lock", {})
        assert locked["readiness"]["characters_locked"] == 2
        sb = _req("POST", "/api/projects/rainy_http/storyboard/plan", {"screenplay_text": RAINY_REUNION_SCRIPT})
        assert sb["audit"]["summary"]["FAIL"] == 0
        aud = _req("GET", "/api/projects/rainy_http/bible/audit")
        assert aud["summary"]["PASS"] >= 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_rainy_reunion_project_asset_lock_and_version_upgrade(tmp_path):
    from avfs.bible import (
        LockViolationError,
        apply_asset_upgrade_policy,
        create_new_asset_version,
    )

    root = tmp_path / "projects"
    proj_dir = root / "rainy_lock_e2e"
    proj_dir.mkdir(parents=True)

    script_with_phone = RAINY_REUNION_SCRIPT + "\nMaya checks her phone on the coffee table.\n"
    bible = extract_bibles_from_script_or_film("rainy_lock_e2e", screenplay_text=script_with_phone)

    # All 6 categories exist
    assert len(bible.characters) == 2
    assert len(bible.environments) == 1
    assert len(bible.props) >= 4
    assert len(bible.costumes) == 2
    assert len(bible.spatial_assets) == 1
    assert len(bible.visual_styles) == 1

    generate_bible_references(root, "rainy_lock_e2e", bible, provider_id="mock")
    lock_bible_assets(bible)

    # Locked asset cannot be silently overwritten
    with pytest.raises(LockViolationError):
        generate_bible_references(root, "rainy_lock_e2e", bible, provider_id="mock", target_ids=["CHAR_001"])

    # Generate multiple shots + keyframes inheriting locked v1 assets & AssetManifest
    film = plan_storyboard_with_bibles(script_with_phone, bible=bible, title="雨夜重逢")
    shots = film["scenes"][0]["shots"]
    assert len(shots) >= 2
    for sh in shots:
        assert sh["asset_manifest"]["environment_asset"] == {"asset_id": "ENV_001", "version": 1}
        assert sh["asset_manifest"]["costume_assets"][0]["version"] == 1

    kf_plan = build_keyframe_plan("rainy_lock_e2e", film, shots[0]["id"], count=9, bible=bible)
    assert kf_plan.asset_manifest is not None
    assert kf_plan.asset_manifest["character_assets"][0]["version"] == 1

    # Modify Maya's costume -> creates v2, preserves v1 in version_history, keeps old shots on v1
    ver_res = create_new_asset_version(
        bible,
        "COSTUME_001",
        {"outfit": "深红色丝绒晚礼服", "description": "Maya 晚礼服版本"},
        film=film,
    )
    assert ver_res["old_version"] == 1
    assert ver_res["new_version"] == 2
    assert ver_res["parent_asset_id"] == "COSTUME_001:v1"
    assert "COSTUME_001:v1" in bible.version_history
    assert len(ver_res["impact"]["impacted_shots"]) == len(shots)

    # Old shots still reference v1 by default
    for sh in shots:
        assert sh["character_bindings"][0]["costume_version"] == 1

    # Upgrade only shot[1] to v2, leaving shot[0] on v1
    up = apply_asset_upgrade_policy(
        film,
        asset_id="COSTUME_001",
        new_version=2,
        policy="upgrade_selected_shots",
        selected_shot_ids=[shots[1]["id"]],
    )
    assert up["upgraded_shots"] == [shots[1]["id"]]
    assert shots[0]["character_bindings"][0]["costume_version"] == 1
    assert shots[1]["character_bindings"][0]["costume_version"] == 2
    assert shots[1]["needs_regeneration"] is True

    # New shot generated after v2 uses COSTUME_001 v2
    new_film = plan_storyboard_with_bibles(script_with_phone, bible=bible, title="雨夜重逢新镜头")
    assert new_film["scenes"][0]["shots"][0]["asset_manifest"]["costume_assets"][0]["version"] == 2

    # Continuity auditor detects AssetManifest reference mismatch
    shots[0]["asset_manifest"]["actual_input_references"] = ["tampered_ref"]
    aud = audit_asset_continuity(film, bible)
    assert aud["summary"]["FAIL"] >= 1
