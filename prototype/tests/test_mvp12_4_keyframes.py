"""MVP-12.4 High-Density Keyframe Driven Video Generation tests."""
from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.ai_director import CapabilityProfile, evaluate_shot, recommend_keyframe_layout
from avfs.assets import UnifiedAssetRegistry
from avfs.keyframe_adapter import KeyframeVideoInput, adapt_keyframe_input_for_provider
from avfs.keyframe_planner import (
    DEFAULT_TIMESTAMPS,
    build_action_preview_video,
    build_keyframe_plan,
    render_keyframe_plan,
)
from avfs.render.blender import find_blender
from avfs.server import create_server
from avfs.video_gen import GeminiVideoGenerationProvider, MockVideoGenerationProvider, RunwayVideoGenerationProvider


def _rainy_reunion_6s_film() -> dict:
    return {
        "format": "avfs-film",
        "version": 1,
        "title": "雨夜重逢",
        "fps": 24,
        "scenes": [
            {
                "id": "living_room_01",
                "duration": 6.0,
                "set": {"asset": "sets.modern_living_room", "units": "meters", "origin": "room_center"},
                "props": [
                    {"id": "sofa", "asset": "props.sofa_gray", "position": [0.0, 0.0, 0.9], "rotation": [0.0, 180.0, 0.0]},
                ],
                "actors": [
                    {
                        "id": "maya",
                        "asset": "actors.maya",
                        "display_name": "Maya",
                        "action_tracks": [
                            {"clip": "stand_up", "start": 0.0, "end": 3.0, "blend_in": 0.0, "blend_out": 0.2, "loop": False},
                            {"clip": "turn", "start": 3.0, "end": 4.8, "blend_in": 0.2, "blend_out": 0.2, "loop": False},
                            {"clip": "look_at", "start": 4.8, "end": 6.0, "blend_in": 0.2, "blend_out": 0.0, "loop": False},
                        ],
                        "keyframes": [
                            {"time": 0.0, "action": "sit", "transform": {"position": [-0.5, 0.0, 0.35], "rotation": [0, 180, 0]}},
                            {"time": 1.2, "action": "sit", "transform": {"position": [-0.5, 0.0, 0.35], "rotation": [0, 180, 0]}},
                            {"time": 3.2, "action": "stand_up", "transform": {"position": [-0.5, 0.0, 0.1], "rotation": [0, 150, 0]}},
                            {"time": 6.0, "action": "look_at", "transform": {"position": [-0.4, 0.0, 0.1], "rotation": [0, 90, 0]}, "gaze": {"target": "liam", "weight": 0.95}},
                        ],
                    },
                    {
                        "id": "liam",
                        "asset": "actors.liam",
                        "display_name": "Liam",
                        "action_tracks": [
                            {"clip": "walk", "start": 0.0, "end": 4.8, "blend_in": 0.2, "blend_out": 0.2, "loop": True},
                            {"clip": "idle", "start": 4.8, "end": 6.0, "blend_in": 0.2, "blend_out": 0.2, "loop": True},
                        ],
                        "keyframes": [
                            {"time": 0.0, "action": "walk", "transform": {"position": [2.2, 0.0, 1.2], "rotation": [0, -90, 0]}},
                            {"time": 4.8, "action": "walk", "transform": {"position": [0.8, 0.0, 0.2], "rotation": [0, -90, 0]}},
                            {"time": 6.0, "action": "idle", "transform": {"position": [0.8, 0.0, 0.2], "rotation": [0, -90, 0]}, "gaze": {"target": "maya", "weight": 0.95}},
                        ],
                    },
                ],
                "shots": [
                    {
                        "id": "shot-01-stand-turn",
                        "start": 0.0,
                        "end": 6.0,
                        "description": "Maya从沙发上站起来，转头看向走进客厅的Liam。",
                        "production_mode": "hybrid",
                        "camera": {"position": [0.0, 1.8, -3.8], "target": [0.0, 1.0, 0.4], "lens_mm": 35.0},
                    }
                ],
            }
        ],
    }


def test_keyframe_planner_uniform_action_dense_and_director_recommendation():
    film = _rainy_reunion_6s_film()
    plan = build_keyframe_plan("rainy_night", film, "shot-01-stand-turn", strategy="uniform", count=9)
    assert len(plan.keyframes) == 9
    assert tuple(kf.timestamp for kf in plan.keyframes) == DEFAULT_TIMESTAMPS
    for kf in plan.keyframes:
        assert len(kf.characters) == 2
        maya = next(c for c in kf.characters if c.actor_id == "maya")
        assert maya.role_id == "maya"
        assert len(maya.world_position) == 3
        assert len(maya.bone_pose) > 0
        assert bool(maya.head_orientation)
        assert kf.scene_state["scene_id"] == "living_room_01"
        assert kf.camera["lens_mm"] == 35.0

    # Action-dense distribution
    dense = build_keyframe_plan("rainy_night", film, "shot-01-stand-turn", strategy="action_dense", count=9)
    assert len(dense.keyframes) == 9
    assert dense.strategy == "action_dense"

    # AI Director recommendation
    shot = film["scenes"][0]["shots"][0]
    dec = evaluate_shot("living_room_01", shot)
    rec = recommend_keyframe_layout(shot, dec)
    assert rec["recommended_count"] == 9
    assert rec["recommended_strategy"] == "action_dense"
    rec_ovr = recommend_keyframe_layout(shot, dec, user_count_override=12)
    assert rec_ovr["recommended_count"] == 12
    assert rec_ovr["user_overridden"] is True


