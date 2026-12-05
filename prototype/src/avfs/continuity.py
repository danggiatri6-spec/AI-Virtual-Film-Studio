"""Continuity Framework: metadata-based auditing across shot boundaries (non-blocking warnings)."""
from __future__ import annotations

from typing import Any

from .director import validate_shot_continuity


def check_continuity(film: dict[str, Any]) -> list[dict[str, Any]]:
    """Inspect consecutive shots for continuity mismatches and return non-blocking warnings.

    Note: Checks are strictly metadata-based (`check_basis='metadata_only'`); they do not
    guarantee visual pixel consistency, which requires human/visual frame inspection.
    """
    warnings: list[dict[str, Any]] = []
    for scene in film.get("scenes", []):
        shots = scene.get("shots", [])

        # Spatial 180-degree axis check
        for issue in validate_shot_continuity(shots):
            warnings.append(
                {
                    "scene_id": scene["id"],
                    "shot_a": None,
                    "shot_b": None,
                    "field": "camera.spatial_continuity",
                    "severity": "warning",
                    "check_basis": "metadata_only",
                    "visual_inspection_required": True,
                    "message": issue,
                }
            )

        for shot in shots:
            if not shot.get("continuity_in") and not shot.get("continuity_out"):
                warnings.append(
                    {
                        "scene_id": scene["id"],
                        "shot_a": shot["id"],
                        "shot_b": shot["id"],
                        "field": "continuity_metadata",
                        "severity": "info",
                        "check_basis": "metadata_only",
                        "visual_inspection_required": True,
                        "message": f"Shot {shot['id']} has no continuity_in/continuity_out annotations.",
                    }
                )

        for prev_shot, next_shot in zip(shots, shots[1:]):
            c_out = prev_shot.get("continuity_out") or {}
            c_in = next_shot.get("continuity_in") or {}
            if not c_out or not c_in:
                continue

            for key in ("location", "lighting", "visual_style", "motion_direction"):
                if key in c_out and key in c_in and c_out[key] != c_in[key]:
                    warnings.append(
                        {
                            "scene_id": scene["id"],
                            "shot_a": prev_shot["id"],
                            "shot_b": next_shot["id"],
                            "field": key,
                            "expected": c_out[key],
                            "actual": c_in[key],
                            "severity": "warning",
                            "check_basis": "metadata_only",
                            "visual_inspection_required": True,
                            "message": f"{key} changed from '{c_out[key]}' in {prev_shot['id']} to '{c_in[key]}' in {next_shot['id']}.",
                        }
                    )

            for dict_key in ("wardrobe", "hairstyle", "character_state"):
                d_out = c_out.get(dict_key) or {}
                d_in = c_in.get(dict_key) or {}
                if isinstance(d_out, dict) and isinstance(d_in, dict):
                    for cid in set(d_out.keys()) & set(d_in.keys()):
                        if d_out[cid] != d_in[cid]:
                            warnings.append(
                                {
                                    "scene_id": scene["id"],
                                    "shot_a": prev_shot["id"],
                                    "shot_b": next_shot["id"],
                                    "field": f"{dict_key}.{cid}",
                                    "expected": d_out[cid],
                                    "actual": d_in[cid],
                                    "severity": "warning",
                                    "check_basis": "metadata_only",
                                    "visual_inspection_required": True,
                                    "message": f"{dict_key} for '{cid}' changed from '{d_out[cid]}' to '{d_in[cid]}' across cut {prev_shot['id']} -> {next_shot['id']}.",
                                }
                            )

            props_out = set(c_out.get("props") or [])
            props_in = set(c_in.get("props") or [])
            if props_out and props_in and props_out != props_in:
                warnings.append(
                    {
                        "scene_id": scene["id"],
                        "shot_a": prev_shot["id"],
                        "shot_b": next_shot["id"],
                        "field": "props",
                        "expected": sorted(props_out),
                        "actual": sorted(props_in),
                        "severity": "warning",
                        "check_basis": "metadata_only",
                        "visual_inspection_required": True,
                        "message": f"Props mismatch across cut {prev_shot['id']} -> {next_shot['id']}.",
                    }
                )
    return warnings
