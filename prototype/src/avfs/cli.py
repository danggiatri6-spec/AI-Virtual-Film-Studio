"""Command line tools for the AVFS prototype."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from .film import FilmFormatError, load_film
from .incremental import render_incremental_shots
from .planner import plan_screenplay
from .protocol import export_actor_commands
from .render import render_scene
from .timeline import sample_actor


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="avfs")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("validate", help="validate a film JSON document")
    check.add_argument("film")

    sample = commands.add_parser("sample", help="sample an actor transform")
    sample.add_argument("film")
    sample.add_argument("--scene")
    sample.add_argument("--actor", required=True)
    sample.add_argument("--time", type=float, required=True)

    render = commands.add_parser("render", help="render a deterministic preview or final film")
    render.add_argument("film")
    render.add_argument("--scene")
    render.add_argument("--output", required=True, help="output directory for rendered frames")
    render.add_argument("--backend", choices=["auto", "software", "blender"], default="auto")
    render.add_argument("--mode", choices=["preview", "final"], default="preview")
    render.add_argument("--width", type=int, default=None)
    render.add_argument("--height", type=int, default=None)
    render.add_argument("--fps", type=float, default=None)
    render.add_argument("--keyframes-only", action="store_true", help="render representative shot keyframes only (preview mode)")
    render.add_argument("--shot", default=None, help="render only a specific shot ID")
    render.add_argument("--incremental", action="store_true", help="only re-render shots whose dependencies changed")
    render.add_argument("--blender-path", default=None)
    render.add_argument("--mp4", default=None, help="optional MP4 output path (Blender backend)")
    render.add_argument("--no-hud", action="store_true")

    proto = commands.add_parser("export-protocol", help="export FilmStudio Actor Protocol v0.1 commands")
    proto.add_argument("film")
    proto.add_argument("--scene")
    proto.add_argument("--output", help="optional output JSON file")

    plan = commands.add_parser("plan", help="convert a natural-language screenplay into an AVFS film JSON")
    plan.add_argument("screenplay", help="path to screenplay text file")
    plan.add_argument("--title", default="Planned Scene")
    plan.add_argument("--fps", type=int, default=24)
    plan.add_argument("--output", help="optional output JSON file")

    serve = commands.add_parser("serve", help="start the local 3D Cel Studio Web UI")
    serve.add_argument("--projects", default="projects")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    try:
        if args.command == "serve":
            from .server import create_server

            srv = create_server(args.projects, host=args.host, port=args.port)
            print(f"3D Cel Studio serving {Path(args.projects).resolve()} at http://{args.host}:{args.port}")
            srv.serve_forever()
            return

        if args.command == "plan":
            text = Path(args.screenplay).read_text(encoding="utf-8")
            planned = plan_screenplay(text, title=args.title, fps=args.fps)
            payload = json.dumps(planned, indent=2)
            if args.output:
                Path(args.output).write_text(payload, encoding="utf-8")
                print(f"Wrote planned film to {args.output}")
            else:
                print(payload)
            return

        film = load_film(args.film)
        if args.command == "validate":
            print(f"OK: {film.get('title', 'Untitled')} ({len(film['scenes'])} scene(s))")
            return

        if args.command == "render":
            if args.shot is not None or args.incremental:
                result = render_incremental_shots(
                    film,
                    args.output,
                    scene_id=args.scene,
                    shot_id=args.shot,
                    backend=args.backend,
                    mode=args.mode,
                    width=args.width,
                    height=args.height,
                    fps=args.fps,
                    keyframes_only=args.keyframes_only,
                    blender_path=args.blender_path,
                    hud=not args.no_hud,
                )
            else:
                result = render_scene(
                    film,
                    args.output,
                    scene_id=args.scene,
                    backend=args.backend,
                    mode=args.mode,
                    width=args.width,
                    height=args.height,
                    fps=args.fps,
                    keyframes_only=args.keyframes_only,
                    blender_path=args.blender_path,
                    hud=not args.no_hud,
                    mp4_path=args.mp4,
                )
            print(json.dumps(result, indent=2))
            return

        if args.command == "export-protocol":
            cmds = export_actor_commands(film, scene_id=args.scene)
            payload = json.dumps(cmds, indent=2)
            if args.output:
                Path(args.output).write_text(payload, encoding="utf-8")
                print(f"Wrote {len(cmds)} command(s) to {args.output}")
            else:
                print(payload)
            return

        if not math.isfinite(args.time) or args.time < 0:
            raise ValueError("time must be a finite non-negative number.")

        scenes = film["scenes"]
        if args.scene is not None:
            scenes = [s for s in scenes if s["id"] == args.scene]
            if not scenes:
                raise FilmFormatError(f"Scene '{args.scene}' not found.")

        for scene in scenes:
            for actor in scene.get("actors", []):
                if actor["id"] == args.actor:
                    if args.time > scene["duration"]:
                        raise ValueError(f"time {args.time} exceeds scene '{scene['id']}' duration {scene['duration']}.")
                    print(
                        json.dumps(
                            {
                                "scene": scene["id"],
                                "actor": actor["id"],
                                "time": args.time,
                                "transform": sample_actor(actor, args.time),
                            },
                            indent=2,
                        )
                    )
                    return
        raise FilmFormatError(f"Actor '{args.actor}' not found.")
    except (FilmFormatError, ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