def test_provider_keyframe_adaptation_modes(tmp_path):
    kf_input = KeyframeVideoInput(
        duration=6.0,
        fps=24,
        keyframes=[{"keyframe_id": f"kf-{i+1:02d}", "timestamp": t} for i, t in enumerate(DEFAULT_TIMESTAMPS)],
        timestamps=list(DEFAULT_TIMESTAMPS),
        action_description="Maya stands up and turns toward Liam",
    )

    gm = GeminiVideoGenerationProvider(tmp_path, api_key="")
    adapted_gm = adapt_keyframe_input_for_provider(kf_input, provider_id="gemini", capabilities=gm.capabilities())
    assert adapted_gm["selected_input_mode"] == "segmented"
    assert adapted_gm["adapted_payload"]["segment_count"] == 8
    assert len(adapted_gm["adapted_payload"]["segments"][0]["reference_images"]) == 3
    assert adapted_gm["trajectory_lock_guaranteed"] is False

    rw = RunwayVideoGenerationProvider(tmp_path, api_key="")
    adapted_rw = adapt_keyframe_input_for_provider(kf_input, provider_id="runway", capabilities=rw.capabilities())
    assert adapted_rw["selected_input_mode"] == "segmented"

    # First-frame fallback when single-shot requested without multi-keyframe/video_reference
    adapted_ff = adapt_keyframe_input_for_provider(
        kf_input,
        provider_id="first_only",
        capabilities={"first_frame": "supported"},
        prefer_single_shot=True,
    )
    assert adapted_ff["selected_input_mode"] == "first_frame"
    assert adapted_ff["unsupported_warnings"]


@pytest.mark.skipif(find_blender() is None, reason="Blender executable not installed")
def test_live_blender_9_keyframes_and_6s_preview_rainy_reunion(tmp_path):
    root = tmp_path / "projects"
    film = _rainy_reunion_6s_film()
    project.create_project(root, "rainy_reunion_6s", title="雨夜重逢", film=film)

    plan = build_keyframe_plan("rainy_reunion_6s", film, "shot-01-stand-turn", strategy="uniform", count=9)
    render_keyframe_plan(root, film, plan, width=320, height=180)
    assert all(kf.asset_id for kf in plan.keyframes)

    reg = UnifiedAssetRegistry(root)
    for kf in plan.keyframes:
        p = reg.resolve_storage_path(kf.asset_id)
        assert p.is_file() and p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    # Single keyframe re-render
    render_keyframe_plan(root, film, plan, width=320, height=180, only_keyframe_id="kf-05")
    assert reg.get_asset(plan.keyframes[4].asset_id).version == 2

    # Build 6s low-quality action preview video
    prev = build_action_preview_video(root, plan, width=320, height=180)
    assert prev["frame_count"] == 9
    assert prev["preview_mode"] == "timestamp_frame_hold_preview"
    assert prev["is_true_3d_interpolation"] is False
    prev_path = reg.resolve_storage_path(prev["asset_id"])
    assert prev_path.is_file() and prev_path.stat().st_size > 1000


def test_http_keyframe_api_with_mock_video_generation(tmp_path):
    root = tmp_path / "projects"
    film = _rainy_reunion_6s_film()
    project.create_project(root, "rainy_api", title="雨夜重逢", film=film)

    srv = create_server(root, host="127.0.0.1", port=0, auth_token="tok-124")
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        headers = {"Authorization": "Bearer tok-124", "Content-Type": "application/json"}

        # Plan 9 keyframes
        req_plan = urllib.request.Request(
            f"{base}/api/projects/rainy_api/shots/shot-01-stand-turn/keyframes/plan",
            data=json.dumps({"strategy": "uniform", "count": 9}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_plan, timeout=5) as resp:
            plan_doc = json.loads(resp.read().decode("utf-8"))["plan"]
        assert len(plan_doc["keyframes"]) == 9

        # Adjust timestamp & confirm via PUT
        plan_doc["keyframes"][1]["timestamp"] = 0.8
        plan_doc["confirmed"] = True
        req_put = urllib.request.Request(
            f"{base}/api/projects/rainy_api/shots/shot-01-stand-turn/keyframes",
            data=json.dumps(plan_doc).encode("utf-8"),
            headers=headers,
            method="PUT",
        )
        with urllib.request.urlopen(req_put, timeout=5) as resp:
            saved = json.loads(resp.read().decode("utf-8"))["plan"]
        assert saved["confirmed"] is True
        assert saved["keyframes"][1]["timestamp"] == 0.8

        # Trigger Mock AI video generation from keyframe plan
        req_gen = urllib.request.Request(
            f"{base}/api/projects/rainy_api/shots/shot-01-stand-turn/keyframes/generate-video",
            data=json.dumps({"provider_id": "mock", "prompt": "Maya stands and looks at Liam", "run_async": False}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_gen, timeout=5) as resp:
            gen_res = json.loads(resp.read().decode("utf-8"))
        assert gen_res["job"]["status"] == "succeeded"
        assert gen_res["adapted"]["selected_input_mode"] == "segmented"
    finally:
        srv.shutdown()
        srv.server_close()


def test_blender_distinct_actor_colors():
    from avfs.render.blender import build_actor_render_specs

    film = _rainy_reunion_6s_film()
    specs = build_actor_render_specs(film["scenes"][0])
    assert set(specs.keys()) == {"maya", "liam"}
    c_maya = tuple(round(x, 3) for x in specs["maya"]["color"])
    c_liam = tuple(round(x, 3) for x in specs["liam"]["color"])
    assert c_maya != c_liam
