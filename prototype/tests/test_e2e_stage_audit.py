"""Stage-level End-to-End Creation Pipeline & 6s/9-Keyframe Audit tests."""
from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.assets import UnifiedAssetRegistry
from avfs.keyframe_adapter import KeyframeVideoInput, adapt_keyframe_input_for_provider
from avfs.keyframe_planner import DEFAULT_TIMESTAMPS
from avfs.render.blender import find_blender
from avfs.server import create_server
from avfs.video_gen import GeminiVideoGenerationProvider


SCRIPT_TEXT = """
INT. LIVING ROOM - NIGHT
Maya sits quietly on the sofa in the warm-lit living room while rain falls outside the window.
Liam enters through the door wearing a dark coat.
Maya stands up from the sofa and turns to look at Liam.
"""


def test_full_e2e_user_creation_pipeline_and_failure_tracking(tmp_path):
    root = tmp_path / "e2e_studio"
    srv = create_server(host="127.0.0.1", port=0, projects_root=root, auth_token="tok-e2e")
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Authorization": "Bearer tok-e2e", "Content-Type": "application/json"}

    def _req(method: str, path: str, data: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(data or {}).encode("utf-8") if method != "GET" else None,
            headers=headers,
            method=method,
        )
        with opener.open(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        # 1. Create project & save/analyze script
        _req("POST", "/api/projects", {"project_id": "e2e_film", "title": "雨夜重逢 E2E", "kind": "film", "fps": 24})
        _req("POST", "/api/projects/e2e_film/script", {"script": SCRIPT_TEXT})
        ana_job = _req("POST", "/api/projects/e2e_film/analyze", {"script": SCRIPT_TEXT, "run_async": False})
        assert ana_job["status"] == "succeeded"

        # 2. Extract Bible, generate references (mock), and lock all assets
        ext = _req("POST", "/api/projects/e2e_film/bible/extract", {"screenplay_text": SCRIPT_TEXT})
        assert len(ext["bible"]["characters"]) == 2
        assert ext["bible"]["characters"][0]["system_marker_color"] != ext["bible"]["characters"][1]["system_marker_color"]
        gen_refs = _req("POST", "/api/projects/e2e_film/bible/generate-references", {"provider_id": "mock"})
        assert gen_refs["readiness"]["ready_for_storyboard"] is True
        locked = _req("POST", "/api/projects/e2e_film/bible/lock", {})
        assert locked["readiness"]["characters_locked"] == 2

        # 3. Generate Storyboard via /shots/generate -> must bind Bible & AssetManifest
        sb = _req("POST", "/api/projects/e2e_film/shots/generate", {})
        assert sb["shots"] >= 1
        film_doc = _req("GET", "/api/projects/e2e_film")["film"]
        first_shot = film_doc["scenes"][0]["shots"][0]
        assert len(first_shot["character_bindings"]) == 2
        assert first_shot["environment_binding"]["environment_id"] == "ENV_001"
        assert first_shot["asset_manifest"]["environment_asset"]["version"] == 1

        # 4. Plan 9 keyframes on first shot + verify 6s/9-keyframe default timestamps separately
        kf_plan = _req(
            "POST",
            f"/api/projects/e2e_film/shots/{first_shot['id']}/keyframes/plan",
            {"strategy": "uniform", "count": 9},
        )["plan"]
        assert len(kf_plan["keyframes"]) == 9
        assert kf_plan["environment_id"] == "ENV_001"
        assert kf_plan["asset_manifest"] is not None

        if find_blender() is not None:
            rendered = _req(
                "POST",
                f"/api/projects/e2e_film/shots/{first_shot['id']}/keyframes/render",
                {"width": 320, "height": 180, "build_preview": True},
            )
            reg = UnifiedAssetRegistry(root)
            for k in rendered["plan"]["keyframes"]:
                assert k["asset_id"] is not None
                assert reg.resolve_storage_path(k["asset_id"]).is_file()

        # 5. Video Provider Adapter capability honesty check (Gemini Veo without paid call)
        gm = GeminiVideoGenerationProvider(root, api_key="")
        adapted = adapt_keyframe_input_for_provider(
            KeyframeVideoInput(
                duration=6.0,
                fps=24,
                keyframes=kf_plan["keyframes"],
                timestamps=list(DEFAULT_TIMESTAMPS),
                action_description="Maya stands and turns toward Liam",
            ),
            provider_id="gemini",
            capabilities=gm.capabilities(),
        )
        assert adapted["selected_input_mode"] == "segmented"
        assert adapted["trajectory_lock_guaranteed"] is False

        # 6. Video generation job (mock) -> GenerationAttempt preserves AssetManifest
        vjob = _req(
            "POST",
            f"/api/projects/e2e_film/shots/{first_shot['id']}/keyframes/generate-video",
            {"provider_id": "mock", "run_async": False},
        )
        assert vjob["job"]["status"] == "succeeded"
        attempts = _req("GET", "/api/projects/e2e_film/generation-attempts")["attempts"]
        assert len(attempts) == 1
        assert attempts[0]["asset_manifest"]["shot_id"] == first_shot["id"]

        # 7. Failed video generation (unconfigured gemini) -> records failure_reason & asset_manifest
        fail_vjob = _req(
            "POST",
            f"/api/projects/e2e_film/shots/{first_shot['id']}/keyframes/generate-video",
            {"provider_id": "gemini", "run_async": False},
        )
        assert fail_vjob["job"]["status"] == "failed"
        attempts_after = _req("GET", "/api/projects/e2e_film/generation-attempts")["attempts"]
        assert len(attempts_after) == 2
        assert attempts_after[1]["status"] == "failed"
        assert attempts_after[1]["failure_reason"]
        assert attempts_after[1]["asset_manifest"] is not None

        # 8. Audit & Film Assembly
        audit = _req("GET", "/api/projects/e2e_film/bible/audit")
        assert audit["summary"]["FAIL"] == 0
        _req("POST", "/api/projects/e2e_film/director/plan", {})
        assembly = _req("POST", "/api/projects/e2e_film/director/execute", {"skip_unconfirmed": True, "run_async": False})
        assert assembly["status"] == "succeeded"
        assert len(assembly["output_assets"]) >= 1
    finally:
        srv.shutdown()
        srv.server_close()
