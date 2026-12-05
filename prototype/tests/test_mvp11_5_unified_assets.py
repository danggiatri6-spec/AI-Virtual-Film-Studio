import json
from pathlib import Path

import pytest

from avfs import mcp_server, project
from avfs.asset_validation import validate_film_asset_references
from avfs.assets import AssetRegistryError, UnifiedAssetRegistry
from avfs.film import load_film
from avfs.media_registry import MediaAssetRegistry
from avfs.scene_registry import register_scene_assets
from avfs.video_gen import _minimal_mp4_bytes

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def _write_dummy_png(path: Path, payload: bytes = b"png_data") -> Path:
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + payload)
    return path


def test_1_2_3_4_5_6_unified_asset_lifecycle(tmp_path):
    reg = UnifiedAssetRegistry(tmp_path)
    src1 = _write_dummy_png(tmp_path / "maya_ref_v1.png", b"v1_bytes")

    # 1. Asset registration
    a1, dup1 = reg.register_asset(
        asset_id="maya_ref",
        asset_type="character_reference",
        name="Maya Reference",
        source_path=src1,
        tags=["maya", "front"],
    )
    assert not dup1
    assert a1.version == 1
    assert a1.sha256 is not None

    # 2. Duplicate content detection (no duplicate storage)
    src_copy = _write_dummy_png(tmp_path / "maya_ref_copy.png", b"v1_bytes")
    a_dup, is_dup = reg.register_asset(
        asset_id="maya_ref_other",
        asset_type="character_reference",
        name="Maya Duplicate",
        source_path=src_copy,
    )
    assert is_dup
    assert a_dup.asset_id == "maya_ref"

    # 3. SHA-256 verification
    ver = reg.verify_asset("maya_ref")
    assert ver["valid"] is True

    # 4. Version creation and retrieval
    src2 = _write_dummy_png(tmp_path / "maya_ref_v2.png", b"v2_bytes")
    a2, dup2 = reg.register_asset(
        asset_id="maya_ref",
        asset_type="character_reference",
        name="Maya Reference",
        source_path=src2,
        allow_new_version=True,
    )
    assert not dup2
    assert a2.version == 2
    assert len(reg.get_asset_versions("maya_ref")) == 2
    assert reg.get_asset("maya_ref", version=1).sha256 != reg.get_asset("maya_ref", version=2).sha256

    # 5. Missing file detection
    stored_v1 = reg.resolve_storage_path("maya_ref", version=1)
    stored_v1.unlink()
    with pytest.raises(AssetRegistryError, match="missing on disk"):
        reg.verify_asset("maya_ref", version=1)

    # 6. Path traversal prevention
    with pytest.raises(AssetRegistryError):
        reg.get_asset("../outside")


def test_7_8_series_shared_props_sets_references_and_episode_isolation(tmp_path):
    project.create_series(
        tmp_path,
        "drama",
        title="Drama",
        library={
            "action_clips": {},
            "actors": {"maya": {"asset": "actors.female_base", "reference_set_id": "maya_ref"}},
            "props": {"lamp": {"asset": "props.floor_lamp", "transform": {"position": [-1.6, 0, 1.2]}}},
            "sets": {"living_room_01": {"asset": "sets.modern_living_room"}},
            "references": {"maya_sheet": "maya_ref"},
        },
    )
    project.create_episode(tmp_path, "drama", "ep01")
    ep_film = project.load_effective_film(tmp_path, "drama/ep01")
    # Episode inherits shared props, sets, references, and actor reference_set_id
    assert any(p["id"] == "lamp" for p in ep_film["scenes"][0]["props"])
    assert ep_film["references"]["maya_sheet"] == "maya_ref"

    # Episode-local modification does not mutate series.json
    ep_film["references"]["maya_sheet"] = "ep01_override"
    project.save_film(tmp_path, "drama/ep01", ep_film, expected_revision=1)
    series_disk = json.loads((tmp_path / "drama" / "series.json").read_text(encoding="utf-8"))
    assert series_disk["library"]["references"]["maya_sheet"] == "maya_ref"


def test_9_10_scene_and_media_registry_integration(tmp_path):
    reg = UnifiedAssetRegistry(tmp_path)
    added = register_scene_assets(reg, "living_room_01")
    assert "living_room_01" in added
    assert reg.get_asset("living_room_01").asset_type == "scene"

    mreg = MediaAssetRegistry(tmp_path)
    mp4 = tmp_path / "clip.mp4"
    mp4.write_bytes(_minimal_mp4_bytes() + b"clip_payload")
    m_asset, _ = mreg.import_media(mp4, asset_id="clip_01", duration=4.0, resolution=[1280, 720], frame_rate=24.0)
    assert reg.get_asset("clip_01").sha256 == m_asset.checksum


def test_11_asset_reference_validation_exact_paths(tmp_path):
    reg = UnifiedAssetRegistry(tmp_path)
    film = load_film(EXAMPLES_DIR / "hybrid_60s_short.json")
    res = validate_film_asset_references(film, registry=reg)
    # Missing media_asset & audio_tracks are blocking errors with exact JSON paths
    error_paths = {e["path"] for e in res["errors"]}
    assert "scenes[0].shots[2].media_asset" in error_paths
    assert "scenes[0].audio_tracks[0].media_asset" in error_paths
    # Logical DEFAULT_ASSETS fallbacks emit non-blocking warnings
    assert any("scenes[0].set.asset" == w["path"] for w in res["warnings"])


def test_12_legacy_media_registry_compatibility(tmp_path):
    # Write a legacy media_registry.json (pre-MVP-11.5 format)
    legacy_file = tmp_path / "media_store" / "old_clip.mp4"
    legacy_file.parent.mkdir(parents=True, exist_ok=True)
    legacy_file.write_bytes(_minimal_mp4_bytes() + b"legacy")
    (tmp_path / "media_registry.json").write_text(
        json.dumps(
            {
                "assets": {
                    "old_clip": {
                        "asset_id": "old_clip",
                        "file_path": "media_store/old_clip.mp4",
                        "media_type": "video",
                        "duration": 3.0,
                        "resolution": [640, 360],
                        "frame_rate": 24.0,
                        "source_type": "imported",
                        "checksum": "",
                        "metadata": {},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    reg = UnifiedAssetRegistry(tmp_path)
    asset = reg.get_asset("old_clip")
    assert asset.asset_type == "video"
    assert reg.resolve_storage_path("old_clip") == legacy_file.resolve()


def test_13_mcp_asset_tools(tmp_path):
    mcp_server.configure(tmp_path)
    src = _write_dummy_png(tmp_path / "wardrobe.png", b"coat_blue")
    reg_res = mcp_server.register_asset(
        asset_id="coat_blue",
        asset_type="wardrobe_reference",
        name="Blue Coat",
        source_path=str(src),
        tags=["wardrobe", "maya"],
    )
    assert reg_res["asset"]["version"] == 1
    assert mcp_server.get_asset("coat_blue")["name"] == "Blue Coat"
    assert mcp_server.list_assets(asset_type="wardrobe_reference")["count"] == 1
    assert mcp_server.search_assets("Blue", tags=["maya"])["count"] == 1
    assert mcp_server.validate_asset("coat_blue")["valid"] is True
    assert len(mcp_server.get_asset_versions("coat_blue")["versions"]) == 1
