from pathlib import Path
import pytest
from avfs.cli import main

EXAMPLE_SCENE = Path(__file__).resolve().parents[1] / "examples" / "living_room_scene.json"


def test_cli_validate_example(capsys):
    main(["validate", str(EXAMPLE_SCENE)])
    out = capsys.readouterr().out
    assert "OK: A Quiet Evening (1 scene(s))" in out


def test_cli_sample_example(capsys):
    main(["sample", str(EXAMPLE_SCENE), "--actor", "maya", "--time", "2.5"])
    out = capsys.readouterr().out
    assert '"actor": "maya"' in out
    assert '"scene": "living-room"' in out


def test_cli_missing_file_exits_nonzero(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["validate", str(tmp_path / "nope.json")])
    assert exc.value.code == 2


def test_cli_unknown_actor_exits_nonzero():
    with pytest.raises(SystemExit) as exc:
        main(["sample", str(EXAMPLE_SCENE), "--actor", "nobody", "--time", "1.0"])
    assert exc.value.code == 2


def test_cli_time_beyond_duration_exits_nonzero():
    with pytest.raises(SystemExit) as exc:
        main(["sample", str(EXAMPLE_SCENE), "--actor", "maya", "--time", "99.0"])
    assert exc.value.code == 2
