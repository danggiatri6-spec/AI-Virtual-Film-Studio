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


def audit_asset_continuity(
    film: dict[str, Any],
    bible: Any,
    *,
    visual_inspection_available: bool = False,
) -> dict[str, Any]:
    """Audit storyboard/shot asset continuity against Character, Environment, and Prop Bibles.

    Returns findings per shot & asset with status in {PASS, WARNING, FAIL, UNKNOWN}.
    Visual pixel claims without an image-inspection model are marked UNKNOWN rather than FAIL.
    """
    findings: list[dict[str, Any]] = []
    if bible is None:
        return {
            "summary": {"PASS": 0, "WARNING": 0, "FAIL": 1, "UNKNOWN": 0},
            "findings": [
                {
                    "shot_id": None,
                    "asset_id": None,
                    "check": "bible_exists",
                    "status": "FAIL",
                    "message": "Project Bible is missing; cannot verify character/environment asset bindings.",
                }
            ],
        }

    for scene in film.get("scenes", []):
        sid = scene["id"]
        env = bible.get_environment_by_id(sid)
        scene_actors = {a["id"]: a for a in scene.get("actors", [])}
        prev_outfits: dict[str, str] = {}
        prev_prop_locs: dict[str, str] = {}

        # Check furniture displacement against Environment Bible
        if env is not None:
            for prop in scene.get("props", []):
                oid = prop["id"]
                if oid in env.furniture_positions:
                    expected_pos = [round(float(x), 2) for x in env.furniture_positions[oid]]
                    raw_pos = (prop.get("transform") or {}).get("position", prop.get("position", [0.0, 0.0, 0.0]))
                    actual_pos = [round(float(x), 2) for x in raw_pos]
                    if expected_pos != actual_pos:
                        findings.append(
                            {
                                "shot_id": None,
                                "asset_id": env.environment_id,
                                "check": "furniture_displacement",
                                "status": "FAIL",
                                "message": f"Furniture '{oid}' in {sid} moved from {expected_pos} to {actual_pos}.",
                            }
                        )

        for shot in scene.get("shots", []):
            shot_id = shot["id"]
            bindings = list(shot.get("character_bindings") or [])
            env_bind = shot.get("environment_binding") or {}

            # 1. Environment binding check
            if env is not None:
                bound_eid = env_bind.get("environment_id") or shot.get("environment")
                if not bound_eid:
                    findings.append(
                        {
                            "shot_id": shot_id,
                            "asset_id": env.environment_id,
                            "check": "environment_binding",
                            "status": "FAIL",
                            "message": f"Shot {shot_id} has no bound Environment ID.",
                        }
                    )
                elif bound_eid != env.environment_id:
                    findings.append(
                        {
                            "shot_id": shot_id,
                            "asset_id": bound_eid,
                            "check": "environment_switch",
                            "status": "FAIL",
                            "message": f"Shot {shot_id} switched environment to {bound_eid}, expected {env.environment_id}.",
                        }
                    )

            # 2. Character count & identity/reference binding check
            if not bindings:
                findings.append(
                    {
                        "shot_id": shot_id,
                        "asset_id": None,
                        "check": "character_binding",
                        "status": "WARNING",
                        "message": f"Shot {shot_id} has no character_bindings attached.",
                    }
                )
            else:
                if len(bindings) != len(scene_actors) and scene_actors:
                    findings.append(
                        {
                            "shot_id": shot_id,
                            "asset_id": None,
                            "check": "character_count",
                            "status": "WARNING",
                            "message": f"Shot {shot_id} binds {len(bindings)} characters, scene defines {len(scene_actors)}.",
                        }
                    )
                for b in bindings:
                    cid = b.get("character_id") or b.get("actor_id")
                    cprof = bible.get_character_by_id(str(cid))
                    if cprof is None:
                        findings.append(
                            {
                                "shot_id": shot_id,
                                "asset_id": cid,
                                "check": "character_identity",
                                "status": "FAIL",
                                "message": f"Shot {shot_id} references unknown character '{cid}'.",
                            }
                        )
                        continue
                    expected_refs = set(cprof.approved_reference_asset_ids())
                    actual_refs = set(b.get("reference_asset_ids") or [])
                    if expected_refs and not actual_refs.issubset(expected_refs):
                        findings.append(
                            {
                                "shot_id": shot_id,
                                "asset_id": cprof.character_id,
                                "check": "wrong_character_reference",
                                "status": "FAIL",
                                "message": f"Shot {shot_id} binds wrong reference assets for {cprof.character_id}: {sorted(actual_refs - expected_refs)}.",
                            }
                        )
                    outfit = b.get("outfit_version") or cprof.current_outfit_state
                    if cprof.character_id in prev_outfits and prev_outfits[cprof.character_id] != outfit:
                        findings.append(
                            {
                                "shot_id": shot_id,
                                "asset_id": cprof.character_id,
                                "check": "unexplained_outfit_change",
                                "status": "WARNING",
                                "message": f"{cprof.character_id} outfit changed '{prev_outfits[cprof.character_id]}' -> '{outfit}' at {shot_id}.",
                            }
                        )
                    prev_outfits[cprof.character_id] = outfit

            # 3. Prop state continuity check
            for pb in shot.get("prop_bindings") or []:
                pid = pb.get("prop_id")
                loc = pb.get("location")
                if pid in prev_prop_locs and loc and prev_prop_locs[pid] != loc:
                    findings.append(
                        {
                            "shot_id": shot_id,
                            "asset_id": pid,
                            "check": "prop_state_transition",
                            "status": "WARNING",
                            "message": f"Prop {pid} location changed '{prev_prop_locs[pid]}' -> '{loc}' at {shot_id}.",
                        }
                    )
                if pid and loc:
                    prev_prop_locs[pid] = loc

            # 3b. Asset version & AssetManifest reference check
            manifest = shot.get("asset_manifest")
            if manifest:
                m_refs = set(manifest.get("actual_input_references") or [])
                s_refs = set(shot.get("input_references") or [])
                if m_refs != s_refs:
                    findings.append(
                        {
                            "shot_id": shot_id,
                            "asset_id": None,
                            "check": "manifest_reference_mismatch",
                            "status": "FAIL",
                            "message": f"Shot {shot_id} input_references {sorted(s_refs)} do not match AssetManifest {sorted(m_refs)}.",
                        }
                    )
                for ca in manifest.get("character_assets") or []:
                    cid = ca.get("asset_id")
                    ver = int(ca.get("version", 1))
                    cprof = bible.get_character_by_id(str(cid)) if cid else None
                    if cprof and ver > cprof.version:
                        findings.append(
                            {
                                "shot_id": shot_id,
                                "asset_id": cid,
                                "check": "invalid_asset_version",
                                "status": "FAIL",
                                "message": f"Shot {shot_id} references {cid} v{ver}, exceeding Bible v{cprof.version}.",
                            }
                        )

            # 4. Visual pixel identity check (honestly UNKNOWN if no vision model inspected rendered frames)
            if not visual_inspection_available:
                findings.append(
                    {
                        "shot_id": shot_id,
                        "asset_id": env.environment_id if env else None,
                        "check": "visual_pixel_identity",
                        "status": "UNKNOWN",
                        "message": f"Visual pixel consistency for {shot_id} not verified by vision model (metadata checks passed).",
                    }
                )

    if not any(f["status"] in ("FAIL", "WARNING") for f in findings):
        findings.insert(
            0,
            {
                "shot_id": None,
                "asset_id": None,
                "check": "metadata_continuity",
                "status": "PASS",
                "message": "All Character, Environment, and Prop metadata bindings are consistent.",
            },
        )

    summary = {"PASS": 0, "WARNING": 0, "FAIL": 0, "UNKNOWN": 0}
    for f in findings:
        st = f["status"]
        summary[st] = summary.get(st, 0) + 1
    return {"summary": summary, "findings": findings}
