"""MVP-14 Semantic Scene Blockout Engine & Blender 4.4 Multi-Angle Rendering tests."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.assets import UnifiedAssetRegistry
from avfs.image_gen import SeedreamImageGenerationProvider
from avfs.render.blender import find_blender
from avfs.scene_blockout_render import render_semantic_scene_references
from avfs.semantic_scene import (
    SemanticObject,
    SemanticScene,
    SpatialRelation,
    compose_semantic_scene,
    create_new_semantic_scene_version,
    export_scene_references_for_provider,
    solve_spatial_relations,
    validate_semantic_scene,
)
from avfs.server import create_server
from test_do_you_remember_6s import EXAMPLE_FILM_PATH, build_do_you_remember_bible


def test_semantic_schema_relations_custom_prop_and_validator():
    film = json.loads(EXAMPLE_FILM_PATH.read_text(encoding="utf-8"))
    bible = build_do_you_remember_bible("sem_unit")
    scene = compose_semantic_scene("sem_unit", film=film, bible=bible, screenplay_text="女主拿着旧戒指坐在沙发上，男主坐在对面。")

    types = {o.semantic_type for o in scene.objects}
    assert {"sofa", "coffee_table", "floor_lamp", "character", "ring", "floor", "wall"}.issubset(types)

    # Custom prop support
    custom = SemanticObject(
        object_id="PROP_CUSTOM_001",
        semantic_type="custom_prop",
        display_name="水晶花瓶",
        category="prop",
        position=[0.1, 0.45, -0.35],
        dimensions=[0.12, 0.25, 0.12],
    )
    custom.refresh_bounds()
    scene.objects.append(custom)

    # JSON round-trip
    restored = SemanticScene.from_dict(scene.to_dict())
    assert len(restored.objects) == len(scene.objects)
    assert len(restored.cameras) == 3

    # Solve sitting_on / between / facing
    sofa = restored.get_object("FUR_001")
    table = restored.get_object("FUR_002")
    ch1 = restored.get_object("CHAR_001")
    ch2 = restored.get_object("CHAR_002")
    assert sofa and table and ch1 and ch2
    restored.relations = [
        SpatialRelation("sitting_on", ch1.object_id, sofa.object_id, anchor_name="SofaSeatLeft"),
        SpatialRelation("sitting_on", ch2.object_id, sofa.object_id, anchor_name="SofaSeatRight"),
        SpatialRelation("in_front_of", table.object_id, sofa.object_id),
        SpatialRelation("facing", ch1.object_id, ch2.object_id),
        SpatialRelation("facing", ch2.object_id, ch1.object_id),
        SpatialRelation("reaching_toward", ch1.object_id, ch2.object_id),
    ]
    solve_spatial_relations(restored)
    val = validate_semantic_scene(restored)
    assert val["summary"]["FAIL"] == 0

    # Inject collision & bad facing -> validator must FAIL
    ch1.rotation = [0.0, -90.0, 0.0]  # facing away
    bad_val = validate_semantic_scene(restored)
    assert bad_val["summary"]["FAIL"] >= 1


@pytest.mark.skipif(find_blender() is None, reason="Blender 4.4 executable not installed")
def test_live_blender_do_you_remember_3_cameras_lock_and_exporter(tmp_path):
    root = tmp_path / "sem_blender"
    film = json.loads(EXAMPLE_FILM_PATH.read_text(encoding="utf-8"))
    project.create_project(root, "do_you_remember", title="你还记得吗？", film=film)
    bible = build_do_you_remember_bible("do_you_remember")

    scene = compose_semantic_scene("do_you_remember", film=film, bible=bible, screenplay_text="旧戒指 客厅")
    res = render_semantic_scene_references(root, "do_you_remember", scene, width=480, height=270)
    refs = res["reference_assets"]
    for key in ("top_down", "cam_front_wide", "cam_side_twoshot", "object_atlas", "semantic_mask", "depth_map", "object_id_pass"):
        assert key in refs
        p = UnifiedAssetRegistry(root).resolve_storage_path(refs[key])
        assert p.is_file() and p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    # Provider adapter honesty check (Seedream has no depth_control -> marked unsupported)
    sd = SeedreamImageGenerationProvider(tmp_path, api_key="")
    adapted = export_scene_references_for_provider(scene, provider_id="seedream", capabilities=sd.capabilities())
    assert adapted["scene_id"] == "living_room_01"
    assert adapted["scene_version"] == 1
    assert "depth_map" in adapted["unsupported_controls"]
    assert adapted["strict_spatial_lock_guaranteed"] is False

    # Lock & create new version
    scene.locked = True
    v2 = create_new_semantic_scene_version(root / "do_you_remember", scene)
    assert v2.version == 2
    assert v2.parent_version == 1
    assert (root / "do_you_remember" / "semantic_scene_v1.json").is_file()


def test_http_semantic_scene_endpoints(tmp_path):
    root = tmp_path / "sem_http"
    film = json.loads(EXAMPLE_FILM_PATH.read_text(encoding="utf-8"))
    project.create_project(root, "do_you_remember", title="你还记得吗？", film=film)

    srv = create_server(host="127.0.0.1", port=0, projects_root=root, auth_token="tok-14")
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Authorization": "Bearer tok-14", "Content-Type": "application/json"}

    def _req(method: str, path: str, data: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(data or {}).encode("utf-8") if method != "GET" else None,
            headers=headers,
            method=method,
        )
        with opener.open(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        comp = _req("POST", "/api/projects/do_you_remember/semantic-scene/compose", {})
        assert comp["scene"]["scene_id"] == "living_room_01"
        assert comp["validation"]["summary"]["FAIL"] == 0

        _req("PUT", "/api/projects/do_you_remember/semantic-scene/objects/FUR_002", {"position": [0.0, 0.0, -0.3]})
        _req("POST", "/api/projects/do_you_remember/semantic-scene/lock", {})

        # Locked scene blocks direct object edit
        with pytest.raises(urllib.error.HTTPError) as exc:
            _req("PUT", "/api/projects/do_you_remember/semantic-scene/objects/FUR_002", {"position": [1.0, 0.0, 0.0]})
        assert exc.value.code == 400

        nv = _req("POST", "/api/projects/do_you_remember/semantic-scene/new-version", {})
        assert nv["scene"]["version"] == 2
    finally:
        srv.shutdown()
        srv.server_close()
