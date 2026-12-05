"""Command line tools for the AVFS prototype."""
from __future__ import annotations

import argparse
import json
import math
import sys

from .film import FilmFormatError, load_film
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

    args = parser.parse_args(argv)
    try:
        film = load_film(args.film)
        if args.command == "validate":
            print(f"OK: {film.get('title', 'Untitled')} ({len(film['scenes'])} scene(s))")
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
    except (FilmFormatError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
