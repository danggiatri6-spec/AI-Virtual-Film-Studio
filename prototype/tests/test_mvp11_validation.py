import copy
import math
import struct
import wave
from pathlib import Path

import pytest

from avfs.continuity import check_continuity
from avfs.film import FilmFormatError, load_film, validate_film
from avfs.hybrid import render_hybrid_film, validate_hybrid_timeline
from avfs.media_registry import MediaAssetRegistry
from avfs.production_report import generate_production_report
from avfs.video_gen import _minimal_mp4_bytes

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"
HYBRID_60S = EXAMPLES_DIR / "hybrid_60s_short.json"


def _make_wav(path: Path, dur_s: float = 1.0, freq: float = 440.0) -> None:
    sr = 8000
    n = int(sr * dur_s)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b"".join(struct.pack("<h", int(4000 * math.sin(2.0 * math.pi * freq * i / sr))) for i in range(n))
        wf.writeframes(frames)


def _setup_60s_registry(tmp_path: Path) -> MediaAssetRegistry:
    reg = MediaAssetRegistry(tmp_path / "media")
    for aid, dur, res, fps in (
        ("ext_ai_confrontation", 7.0, [960, 540], 30.0),
        ("ext_ai_action", 7.0, [640, 360], 15.0),
        ("ext_ai_aftermath", 6.0, [1280, 720], 24.0),
    ):
        p = tmp_path / f"{aid}.mp4"
        p.write_bytes(_minimal_mp4_bytes() + aid.encode("utf-8"))
        reg.import_media(p, asset_id=aid, source_type="imported", duration=dur, resolution=res, frame_rate=fps)

    for aid, dur in (("aud_dialogue_1", 5.0), ("aud_sfx_impact", 3.0)):
        w = tmp_path / f"{aid}.wav"
        _make_wav(w, dur)
        reg.import_media(w, asset_id=aid, source_type="imported", duration=dur)
    return reg


def test_60s_hybrid_short_validates_and_checks_gaps_and_trimming(tmp_path):
    reg = _setup_60s_registry(tmp_path)
    film = load_film(HYBRID_60S)
    assert validate_hybrid_timeline(film, registry=reg) == []

    # Gap detection
    gap_film = copy.deepcopy(film)
    gap_film["scenes"][0]["shots"][1]["start"] = 8.0
    errs = validate_hybrid_timeline(gap_film, registry=reg)
    assert any("gap" in e.lower() for e in errs)

    # Trim beyond duration detection
    trim_film = copy.deepcopy(film)
    trim_film["scenes"][0]["shots"][2]["media_trim"] = {"start_s": 99.0}
    errs2 = validate_hybrid_timeline(trim_film, registry=reg)
    assert any("trim_start" in e for e in errs2)


def test_continuity_motion_direction_and_missing_metadata():
    film = load_film(HYBRID_60S)
    assert check_continuity(film) == []

    bad = copy.deepcopy(film)
    bad["scenes"][0]["shots"][2]["continuity_in"]["motion_direction"] = "left_to_right"
    del bad["scenes"][0]["shots"][0]["continuity_in"]
    del bad["scenes"][0]["shots"][0]["continuity_out"]
    warnings = check_continuity(bad)
    fields = {w["field"] for w in warnings}
    assert "motion_direction" in fields
    assert "continuity_metadata" in fields
    assert all(w["check_basis"] == "metadata_only" and w["visual_inspection_required"] for w in warnings)


def test_audio_track_validation_rejects_bad_ranges():
    film = load_film(HYBRID_60S)
    bad = copy.deepcopy(film)
    bad["scenes"][0]["audio_tracks"][0]["end"] = 999.0
    with pytest.raises(FilmFormatError, match="audio_track"):
        validate_film(bad)


def test_production_report_and_software_hybrid_60s(tmp_path):
    reg = _setup_60s_registry(tmp_path)
    film = load_film(HYBRID_60S)
    out = tmp_path / "out"
    res = render_hybrid_film(film, out, registry=reg, backend="software", mode="preview", keyframes_only=True)
    rep = generate_production_report(film, res, reg, out)
    assert Path(rep["json"]).is_file()
    md = Path(rep["markdown"]).read_text(encoding="utf-8")
    assert "blender_3d" in md
    assert "external_imported_video" in md
    assert "check_basis=metadata_only" in md
