"""MVP-12.2 AI Director & Hybrid Shot Production Pipeline end-to-end tests."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs.ai_director import CapabilityProfile, evaluate_shot, plan_production
from avfs.assets import UnifiedAssetRegistry
from avfs.server import create_server


def _req(url: str, *, method: str = "GET", body: dict | None = None, token: str = "tok-122") -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body_txt = exc.read().decode("utf-8", errors="replace")
        raise urllib.error.HTTPError(url, exc.code, f"{exc.msg}: {body_txt}", exc.headers, None) from exc


def test_ai_director_eight_dimensions_and_conservative_unknowns():
    caps_no_ai = CapabilityProfile(
        blender_available=True,
        facial_rig_supported=False,
        ai_video_provider_available=False,
    )
    caps_with_ai = CapabilityProfile(
        blender_available=True,
        facial_rig_supported=False,
        ai_video_provider_available=True,
        ai_video_provider_is_mock=True,
    )

    # 1. Standard deterministic blocking shot -> blender
    d_std = evaluate_shot(
        "living_room_01",
        {"id": "sh1", "start": 0.0, "end": 2.5, "description": "Maya sits on the sofa", "action_intent": "sit", "characters": ["maya"]},
        capabilities=caps_no_ai,
    )
    assert d_std.selected_mode == "blender"
    assert set(d_std.dimensions.keys()) == {
        "spatial_precision",
        "body_action_complexity",
        "facial_performance_complexity",
        "visual_complexity",
        "continuity_requirement",
        "avatar_capability",
        "provider_capability",
        "estimated_retry_cost",
    }
    assert d_std.unsupported_capabilities == []

    # 2. Unknown capability is NEVER assumed supported -> manual_review
    d_unk = evaluate_shot(
        "living_room_01",
        {"id": "sh_unk", "start": 0.0, "end": 2.0, "description": "Character performs unknown_capability:wire_fu"},
        capabilities=caps_with_ai,
    )
    assert d_unk.selected_mode == "manual_review"
    assert d_unk.requires_confirmation is True
    assert "unknown_capability:wire_fu" in d_unk.unsupported_capabilities

    # 3. Facial lip-sync without AI provider -> manual_review
    d_face_no_ai = evaluate_shot(
        "living_room_01",
        {"id": "sh_face", "start": 0.0, "end": 2.0, "description": "Close-up tears and lip-sync dialogue", "characters": ["maya", "liam"]},
        capabilities=caps_no_ai,
    )
    assert d_face_no_ai.selected_mode == "manual_review"
    assert "facial_lip_sync" in d_face_no_ai.unsupported_capabilities

    # 4. Facial/VFX + high continuity with AI provider -> hybrid + requires_confirmation
    d_hybrid = evaluate_shot(
        "living_room_01",
        {"id": "sh_hyb", "start": 0.0, "end": 2.0, "description": "Close-up tears during reunion", "characters": ["maya", "liam"]},
        capabilities=caps_with_ai,
    )
    assert d_hybrid.selected_mode == "hybrid"
    assert d_hybrid.requires_confirmation is True
    assert d_hybrid.degraded_constraints

    # 5. User override honored
    d_ovr = evaluate_shot(
        "living_room_01",
        {"id": "sh_ovr", "start": 0.0, "end": 2.0, "description": "Maya walks"},
        capabilities=caps_with_ai,
        user_override="ai_video",
    )
    assert d_ovr.selected_mode == "ai_video"
    assert d_ovr.user_override == "ai_video"


def test_e2e_four_shot_hybrid_drama_production_loop(tmp_path):
    """End-to-end 4-shot short drama: Script -> Shots -> AI Director -> Hybrid Execution -> Video Asset."""
    root = tmp_path / "projects"
    token = "tok-122"
    srv = create_server(root, host="127.0.0.1", port=0, auth_token=token)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        st, _ = _req(f"{base}/api/projects", method="POST", body={"project_id": "reunion_4shots", "title": "重逢四镜", "kind": "film"}, token=token)
        assert st == 201

        script = (
            "Maya sits on the sofa.\n"
            "Liam walks toward Maya.\n"
            "Maya looks at Liam with tears.\n"
            "Maya and Liam embrace."
        )
        _req(f"{base}/api/projects/reunion_4shots/script", method="PUT", body={"script": script}, token=token)
        _, ana_job = _req(f"{base}/api/projects/reunion_4shots/analyze", method="POST", body={"script": script, "run_async": False}, token=token)
        assert ana_job["status"] == "succeeded"

        _, gen_shots = _req(f"{base}/api/projects/reunion_4shots/shots/generate", method="POST", body={}, token=token)
        assert gen_shots["shots"] == 4

        # Run AI Director plan
        _, plan_res = _req(f"{base}/api/projects/reunion_4shots/director/plan", method="POST", body={"ai_video_available": True}, token=token)
        decisions = plan_res["plan"]["decisions"]
        assert len(decisions) == 4
        # Shot 3 ("tears") triggers hybrid or ai_video
        modes = [d["selected_mode"] for d in decisions]
        assert any(m in ("hybrid", "ai_video") for m in modes)
        assert "blender" in modes

        # Override shot 2 to ai_video and confirm shot 3
        shot2_id = decisions[1]["shot_id"]
        _, ovr_res = _req(
            f"{base}/api/projects/reunion_4shots/director/plan/shots/{shot2_id}",
            method="PATCH",
            body={"user_override": "ai_video", "confirmed": True},
            token=token,
        )
        assert ovr_res["decision"]["selected_mode"] == "ai_video"

        # Execute full production plan via JobManager (film_assembly)
        st, exec_job = _req(
            f"{base}/api/projects/reunion_4shots/director/execute",
            method="POST",
            body={"backend": "software", "mode": "preview", "run_async": False},
            token=token,
        )
        assert st == 202
        assert exec_job["status"] == "succeeded"
        assert len(exec_job["output_assets"]) == 1

        # Verify output asset registered in UnifiedAssetRegistry
        reg = UnifiedAssetRegistry(root)
        out_asset = reg.get_asset(exec_job["output_assets"][0])
        assert out_asset.asset_type == "video"
        assert out_asset.media_type == "video"

        # Verify shots updated to completed
        _, shots_after = _req(f"{base}/api/projects/reunion_4shots/shots", token=token)
        assert all(s["production_status"] == "completed" for s in shots_after["shots"])
    finally:
        srv.shutdown()
        srv.server_close()
