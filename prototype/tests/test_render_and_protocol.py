from pathlib import Path
from avfs.assets import resolve_asset
from avfs.film import load_film
from avfs.protocol import export_actor_commands
from avfs.render import render_scene
from avfs.render.blender import generate_blender_script

EXAMPLE_SCENE = Path(__file__).resolve().parents[1] / "examples" / "living_room_scene.json"


def test_asset_registry_resolves_known_and_fallback():
    sofa = resolve_asset("props.sofa_gray", "prop")
    assert sofa.kind == "prop"
    assert sofa.dimensions[0] > 1.5
    unknown = resolve_asset("props.custom_lamp", "prop")
    assert unknown.key == "props.custom_lamp"


def test_software_render_produces_valid_pngs(tmp_path):
    film = load_film(EXAMPLE_SCENE)
    res = render_scene(film, tmp_path, backend="software", fps=1, width=160, height=90)
    assert res["backend"] == "software"
    assert res["frame_count"] == 10
    first = Path(res["frames"][0]).read_bytes()
    assert first.startswith(b"\x89PNG\r\n\x1a\n")


def test_blender_script_generation(tmp_path):
    film = load_film(EXAMPLE_SCENE)
    script = generate_blender_script(film, tmp_path, fps=1)
    assert "bpy.ops.render.render(animation=True)" in script
    assert "sofa" in script
    assert "maya" in script
    assert "liam" in script


def test_export_actor_commands():
    film = load_film(EXAMPLE_SCENE)
    cmds = export_actor_commands(film)
    assert len(cmds) == 8  # 4 keyframes * 2 actors
    assert all(c["protocol_version"] == "0.1" for c in cmds)
    maya_seqs = [c["sequence"] for c in cmds if c["actor_id"] == "maya"]
    assert maya_seqs == [1, 2, 3, 4]
