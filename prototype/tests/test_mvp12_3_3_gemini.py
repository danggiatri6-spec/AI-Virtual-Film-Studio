"""MVP-12.3.3 Gemini Real Video Generation tests (Mock, Official API Simulation, and Live-Gated)."""
from __future__ import annotations

import io
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.ai_director import CapabilityProfile, evaluate_shot
from avfs.assets import UnifiedAssetRegistry
from avfs.media_registry import MediaAssetRegistry
from avfs.server import create_server
from avfs.video_gen import (
    GeminiVideoGenerationProvider,
    PROVIDER_CAPABILITY_KEYS,
    ProviderAuthError,
    ProviderRequestError,
    ProviderTimeoutError,
    _minimal_mp4_bytes,
)


class _FakeResp:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *args) -> None:
        pass


def test_gemini_capabilities_and_providers_endpoint(tmp_path):
    gm = GeminiVideoGenerationProvider(tmp_path / "gen", api_key="")
    caps = gm.capabilities()
    assert set(caps.keys()) == set(PROVIDER_CAPABILITY_KEYS)
    assert caps["multiple_references"] == "supported"
    assert caps["negative_prompt"] == "supported"
    assert caps["character_reference"] == "unknown"
    assert caps["seed"] == "unsupported"
    assert gm.model_name == "veo-3.1-fast-generate-preview"

    # Unknown character_reference is NOT treated as supported by AI Director
    profile = CapabilityProfile.detect(
        ai_video_available=True,
        ai_video_is_mock=False,
        provider_capabilities=caps,
    )
    dec = evaluate_shot(
        "living_room_01",
        {"id": "sh1", "start": 0.0, "end": 4.0, "description": "Maya sits on sofa", "input_references": ["maya_ref"]},
        capabilities=profile,
    )
    assert dec.selected_mode == "manual_review"
    assert "provider_cap:character_reference" in dec.unsupported_capabilities

    # /api/providers includes gemini without leaking secrets
    srv = create_server(tmp_path / "projects", host="127.0.0.1", port=0, auth_token="tok-gm")
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/providers",
            headers={"Authorization": "Bearer tok-gm"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        by_id = {p["provider_id"]: p for p in data["providers"]}
        assert "gemini" in by_id
        assert by_id["gemini"]["model_id"] == "veo-3.1-fast-generate-preview"
        assert "api_key" not in json.dumps(data)
    finally:
        srv.shutdown()
        srv.server_close()


def test_gemini_official_api_simulation_lifecycle(tmp_path):
    work = tmp_path / "gen_work"
    mreg = MediaAssetRegistry(tmp_path / "media")
    ref_img = tmp_path / "maya_ref.png"
    ref_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"REF_BYTES")

    # 1. Missing key -> ProviderAuthError
    gm_no_key = GeminiVideoGenerationProvider(work, api_key="")
    with pytest.raises(ProviderAuthError):
        gm_no_key.generate_video("Maya sits on the sofa in a rainy living room.")

    # 2. HTTP 403 -> ProviderAuthError
    def _auth_fail(req, timeout=30):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"error":"invalid key"}'))

    gm_403 = GeminiVideoGenerationProvider(work, api_key="bad-key", opener=_auth_fail)
    with pytest.raises(ProviderAuthError):
        gm_403.generate_video("Maya sits on the sofa.")

    # 3. Official predictLongRunning -> poll -> download -> register -> restart recovery
    op_name = "models/veo-3.1-fast-generate-preview/operations/op-rain-01"
    video_uri = "https://generativelanguage.googleapis.com/v1beta/files/rain01:download?alt=media"
    mp4_bytes = _minimal_mp4_bytes() + b"GEMINI_VEO_RAINY_REUNION_SHOT1"
    poll_calls = {"n": 0}

    def _sim_gemini(req, timeout=30):
        assert req.headers.get("X-goog-api-key") == "gm-secret-xyz"
        url = req.full_url
        if url.endswith(":predictLongRunning"):
            body = json.loads(req.data.decode("utf-8"))
            assert body["parameters"]["durationSeconds"] == 4
            assert body["parameters"]["aspectRatio"] == "16:9"
            assert len(body["instances"][0]["referenceImages"]) == 1
            return _FakeResp(json.dumps({"name": op_name}).encode("utf-8"))
        if url.endswith(op_name):
            poll_calls["n"] += 1
            if poll_calls["n"] == 1:
                return _FakeResp(json.dumps({"name": op_name, "done": False}).encode("utf-8"))
            return _FakeResp(
                json.dumps(
                    {
                        "name": op_name,
                        "done": True,
                        "response": {
                            "generateVideoResponse": {
                                "generatedSamples": [{"video": {"uri": video_uri}}]
                            }
                        },
                    }
                ).encode("utf-8")
            )
        if url == video_uri:
            return _FakeResp(mp4_bytes)
        raise AssertionError(f"Unexpected URL: {url}")

    gm = GeminiVideoGenerationProvider(
        work,
        api_key="gm-secret-xyz",
        poll_interval_s=0.01,
        poll_timeout_s=2.0,
        opener=_sim_gemini,
    )
    tid = gm.generate_video(
        "Maya 独自坐在雨夜客厅的沙发上。",
        reference_assets=["maya_ref_v1"],
        duration=4.0,
        parameters={"reference_image_paths": [str(ref_img)], "aspect_ratio": "16:9"},
    )
    assert tid == op_name
    assert gm.estimate_cost(4.0) == 0.4

    # Restart simulation: fresh instance polls existing operation name
    gm_restarted = GeminiVideoGenerationProvider(
        work,
        api_key="gm-secret-xyz",
        poll_interval_s=0.01,
        poll_timeout_s=2.0,
        opener=_sim_gemini,
    )
    st = gm_restarted.get_generation_status(tid)
    assert st["status"] == "running"

    asset = gm_restarted.retrieve_video(tid, mreg, asset_id="rainy_shot_01_gm")
    assert asset.asset_id == "rainy_shot_01_gm"
    assert mreg.resolve_asset_path("rainy_shot_01_gm").read_bytes() == mp4_bytes

    # 4. Operation error & timeout
    gm_err = GeminiVideoGenerationProvider(
        work,
        api_key="gm-secret-xyz",
        opener=lambda req, timeout=30: _FakeResp(
            json.dumps({"name": op_name, "done": True, "error": {"message": "Quota exceeded"}}).encode("utf-8")
        ),
    )
    with pytest.raises(ProviderRequestError, match="Quota exceeded"):
        gm_err.retrieve_video(tid, mreg)

    gm_timeout = GeminiVideoGenerationProvider(
        work,
        api_key="gm-secret-xyz",
        poll_interval_s=0.01,
        poll_timeout_s=0.03,
        opener=lambda req, timeout=30: _FakeResp(json.dumps({"name": op_name, "done": False}).encode("utf-8")),
    )
    with pytest.raises(ProviderTimeoutError):
        gm_timeout.retrieve_video(tid, mreg)


@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="GEMINI_API_KEY not configured; live Gemini API call blocked")
def test_live_gemini_rainy_night_reunion_single_shot(tmp_path):
    """Live Gemini Veo generation for 《雨夜重逢》 Shot 1 (gated by GEMINI_API_KEY)."""
    root = tmp_path / "projects"
    project.create_project(root, "rainy_night_reunion", title="雨夜重逢")
    mreg = MediaAssetRegistry(root)
    gm = GeminiVideoGenerationProvider(root / ".gen_work")

    tid = gm.generate_video(
        "Cinematic shot: Maya sitting alone on a sofa in a dimly lit living room on a rainy night, soft rain on window.",
        duration=4.0,
        parameters={"aspect_ratio": "16:9", "resolution_label": "720p"},
    )
    asset = gm.retrieve_video(tid, mreg, asset_id="rainy_reunion_shot_01")
    out_file = mreg.resolve_asset_path(asset.asset_id)
    assert out_file.is_file() and out_file.stat().st_size > 10000
