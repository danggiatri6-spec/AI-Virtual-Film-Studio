"""Production report generator for Hybrid Shot Pipeline runs."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .media_registry import MediaAssetRegistry


def generate_production_report(
    film: dict[str, Any],
    hybrid_result: dict[str, Any],
    registry: MediaAssetRegistry,
    output_dir: str | Path,
) -> dict[str, str]:
    """Write `production_report.json` and `production_report.md` summarizing shots, media, and continuity."""
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    timeline = hybrid_result.get("timeline", [])
    shots_report: list[dict[str, Any]] = []
    for entry in timeline:
        sid = entry["shot_id"]
        mode = entry["production_mode"]
        renderer = (
            "external_imported_video"
            if (mode == "generative" and entry.get("media") and entry["media"].get("source_type") == "imported")
            else ("mock_ai_provider" if mode == "generative" else "blender_3d")
        )
        shots_report.append(
            {
                "shot_id": sid,
                "start": entry["start"],
                "end": entry["end"],
                "duration": entry["duration"],
                "production_mode": mode,
                "source_backend": renderer,
                "media_asset": entry["media"]["asset_id"] if entry.get("media") else None,
                "story_beat": entry.get("story_beat"),
            }
        )

    inventory = [asdict(a) for a in registry.list_assets()]
    warnings = hybrid_result.get("continuity_warnings", [])

    report = {
        "title": film.get("title", "Untitled"),
        "scene_id": hybrid_result.get("scene_id"),
        "fps": film.get("fps"),
        "mp4": hybrid_result.get("mp4"),
        "rendered_deterministic_shots": hybrid_result.get("rendered_deterministic_shots", []),
        "skipped_deterministic_shots": hybrid_result.get("skipped_deterministic_shots", []),
        "generative_shots": hybrid_result.get("generative_shots", []),
        "shots": shots_report,
        "media_inventory": inventory,
        "continuity_audit": {
            "check_basis": "metadata_only",
            "visual_inspection_required": True,
            "warning_count": len(warnings),
            "warnings": warnings,
        },
    }

    json_path = out / "production_report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        f"# Production Report: {report['title']}",
        "",
        f"- **Scene**: `{report['scene_id']}` | **FPS**: `{report['fps']}` | **Final MP4**: `{report['mp4']}`",
        f"- **Continuity Audit**: `{len(warnings)}` warning(s) (`check_basis=metadata_only`, visual inspection required)",
        "",
        "## Shot Production Breakdown",
        "",
        "| Shot ID | Window (s) | Mode | Source | Media Asset |",
        "|---|---:|---|---|---|",
    ]
    for s in shots_report:
        lines.append(
            f"| `{s['shot_id']}` | {s['start']:.1f}–{s['end']:.1f} | `{s['production_mode']}` | `{s['source_backend']}` | `{s['media_asset'] or '-'}` |"
        )
    lines.extend(["", "## Media Asset Inventory", ""])
    for item in inventory:
        lines.append(
            f"- `{item['asset_id']}` ({item['media_type']}, `{item['source_type']}`, res={item['resolution']}, fps={item['frame_rate']}, sha256=`{item['checksum'][:12]}...`)"
        )

    md_path = out / "production_report.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path)}
