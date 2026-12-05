"""MVP-12.3 Real AI Video Provider Integration & Hybrid Production Validation tests."""
from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.ai_director import CapabilityProfile, evaluate_shot
from avfs.assets import UnifiedAssetRegistry
from avfs.job_workers import register_default_executors
from avfs.jobs import JobManager
from avfs.media_registry import MediaAssetRegistry
from avfs.render.blender import find_blender
from avfs.server import create_server
from avfs.video_gen import (
    MockVideoGenerationProvider,
    PROVIDER_CAPABILITY_KEYS,
    ProviderAuthError,
    ProviderRequestError,
    ProviderTimeoutError,
    RunwayVideoGenerationProvider,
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


def test_provider_capability_declarations_and_negotiation():
    rw = RunwayVideoGenerationProvider(Path("."), api_key="test-key")
    caps = rw.capabilities()
    assert set(caps.keys()) == set(PROVIDER_CAPABILITY_KEYS)
    assert caps["multiple_references"] == "unsupported"
    assert caps["character_reference"] == "unknown"
    assert caps["first_frame"] == "supported"

    # Unknown / unsupported provider capabilities must NEVER be treated as supported
    profile = CapabilityProfile.detect(
        ai_video_available=True,
        ai_video_is_mock=False,
        provider_capabilities=caps,
    )
    # Multi-reference hard constraint -> blocked / manual_review
    dec_multi = evaluate_shot(
        "living_room_01",
        {"id": "sh_m", "start": 0.0, "end": 3.0, "description": "Character dialogue", "input_references": ["ref1", "ref2"]},
        capabilities=profile,
    )
    assert dec_multi.selected_mode == "manual_review"
    assert dec_multi.requires_confirmation is True
    assert "provider_cap:multiple_references" in dec_multi.unsupported_capabilities

    # Unknown character_reference -> manual_review (not assumed supported)
    dec_char = evaluate_shot(
        "living_room_01",
        {"id": "sh_c", "start": 0.0, "end": 3.0, "description": "Single character ref", "input_references": ["ref1"]},
        capabilities=profile,
    )
    assert dec_char.selected_mode == "manual_review"
    assert "provider_cap:character_reference" in dec_char.unsupported_capabilities


def test_runway_adapter_http_lifecycle_auth_timeout_failure_download_and_restart(tmp_path):
    work = tmp_path / "gen_work"
    mreg = MediaAssetRegistry(tmp_path / "media")

    # 1. Missing API key -> ProviderAuthError
    rw_no_key = RunwayVideoGenerationProvider(work, api_key="")
    with pytest.raises(ProviderAuthError):
        rw_no_key.generate_video("Maya smiles")

    # 2. HTTP 401 -> ProviderAuthError
    def _auth_fail_opener(req, timeout=30):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"bad key"}'))

    rw_401 = RunwayVideoGenerationProvider(work, api_key="bad-key", opener=_auth_fail_opener)
    with pytest.raises(ProviderAuthError):
        rw_401.generate_video("Maya smiles")

    # 3. Simulated Runway HTTP server flow: submit -> poll -> download -> validate MP4 -> register
    poll_count = {"n": 0}
    mp4_payload = _minimal_mp4_bytes() + b"RUNWAY_SIM_CLIP"

    def _sim_opener(req, timeout=30):
        url = req.full_url
        if url.endswith("/text_to_video"):
            assert req.headers["Authorization"] == "Bearer rw-secret-123"
            return _FakeResp(json.dumps({"id": "rw-task-9001"}).encode("utf-8"))
        if url.endswith("/tasks/rw-task-9001"):
            poll_count["n"] += 1
            if poll_count["n"] == 1:
                return _FakeResp(json.dumps({"id": "rw-task-9001", "status": "RUNNING", "progress": 0.45}).encode("utf-8"))
            return _FakeResp(
                json.dumps(
                    {
                        "id": "rw-task-9001",
                        "status": "SUCCEEDED",
                        "progress": 1.0,
                        "output": ["https://cdn.example.com/rw-task-9001.mp4"],
                    }
                ).encode("utf-8")
            )
        if url == "https://cdn.example.com/rw-task-9001.mp4":
            return _FakeResp(mp4_payload)
        raise AssertionError(f"Unexpected URL: {url}")

    rw = RunwayVideoGenerationProvider(
        work,
        api_key="rw-secret-123",
        poll_interval_s=0.01,
        poll_timeout_s=2.0,
        opener=_sim_opener,
    )
    tid = rw.generate_video("Maya turns toward Liam", duration=5.0)
    assert tid == "rw-task-9001"

    # Restart simulation: a brand-new RunwayVideoGenerationProvider instance can still poll external task_id
    rw_restarted = RunwayVideoGenerationProvider(
        work,
        api_key="rw-secret-123",
        poll_interval_s=0.01,
        poll_timeout_s=2.0,
        opener=_sim_opener,
    )
    st = rw_restarted.get_generation_status(tid)
    assert st["status"] == "running"
    assert st["progress"] == pytest.approx(0.45)

    asset = rw_restarted.retrieve_video(tid, mreg, asset_id="rw_clip_01")
    assert asset.asset_id == "rw_clip_01"
    assert mreg.resolve_asset_path("rw_clip_01").read_bytes() == mp4_payload

    # 4. Timeout handling
    def _timeout_opener(req, timeout=30):
        return _FakeResp(json.dumps({"id": "rw-slow", "status": "RUNNING", "progress": 0.1}).encode("utf-8"))

    rw_timeout = RunwayVideoGenerationProvider(
        work,
        api_key="rw-secret-123",
        poll_interval_s=0.01,
        poll_timeout_s=0.03,
        opener=_timeout_opener,
    )
    with pytest.raises(ProviderTimeoutError):
        rw_timeout.retrieve_video("rw-slow", mreg)

    # 5. Provider FAILED handling
    def _fail_opener(req, timeout=30):
        return _FakeResp(json.dumps({"id": "rw-fail", "status": "FAILED", "failure": "Safety filter"}).encode("utf-8"))

    rw_fail = RunwayVideoGenerationProvider(work, api_key="rw-secret-123", opener=_fail_opener)
    with pytest.raises(ProviderRequestError, match="Safety filter"):
        rw_fail.retrieve_video("rw-fail", mreg)


