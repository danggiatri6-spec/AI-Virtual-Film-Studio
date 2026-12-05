"""MVP-12.6 Global Permanent Asset Library & Cross-Project Reuse tests."""
from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.bible import (
    build_asset_manifest,
    extract_bibles_from_script_or_film,
    generate_bible_references,
    import_global_asset_into_bible,
    publish_bible_asset_to_global,
    save_bible,
)
from avfs.global_assets import GlobalAssetLibrary
from avfs.server import create_server


RAINY_SCRIPT = "Maya sits on the sofa in the rainy night living room. Liam enters through the door."


def _minimal_film(title: str) -> dict:
    return {
        "format": "avfs-film",
        "version": 1,
        "title": title,
        "fps": 24,
        "scenes": [
            {
                "id": "living_room_01",
                "duration": 6.0,
                "set": {"asset": "sets.modern_living_room", "units": "meters", "origin": "room_center"},
                "props": [
                    {"id": "sofa", "asset": "props.sofa_gray", "position": [0.0, 0.0, 0.9]},
                    {"id": "coffee-table", "asset": "props.coffee_table_wood", "position": [0.0, 0.0, -0.7]},
                ],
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


def test_global_library_cross_project_reference_fork_delete_and_backup(tmp_path):
    root = tmp_path / "studio"
    project.create_project(root, "proj_a", title="雨夜重逢 A", film=_minimal_film("雨夜重逢 A"))
    bible_a = extract_bibles_from_script_or_film("proj_a", screenplay_text=RAINY_SCRIPT, film=_minimal_film("雨夜重逢 A"))
    generate_bible_references(root, "proj_a", bible_a, provider_id="mock")
    save_bible(root / "proj_a", bible_a)

    # 1-4. Publish Maya, Liam, Living Room, Sofa, Coffee Table to Global Permanent Asset Library
    pub_maya = publish_bible_asset_to_global(root, "proj_a", bible_a, "CHAR_001", tags=["女主", "棕发"])
    pub_liam = publish_bible_asset_to_global(root, "proj_a", bible_a, "CHAR_002", tags=["男主", "短发"])
    pub_env = publish_bible_asset_to_global(root, "proj_a", bible_a, "ENV_001", tags=["客厅", "雨夜"])
    pub_sofa = publish_bible_asset_to_global(root, "proj_a", bible_a, "PROP_001", tags=["沙发"])
    pub_table = publish_bible_asset_to_global(root, "proj_a", bible_a, "PROP_002", tags=["茶几"])

    g_maya = pub_maya["global_version"]
    g_env = pub_env["global_version"]
    assert g_maya["global_asset_id"].startswith("GLOBAL_")
    assert g_maya["version_number"] == 1
    assert g_maya["content_hash"]

    lib = GlobalAssetLibrary(root)
    # Search by query, type, tags, and sort by usage_count
    assert len(lib.search_assets(query="Maya", asset_type="CHARACTER")) == 1
    assert len(lib.search_assets(tags=["雨夜"], asset_type="ENVIRONMENT")) == 1
    assert len(lib.search_assets(sort_by="usage_count")) >= 5

    # 5-8. Create Project B and reuse same global assets -> verify identical global_asset_id and version_id
    project.create_project(root, "proj_b", title="雨夜重逢 B", film=_minimal_film("雨夜重逢 B"))
    bible_b = extract_bibles_from_script_or_film("proj_b", screenplay_text="", film={"scenes": []})
    imp_maya_b = import_global_asset_into_bible(
        root,
        "proj_b",
        bible_b,
        g_maya["global_asset_id"],
        version_id=g_maya["version_id"],
        mode="FORK",
        project_role="配角",
    )
    imp_env_b = import_global_asset_into_bible(
        root,
        "proj_b",
        bible_b,
        g_env["global_asset_id"],
        version_id=g_env["version_id"],
        mode="REFERENCE",
    )
    assert imp_maya_b["project_link"]["global_asset_id"] == g_maya["global_asset_id"]
    assert imp_maya_b["project_link"]["version_id"] == g_maya["version_id"]
    assert imp_maya_b["project_link"]["project_role"] == "配角"
    assert imp_env_b["project_link"]["mode"] == "REFERENCE"

    # REFERENCE mode blocks structural mutation
    with pytest.raises(ValueError, match="FORK"):
        lib.update_project_fork(
            project_id="proj_b",
            local_asset_id=imp_env_b["local_asset_id"],
            local_overrides={"furniture_positions": {"sofa": [9, 9, 9]}},
        )

    # 9-11. Fork Maya in Project B & create new global version v2 -> Project A remains on v1 and unaffected
    lib.update_project_fork(
        project_id="proj_b",
        local_asset_id=imp_maya_b["local_asset_id"],
        local_overrides={"outfit": "黑色晚礼服"},
    )
    v2_maya = lib.create_new_version(
        g_maya["global_asset_id"],
        description="Maya 晚礼服全局新版本",
        metadata={"outfit": "黑色晚礼服"},
        source_project_id="proj_b",
    )
    assert v2_maya.version_number == 2
    assert v2_maya.parent_version_id == g_maya["version_id"]
    assert len(lib.list_versions(g_maya["global_asset_id"])) == 2

    refs_a = lib.list_project_refs("proj_a")
    maya_ref_a = next(r for r in refs_a if r["global_asset_id"] == g_maya["global_asset_id"])
    assert maya_ref_a["version_id"] == g_maya["version_id"]
    assert maya_ref_a["version_number"] == 1

    # Manifest carries global_asset_id and version_id
    manifest = build_asset_manifest(
        project_id="proj_b",
        shot_id="shot-01",
        shot={"id": "shot-01", "input_references": []},
        bible=bible_b,
        global_refs=lib.list_project_refs("proj_b"),
        generation_task_id="job-126",
    )
    assert manifest["generation_task_id"] == "job-126"
    assert any(ga["global_asset_id"] == g_maya["global_asset_id"] and ga["version_id"] == g_maya["version_id"] for ga in manifest["global_assets"])

    # 12. Delete Project A -> Global Assets and Project B remain completely intact
    project.delete_project(root, "proj_a")
    assert lib.get_asset_version(g_maya["global_asset_id"], g_maya["version_id"]) is not None
    assert len(lib.list_project_refs("proj_b")) == 2
    assert len(lib.list_project_refs("proj_a")) == 0

    # 13. Backup & Restore into a fresh directory
    backup_zip = tmp_path / "global_backup.zip"
    lib.export_backup(backup_zip)
    assert backup_zip.is_file()

    restored_root = tmp_path / "restored_studio"
    restored_lib = GlobalAssetLibrary(restored_root)
    restored_res = restored_lib.restore_backup(backup_zip)
    assert restored_res["restored"] is True
    assert restored_res["asset_count"] >= 5
    assert restored_lib.get_asset_version(g_maya["global_asset_id"], g_maya["version_id"]) is not None
    assert restored_lib.resolve_file_path(g_maya["files"][0]).is_file()


def test_http_global_asset_endpoints(tmp_path):
    root = tmp_path / "http_studio"
    project.create_project(root, "p_global", title="雨夜重逢", film=_minimal_film("雨夜重逢"))
    srv = create_server(host="127.0.0.1", port=0, projects_root=root, auth_token="tok-126")
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Authorization": "Bearer tok-126", "Content-Type": "application/json"}

    def _req(method: str, path: str, data: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(data or {}).encode("utf-8") if method != "GET" else None,
            headers=headers,
            method=method,
        )
        with opener.open(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        created = _req(
            "POST",
            "/api/global-assets",
            {
                "asset_type": "CHARACTER",
                "name": "Maya",
                "description": "雨夜女主角",
                "tags": ["女主", "棕发"],
                "source_project_id": "p_global",
            },
        )
        gid = created["asset"]["global_asset_id"]
        listed = _req("GET", "/api/global-assets?q=Maya&asset_type=CHARACTER")
        assert len(listed["assets"]) == 1
        imported = _req(
            "POST",
            "/api/projects/p_global/global-assets/import",
            {"global_asset_id": gid, "mode": "REFERENCE", "project_role": "女主角"},
        )
        assert imported["project_link"]["project_role"] == "女主角"
        refs = _req("GET", "/api/projects/p_global/global-assets")
        assert len(refs["refs"]) == 1
    finally:
        srv.shutdown()
        srv.server_close()
