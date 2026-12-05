import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avfs import mcp_server, project
from avfs.film import load_film
from avfs.server import create_server

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def test_series_inheritance_isolation_and_revision_conflict(tmp_path):
    project.create_series(
        tmp_path,
        "evening_tales",
        title="Evening Tales",
        library={
            "action_clips": {"custom_bow": {"duration": 1.5, "loop": False}},
            "actors": {"maya": {"asset": "actors.female_base", "display_name": "Maya"}},
            "props": {},
            "sets": {},
        },
    )
    project.create_episode(tmp_path, "evening_tales", "ep01", title="Pilot")
    eff = project.load_effective_film(tmp_path, "evening_tales/ep01")
    assert "custom_bow" in eff["action_clips"]
    assert eff["revision"] == 1

    # Episode override must not mutate series.json
    eff["action_clips"]["custom_bow"]["duration"] = 9.9
    saved = project.save_film(tmp_path, "evening_tales/ep01", eff, expected_revision=1)
    assert saved["revision"] == 2
    series_disk = json.loads((tmp_path / "evening_tales" / "series.json").read_text(encoding="utf-8"))
    assert series_disk["library"]["action_clips"]["custom_bow"]["duration"] == 1.5

    # Stale expected_revision raises RevisionConflictError
    with pytest.raises(project.RevisionConflictError):
        project.save_film(tmp_path, "evening_tales/ep01", eff, expected_revision=1)


@pytest.mark.parametrize("bad_id", ["../escape", "bad/../../path", "/abs", "a\\b", "bad id!"])
def test_path_sandboxing_rejects_traversal(tmp_path, bad_id):
    with pytest.raises(project.ProjectError):
        project.resolve_project_dir(tmp_path, bad_id)


def test_mcp_tools_end_to_end_software_backend(tmp_path):
    mcp_server.configure(tmp_path)
    mcp_server.create_project("demo_series", title="Demo Series", kind="series")
    mcp_server.create_project("demo_series/ep01", title="Episode 1", kind="episode")
    assert len(mcp_server.list_projects()["projects"]) == 1
    assert len(mcp_server.list_episodes("demo_series")) == 1

    imp = mcp_server.import_screenplay(
        "demo_series/ep01",
        "Maya sits on the sofa.\nLiam walks toward Maya.\nMaya and Liam embrace.",
        expected_revision=1,
    )
    assert imp["revision"] == 2
    assert imp["shots"] == 3

    doc = mcp_server.get_film("demo_series/ep01")
    assert mcp_server.validate_film_doc(doc["film"])["valid"] is True
    assert mcp_server.inspect_scene("demo_series/ep01", time_seconds=1.0)["scene_id"] == "living_room_01"

    prev = mcp_server.render_preview("demo_series/ep01", backend="software", keyframes_only=True)
    assert prev["frame_count"] == 3

    frm = mcp_server.render_frame("demo_series/ep01", time_seconds=1.0, backend="software")
    assert Path(frm["frames"][0]).is_file()

    sheet = mcp_server.render_contact_sheet("demo_series/ep01", backend="software", width=160, height=90, columns=3)
    assert Path(sheet["contact_sheet"]).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    up_cam = mcp_server.update_camera(
        "demo_series/ep01",
        "shot-01-establishing",
        {"position": [0.0, 2.0, -3.6], "target": [0.0, 1.0, 0.2], "lens_mm": 32.0},
        expected_revision=2,
    )
    assert up_cam["revision"] == 3

    up_act = mcp_server.update_actor_performance(
        "demo_series/ep01",
        "maya",
        keyframes=[{"time": 0.0, "action": "sit", "transform": {"position": [-0.5, 0.0, 0.35], "rotation": [0, 180, 0]}}],
        expected_revision=3,
    )
    assert up_act["revision"] == 4

    shot_res = mcp_server.render_shot("demo_series/ep01", "shot-01-establishing", mode="preview", backend="software", keyframes_only=True)
    assert shot_res["rendered_shots"] == ["shot-01-establishing"]

    fin = mcp_server.render_final_film("demo_series/ep01", backend="software", width=160, height=90, fps=1.0)
    assert fin["mode"] == "final"
    assert fin["frame_count"] >= 6


def test_existing_examples_remain_compatible():
    for name in ("living_room_scene.json", "living_room_embrace.json", "quiet_reunion.json", "sixty_second_drama.json"):
        film = load_film(EXAMPLES_DIR / name)
        assert film["format"] == "avfs-film"


def test_web_studio_http_endpoints(tmp_path):
    mcp_server.configure(tmp_path)
    mcp_server.create_project("web_film", title="Web Film", kind="film")

    srv = create_server(tmp_path, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/projects") as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["projects"][0]["id"] == "web_film"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as resp:
            assert resp.status == 200
            assert b"3D Cel Studio" in resp.read()

        # Stale revision -> HTTP 409 Conflict
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/projects/web_film/camera",
            data=json.dumps({"shot_id": "shot-01-establishing", "camera": {"position": [0, 2, -3], "target": [0, 1, 0], "lens_mm": 35}, "expected_revision": 99}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req)
        assert exc.value.code == 409
    finally:
        srv.shutdown()
        srv.server_close()
