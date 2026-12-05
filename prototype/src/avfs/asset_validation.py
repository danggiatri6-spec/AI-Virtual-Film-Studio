"""Path-aware asset reference validation distinguishing blocking errors from warnings."""
from __future__ import annotations

from typing import Any

from .assets import DEFAULT_ASSETS, AssetRegistryError, UnifiedAssetRegistry


def validate_film_asset_references(
    film: dict[str, Any],
    registry: UnifiedAssetRegistry | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Validate all asset, media, and reference_set_id links in a film document.

    Returns `{"errors": [...], "warnings": [...]}` where each entry includes an exact `path`.
    """
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def _check_ref(
        ref_val: Any,
        path: str,
        *,
        allow_logical_default: bool = False,
        expected_types: tuple[str, ...] | None = None,
        version: int | None = None,
        blocking_if_missing: bool = True,
    ) -> None:
        if isinstance(ref_val, dict):
            aid = ref_val.get("asset_id")
            version = ref_val.get("version", version)
        else:
            aid = ref_val

        if not isinstance(aid, str) or not aid.strip():
            errors.append(
                {
                    "code": "INVALID_ASSET_REF",
                    "severity": "error",
                    "path": path,
                    "json_path": path,
                    "message": "Asset reference must be a non-empty string or {asset_id, version}.",
                    "suggested_fix": "Provide a valid asset_id string registered in UnifiedAssetRegistry.",
                }
            )
            return

        if allow_logical_default and aid in DEFAULT_ASSETS and registry is None:
            return

        if registry is None:
            if not allow_logical_default:
                warnings.append(
                    {
                        "code": "REGISTRY_UNAVAILABLE",
                        "severity": "warning",
                        "path": path,
                        "json_path": path,
                        "asset_id": aid,
                        "message": f"No UnifiedAssetRegistry provided to verify '{aid}'.",
                        "suggested_fix": "Pass a UnifiedAssetRegistry instance to verify physical assets.",
                    }
                )
            return

        try:
            asset = registry.get_asset(aid, version=version)
            if expected_types and asset.asset_type not in expected_types:
                errors.append(
                    {
                        "code": "INVALID_ASSET_TYPE",
                        "severity": "error",
                        "path": path,
                        "json_path": path,
                        "asset_id": aid,
                        "message": f"Asset '{aid}' has type '{asset.asset_type}', expected {expected_types}.",
                        "suggested_fix": f"Reference an asset with asset_type in {expected_types}.",
                    }
                )
            registry.verify_asset(aid, version=version)
        except AssetRegistryError as exc:
            if allow_logical_default and aid in DEFAULT_ASSETS:
                warnings.append(
                    {
                        "code": "LOGICAL_DEFAULT_FALLBACK",
                        "severity": "warning",
                        "path": path,
                        "json_path": path,
                        "asset_id": aid,
                        "message": f"Logical asset '{aid}' resolved via DEFAULT_ASSETS fallback (not in registry).",
                        "suggested_fix": f"Optionally register '{aid}' in UnifiedAssetRegistry.",
                    }
                )
            elif blocking_if_missing:
                errors.append(
                    {
                        "code": "MISSING_OR_INVALID_ASSET",
                        "severity": "error",
                        "path": path,
                        "json_path": path,
                        "asset_id": aid,
                        "message": str(exc),
                        "suggested_fix": f"Register or import '{aid}' into UnifiedAssetRegistry.",
                    }
                )
            else:
                warnings.append(
                    {
                        "code": "UNVERIFIED_ASSET",
                        "severity": "warning",
                        "path": path,
                        "json_path": path,
                        "asset_id": aid,
                        "message": str(exc),
                        "suggested_fix": f"Register '{aid}' if required for production.",
                    }
                )

    for s_idx, scene in enumerate(film.get("scenes", [])):
        if "set" in scene and isinstance(scene["set"], dict) and "asset" in scene["set"]:
            _check_ref(
                scene["set"]["asset"],
                f"scenes[{s_idx}].set.asset",
                allow_logical_default=True,
                expected_types=("scene", "environment", "other"),
            )

        for p_idx, prop in enumerate(scene.get("props", [])):
            if "asset" in prop:
                _check_ref(
                    prop["asset"],
                    f"scenes[{s_idx}].props[{p_idx}].asset",
                    allow_logical_default=True,
                    expected_types=("prop", "other"),
                )

        for a_idx, actor in enumerate(scene.get("actors", [])):
            if "asset" in actor:
                _check_ref(
                    actor["asset"],
                    f"scenes[{s_idx}].actors[{a_idx}].asset",
                    allow_logical_default=True,
                    expected_types=("character_reference", "other"),
                )
            if "reference_set_id" in actor:
                _check_ref(
                    actor["reference_set_id"],
                    f"scenes[{s_idx}].actors[{a_idx}].reference_set_id",
                    expected_types=("character_reference", "image", "other"),
                )

        for sh_idx, shot in enumerate(scene.get("shots", [])):
            if shot.get("media_asset"):
                _check_ref(
                    shot["media_asset"],
                    f"scenes[{s_idx}].shots[{sh_idx}].media_asset",
                    expected_types=("video", "image", "generated_output"),
                )
            for r_idx, ref_id in enumerate(shot.get("input_references", [])):
                _check_ref(
                    ref_id,
                    f"scenes[{s_idx}].shots[{sh_idx}].input_references[{r_idx}]",
                )
            for c_idx, ch in enumerate(shot.get("characters", [])):
                if isinstance(ch, dict) and "reference_set_id" in ch:
                    _check_ref(
                        ch["reference_set_id"],
                        f"scenes[{s_idx}].shots[{sh_idx}].characters[{c_idx}].reference_set_id",
                        expected_types=("character_reference", "image", "other"),
                    )

        for t_idx, tr in enumerate(scene.get("audio_tracks", [])):
            _check_ref(
                tr.get("media_asset"),
                f"scenes[{s_idx}].audio_tracks[{t_idx}].media_asset",
                expected_types=("audio",),
            )

    return {"errors": errors, "warnings": warnings}
