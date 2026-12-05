"""MVP-13.1 Visual Reference Asset Generation System tests (Seedream, Qwen-Image, Job tracking, History, Gate)."""
from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import project
from avfs.image_gen import (
    QwenImageGenerationProvider,
    SeedreamImageGenerationProvider,
    _minimal_png_bytes,
    list_image_providers,
)
from avfs.server import create_server
from avfs.video_gen import ProviderAuthError
from test_do_you_remember_6s import EXAMPLE_FILM_PATH, build_do_you_remember_bible


def test_china_image_providers_require_auth_never_fallback_to_mock(tmp_path):
    seedream = SeedreamImageGenerationProvider(tmp_path, api_key="")
    assert seedream.is_configured() is False
    with pytest.raises(ProviderAuthError):
        seedream.generate_image(prompt="Maya portrait", output_path=tmp_path / "s.png")

    qwen = QwenImageGenerationProvider(tmp_path, api_key="")
    assert qwen.is_configured() is False
    with pytest.raises(ProviderAuthError):
        qwen.generate_image(prompt="Living room", output_path=tmp_path / "q.png")

    listed = {p["provider_id"]: p for p in list_image_providers(tmp_path)}
    assert {"seedream", "qwen_image", "gemini", "mock"}.issubset(listed.keys())
    assert listed["mock"]["is_mock"] is True
    assert listed["seedream"]["is_mock"] is False
    assert listed["qwen_image"]["is_mock"] is False


def test_seedream_and_qwen_official_payload_contracts(tmp_path, monkeypatch):
    png_b64 = base64.b64encode(_minimal_png_bytes(64, 64)).decode("ascii")
    captured: list[tuple[str, dict]] = []

    class _FakeResp:
        def __init__(self, body: dict):
            self._raw = json.dumps(body).encode("utf-8")

        def read(self) -> bytes:
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=90):
        body = json.loads(req.data.decode("utf-8"))
        captured.append((req.full_url, body))
        if "images/generations" in req.full_url:
            return _FakeResp({"data": [{"b64_json": png_b64}]})
        return _FakeResp({"output": {"choices": [{"message": {"content": [{"image": f"data:image/png;base64,{png_b64}"}]}}]}})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    sd = SeedreamImageGenerationProvider(tmp_path, api_key="ark-test-key")
    res_sd = sd.generate_image(prompt="CHAR_001 女主正面全身", output_path=tmp_path / "sd.png", aspect_ratio="3:4")
    assert res_sd.is_real_generated is True
    assert res_sd.is_mock is False
    assert res_sd.output_path.is_file()
    assert captured[0][0].endswith("/api/v3/images/generations")
    assert captured[0][1]["size"] == "768x1024"

    qw = QwenImageGenerationProvider(tmp_path, api_key="ds-test-key", workspace_id="ws123")
    res_qw = qw.generate_image(prompt="ENV_001 现代客厅", output_path=tmp_path / "qw.png", aspect_ratio="16:9")
    assert res_qw.is_real_generated is True
    assert res_qw.output_path.is_file()
    assert "ws123.cn-beijing.maas.aliyuncs.com" in captured[1][0]
    assert captured[1][1]["parameters"]["size"] == "1280*720"


def test_mvp13_1_do_you_remember_job_history_gate_and_failed_provider(tmp_path):
    root = tmp_path / "mvp13_studio"
    film = json.loads(EXAMPLE_FILM_PATH.read_text(encoding="utf-8"))
    project.create_project(root, "do_you_remember", title="你还记得吗？", film=film)
    bible = build_do_you_remember_bible("do_you_remember")
    from avfs.bible import save_bible
    save_bible(root / "do_you_remember", bible)

    srv = create_server(host="127.0.0.1", port=0, projects_root=root, auth_token="tok-131")
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Authorization": "Bearer tok-131", "Content-Type": "application/json"}

    def _req(method: str, path: str, data: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(data or {}).encode("utf-8") if method != "GET" else None,
            headers=headers,
            method=method,
        )
        with opener.open(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        # 1. Storyboard gate blocks /shots/generate before references exist
        _req("POST", "/api/projects/do_you_remember/script", {"script": "Maya holds an old ring. Liam reaches out."})
        _req("POST", "/api/projects/do_you_remember/analyze", {"run_async": False})
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _req("POST", "/api/projects/do_you_remember/shots/generate", {"require_bible": True})
        assert exc_info.value.code == 400

        # 2. Unconfigured Seedream marks slots FAILED without silent Mock fallback
        fail_res = _req(
            "POST",
            "/api/projects/do_you_remember/bible/generate-references",
            {"provider_id": "seedream", "target_ids": ["CHAR_001"], "slots": ["front_full"]},
        )
        assert len(fail_res["failed"]) == 1
        assert fail_res["bible"]["characters"][0]["reference_sheets"]["front_full"]["status"] == "FAILED"

        # 3. Job-backed Mock reference generation (2 chars, 1 env, 1 prop) + single slot regen + version select
        gen1 = _req("POST", "/api/projects/do_you_remember/bible/generate-references", {"provider_id": "mock"})
        assert gen1["job_id"]
        assert gen1["readiness"]["ready_for_storyboard"] is True
        front_slot = gen1["bible"]["characters"][0]["reference_sheets"]["front_full"]
        assert front_slot["job_id"] == gen1["job_id"]
        assert front_slot["model"] == "mock-image-v1"
        assert len(front_slot["history"]) == 1

        # Regenerate only CHAR_001 front_full -> v2 created, other slots untouched
        gen2 = _req(
            "POST",
            "/api/projects/do_you_remember/bible/generate-references",
            {"provider_id": "mock", "target_ids": ["CHAR_001"], "slots": ["front_full"]},
        )
        front_v2 = gen2["bible"]["characters"][0]["reference_sheets"]["front_full"]
        assert len(front_v2["history"]) == 2
        assert front_v2["version"] == 2

        # Select v1 as official version
        sel = _req(
            "POST",
            "/api/projects/do_you_remember/bible/select-version",
            {"owner_id": "CHAR_001", "slot": "front_full", "version": 1},
        )
        assert sel["slot"]["version"] == 1
        assert sel["slot"]["status"] == "APPROVED"

        # 4. Lock all assets & generate storyboard -> binds locked references
        _req("POST", "/api/projects/do_you_remember/bible/lock", {})
        sb = _req("POST", "/api/projects/do_you_remember/shots/generate", {"require_bible": True})
        assert sb["shots"] >= 1
        film_doc = _req("GET", "/api/projects/do_you_remember")["film"]
        first_shot = film_doc["scenes"][0]["shots"][0]
        assert len(first_shot["input_references"]) > 0
        assert first_shot["asset_manifest"]["environment_asset"]["asset_id"] == "ENV_001"
    finally:
        srv.shutdown()
        srv.server_close()