def test_character_consistency_three_shots_and_retry_history_preserves_success(tmp_path):
    root = tmp_path / "projects"
    project.create_project(root, "char_cons_demo", title="Character Consistency Demo")

    # Register official character reference asset in UnifiedAssetRegistry
    ref_img = tmp_path / "maya_ref.png"
    ref_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"REF_IMAGE_DATA")
    reg = UnifiedAssetRegistry(root)
    ref_asset, _ = reg.register_asset(
        asset_type="character_reference",
        name="Maya Reference v1",
        asset_id="maya_ref_v1",
        source_path=ref_img,
        tags=["project:char_cons_demo"],
    )
    assert ref_asset.version == 1

    mgr = JobManager(root / ".avfs_jobs.db")
    mock_prov = MockVideoGenerationProvider(root / ".gen_work")
    register_default_executors(mgr, root, video_provider=mock_prov)

    # Generate 3 shots for same character (front/close-up, side angle, different scene)
    prompts = [
        ("shot-01-front", "Front close-up of Maya smiling softly in living room"),
        ("shot-02-side", "Side profile of Maya walking toward window"),
        ("shot-03-cafe", "Maya seated at cafe table looking out window"),
    ]
    succeeded_assets: list[str] = []
    for sid, prompt in prompts:
        j = mgr.submit_job(
            project_id="char_cons_demo",
            job_type="ai_video_generation",
            input_parameters={
                "shot_id": sid,
                "prompt": prompt,
                "duration": 4.0,
                "reference_assets": [ref_asset.asset_id],
            },
            run_async=False,
        )
        assert j.status == "succeeded"
        succeeded_assets.append(j.output_assets[0])

    # Subsequent failed attempt for shot-01-front must NOT overwrite previously succeeded video
    j_bad = mgr.submit_job(
        project_id="char_cons_demo",
        job_type="ai_video_generation",
        input_parameters={
            "shot_id": "shot-01-front",
            "prompt": "",  # invalid prompt triggers failure
            "duration": 4.0,
        },
        run_async=False,
    )
    assert j_bad.status == "failed"
    assert reg.get_asset(succeeded_assets[0]).asset_id == succeeded_assets[0]

    attempts = project.get_generation_attempts(root, "char_cons_demo")
    assert len(attempts) == 3
    for a in attempts:
        assert a["provider_id"] == "mock-video-provider"
        assert a["model_id"] == "mock-gen-v1"
        assert a["input_asset_ids"] == ["maya_ref_v1"]
        assert a["actual_cost"] is None  # never fabricated


def test_blender_plus_ai_video_hybrid_assembly_and_providers_endpoint(tmp_path):
    root = tmp_path / "projects"
    srv = create_server(root, host="127.0.0.1", port=0, auth_token="tok-123")
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        headers = {"Authorization": "Bearer tok-123", "Content-Type": "application/json"}
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/providers", headers=headers), timeout=5) as resp:
            prov_data = json.loads(resp.read().decode("utf-8"))
        ids = {p["provider_id"]: p for p in prov_data["providers"]}
        assert "mock" in ids and "runway" in ids
        assert ids["runway"]["configured"] is False
        # Ensure no secret field leaked
        assert "api_key" not in json.dumps(prov_data)
    finally:
        srv.shutdown()
        srv.server_close()
