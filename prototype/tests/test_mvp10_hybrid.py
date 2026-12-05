import copy
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avfs import mcp_server
from avfs.continuity import check_continuity
from avfs.film import FilmFormatError, load_film, validate_film
from avfs.hybrid import build_hybrid_timeline, render_hybrid_film
from avfs.media_registry import MediaAssetRegistry, MediaRegistryError
from avfs.server import create_server
from avfs.shot_ir import ShotIR
from avfs.video_gen import MockVideoGenerationProvider, _minimal_mp4_bytes

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"
HYBRID_FILM = EXAMPLES_DIR / "hybrid_action_film.json"


def test_old_film_compatibility_and_shot_ir_defaults():
    old = load_film(EXAMPLES_DIR / "living_room_scene.json")
    ir = ShotIR.from_shot(old["scenes"][0]["id"], old["scenes"][0]["shots"][0])
    assert ir.production_mode == "deterministic"
    assert ir.duration == 3.0


def test_shot_ir_validation_rejects_invalid_mode():
    film = load_film(HYBRID_FILM)
    bad = copy.deepcopy(film)
    bad["scenes"][0]["shots"][0]["production_mode"] = "magic_mode"
    with pytest.raises(FilmFormatError, match="invalid production_mode"):
        validate_film(bad)


def test_media_registry_import_dedup_and_sandboxing(tmp_path):
    reg = MediaAssetRegistry(tmp_path)
    src = tmp_path / "clip.mp4"
    src.write_bytes(_minimal_mp4_bytes() + b"test_clip_1")

    asset1, dup1 = reg.import_media(src, asset_id="clip_01", duration=4.0, resolution=[1280, 720], frame_rate=24.0)
    assert not dup1
    assert asset1.media_type == "video"

    # Duplicate checksum returns existing asset
    src_copy = tmp_path / "clip_copy.mp4"
    src_copy.write_bytes(src.read_bytes())
    asset2, dup2 = reg.import_media(src_copy, asset_id="clip_02")
    assert dup2
    assert asset2.asset_id == "clip_01"

    # Path sandboxing
    with pytest.raises(MediaRegistryError):
        reg.get_asset("../escape")

    # Invalid file header rejected
    bad_png = tmp_path / "bad.png"
    bad_png.write_bytes(b"not-a-png")
    with pytest.raises(MediaRegistryError, match="Invalid PNG"):
        reg.import_media(bad_png)


def test_mock_video_generation_provider_lifecycle(tmp_path):
    reg = MediaAssetRegistry(tmp_path / "media")
    gen = MockVideoGenerationProvider(tmp_path / "gen")

    tid = gen.generate_video("Sudden attack in living room", duration=5.0)
    status = gen.get_generation_status(tid)
    assert status["status"] == "completed"

    asset = gen.retrieve_video(tid, reg, asset_id="ai_attack_test")
    assert asset.source_type == "generated"
    assert asset.duration == 5.0
    assert reg.resolve_asset_path("ai_attack_test").is_file()

    tid2 = gen.generate_video("Cancelled clip", duration=2.0)
    assert gen.cancel_generation(tid2)["status"] == "cancelled"
    with pytest.raises(RuntimeError, match="cancelled"):
        gen.retrieve_video(tid2, reg)


def test_mixed_timeline_and_incremental_isolation(tmp_path):
    reg = MediaAssetRegistry(tmp_path / "media")
    gen = MockVideoGenerationProvider(tmp_path / "gen")
    for aid, prompt in (("ai_attack", "Attack"), ("ai_fight", "Fight"), ("ai_conclusion", "Conclusion")):
        tid = gen.generate_video(prompt, duration=4.0)
        gen.retrieve_video(tid, reg, asset_id=aid)

    film = load_film(HYBRID_FILM)
    timeline = build_hybrid_timeline(film, registry=reg)
    assert len(timeline) == 6
    assert [t["production_mode"] for t in timeline] == [
        "deterministic", "generative", "generative", "generative", "deterministic", "deterministic"
    ]

    out = tmp_path / "hybrid_out"
    res1 = render_hybrid_film(film, out, registry=reg, backend="software", mode="preview", keyframes_only=True)
    assert res1["rendered_deterministic_shots"] == ["shot-01-talk", "shot-05-approach", "shot-06-dialogue"]
    assert res1["generative_shots"] == ["shot-02-attack", "shot-03-fight", "shot-04-conclusion"]

    # Change ONLY an AI video asset -> Blender deterministic shots must NOT re-render
    tid_new = gen.generate_video("New attack v2", duration=5.0)
    gen.retrieve_video(tid_new, reg, asset_id="ai_attack_v2")
    film2 = copy.deepcopy(film)
    film2["scenes"][0]["shots"][1]["media_asset"] = "ai_attack_v2"

    res2 = render_hybrid_film(film2, out, registry=reg, backend="software", mode="preview", keyframes_only=True)
    assert res2["rendered_deterministic_shots"] == []
    assert set(res2["skipped_deterministic_shots"]) == {"shot-01-talk", "shot-05-approach", "shot-06-dialogue"}


def test_continuity_warnings_emitted_on_mismatch():
    film = load_film(HYBRID_FILM)
    bad = copy.deepcopy(film)
    # Break continuity between shot-04 (fallen) and shot-05 (standing)
    bad["scenes"][0]["shots"][4]["continuity_in"]["character_state"]["liam"] = "standing"
    bad["scenes"][0]["shots"][4]["continuity_in"]["lighting"] = "noon_bright"
    warnings = check_continuity(bad)
    fields = {w["field"] for w in warnings}
    assert "character_state.liam" in fields
    assert "lighting" in fields


def test_web_studio_hybrid_endpoints(tmp_path):
    mcp_server.configure(tmp_path)
    film = load_film(HYBRID_FILM)
    mcp_server.create_project("hybrid_proj", title="Hybrid", kind="film")
    mcp_server.update_film("hybrid_proj", film, expected_revision=1)

    srv = create_server(tmp_path, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/media") as resp:
            assert resp.status == 200
            assert "assets" in json.loads(resp.read().decode("utf-8"))

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/projects/hybrid_proj/continuity") as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["warnings"] == []
    finally:
        srv.shutdown()
        srv.server_close()
