"""MVP-12.1 Real Creative Workflow end-to-end persistence and API tests."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from avfs.server import create_server


def _req(url: str, *, method: str = "GET", body: dict | None = None, token: str = "tok-121") -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body_txt = exc.read().decode("utf-8", errors="replace")
        raise urllib.error.HTTPError(url, exc.code, f"{exc.msg}: {body_txt}", exc.headers, None) from exc


def test_mvp12_1_full_creative_workflow_persistence(tmp_path):
    root = tmp_path / "projects"
    token = "tok-121"

    # Server session 1: create, edit, script, analyze, cast, shots
    srv1 = create_server(root, host="127.0.0.1", port=0, auth_token=token)
    port1 = srv1.server_address[1]
    t1 = threading.Thread(target=srv1.serve_forever, daemon=True)
    t1.start()
    try:
        base = f"http://127.0.0.1:{port1}"

        # 1. Create project & search
        st, _ = _req(f"{base}/api/projects", method="POST", body={"project_id": "rain_story", "title": "雨夜重逢", "kind": "film"}, token=token)
        assert st == 201
        _, listed = _req(f"{base}/api/projects?q={urllib.parse.quote('雨夜')}", token=token)
        assert len(listed["projects"]) == 1
        assert listed["projects"][0]["id"] == "rain_story"

        # 2. Update title & description
        _, updated = _req(
            f"{base}/api/projects/rain_story",
            method="PATCH",
            body={"title": "雨夜重逢（修订）", "description": "客厅重逢短剧"},
            token=token,
        )
        assert updated["title"] == "雨夜重逢（修订）"
        assert updated["description"] == "客厅重逢短剧"

        # 3. Save script & test revision conflict
        script_text = "Maya sits on the sofa.\nLiam walks toward Maya.\nMaya and Liam embrace."
        _, saved_script = _req(
            f"{base}/api/projects/rain_story/script",
            method="PUT",
            body={"script": script_text},
            token=token,
        )
        assert saved_script["script"] == script_text

        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _req(
                f"{base}/api/projects/rain_story/script",
                method="PUT",
                body={"script": "stale", "expected_revision": 999},
                token=token,
            )
        assert exc_info.value.code == 409

        # 4. Run AI script analysis via JobManager
        st, ana_job = _req(
            f"{base}/api/projects/rain_story/analyze",
            method="POST",
            body={"script": script_text, "run_async": False},
            token=token,
        )
        assert st == 202
        assert ana_job["status"] == "succeeded"

        _, ana_doc = _req(f"{base}/api/projects/rain_story/analysis", token=token)
        analysis = ana_doc["analysis"]
        assert analysis["analysis_source"] in ("rule_based", "llm")
        assert len(analysis["segments"]) == 3
        assert len(analysis["characters"]) >= 2

        # Confirm edited analysis
        analysis["confirmed"] = True
        analysis["segments"][0]["summary"] = "玛雅独自坐在客厅沙发上等待"
        _, conf_res = _req(f"{base}/api/projects/rain_story/analysis", method="PUT", body=analysis, token=token)
        assert conf_res["analysis"]["confirmed"] is True

        # 5. Register reference asset in UnifiedAssetRegistry & save cast
        st, asset_res = _req(
            f"{base}/api/projects/rain_story/assets",
            method="POST",
            body={"name": "Maya 蓝色外套参考", "asset_type": "character_reference", "description": "角色设定"},
            token=token,
        )
        assert st == 201
        aid = asset_res["asset"]["asset_id"]

        _, cast_res = _req(
            f"{base}/api/projects/rain_story/cast",
            method="PUT",
            body={
                "characters": [{"id": "maya", "name": "玛雅", "description": "穿蓝色外套", "reference_asset_ids": [aid]}],
                "scenes": [{"id": "living_room_01", "name": "客厅", "description": "温暖灯光客厅"}],
                "confirmed": True,
            },
            token=token,
        )
        assert cast_res["confirmed"] is True

        # 6. Generate shots from analysis & edit a shot description
        _, gen_res = _req(f"{base}/api/projects/rain_story/shots/generate", method="POST", body={}, token=token)
        assert gen_res["shots"] == 3

        _, shots_res = _req(f"{base}/api/projects/rain_story/shots", token=token)
        first_shot_id = shots_res["shots"][0]["shot_id"]
        assert shots_res["shots"][0]["story_beat"] == "seg-01"

        _, patch_shot = _req(
            f"{base}/api/projects/rain_story/shots/{first_shot_id}",
            method="PATCH",
            body={"description": "中景：玛雅坐在沙发上望向门口", "production_status": "ready"},
            token=token,
        )
        assert patch_shot["shot_id"] == first_shot_id

        # 7. Regenerate single shot via JobManager
        st, regen_job = _req(
            f"{base}/api/projects/rain_story/shots/{first_shot_id}/regenerate",
            method="POST",
            body={"backend": "software", "run_async": False},
            token=token,
        )
        assert st == 202
        assert regen_job["status"] == "succeeded"
    finally:
        srv1.shutdown()
        srv1.server_close()

    # Server session 2 (restart): verify all data persisted cleanly
    srv2 = create_server(root, host="127.0.0.1", port=0, auth_token=token)
    port2 = srv2.server_address[1]
    t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
    t2.start()
    try:
        base2 = f"http://127.0.0.1:{port2}"
        _, detail = _req(f"{base2}/api/projects/rain_story", token=token)
        assert detail["title"] == "雨夜重逢（修订）"
        assert detail["description"] == "客厅重逢短剧"

        _, sc = _req(f"{base2}/api/projects/rain_story/script", token=token)
        assert "Maya sits on the sofa." in sc["script"]

        _, ana = _req(f"{base2}/api/projects/rain_story/analysis", token=token)
        assert ana["analysis"]["confirmed"] is True

        _, cast = _req(f"{base2}/api/projects/rain_story/cast", token=token)
        assert cast["confirmed"] is True
        assert cast["characters"][0]["description"] == "穿蓝色外套"
        assert len(cast["project_assets"]) == 1

        _, shots = _req(f"{base2}/api/projects/rain_story/shots", token=token)
        assert shots["shots"][0]["description"] == "中景：玛雅坐在沙发上望向门口"

        # 8. Delete project
        _, deleted = _req(f"{base2}/api/projects/rain_story", method="DELETE", token=token)
        assert deleted["deleted"] is True
        _, listed2 = _req(f"{base2}/api/projects", token=token)
        assert listed2["projects"] == []
    finally:
        srv2.shutdown()
        srv2.server_close()
