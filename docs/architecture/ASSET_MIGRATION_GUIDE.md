# Asset Migration & Compatibility Guide

## 1. Zero-Rewrite Legacy Compatibility

Existing projects created before `MVP-11.5` continue working without manual migration:

- **Legacy `media_registry.json`**: `UnifiedAssetRegistry._load_raw()` automatically reads unmigrated entries from `<root>/media_registry.json` and exposes them as `version=1` `UnifiedAsset` records without modifying or deleting `media_registry.json`.
- **Logical `DEFAULT_ASSETS` Keys**: Existing `avfs-film` v1 files referencing `sets.modern_living_room`, `props.sofa_gray`, `actors.female_base`, etc. continue resolving via `resolve_asset()`. `validate_film_asset_references()` emits a non-blocking warning (not an error) if a logical default key is not explicitly registered in `UnifiedAssetRegistry`.
- **Legacy `series.json` / `film.json`**: Episodes with only `action_clips` or `actors` in `series.json` continue loading identically; new `props`, `sets`, and `references` keys in `series.json` are inherited automatically when present.

## 2. Gradual Migration Path

1. Instantiate `UnifiedAssetRegistry(projects_root)` (or call `avfs.project.get_project_asset_registry(projects_root)`).
2. Optionally call `register_scene_assets(registry, "living_room_01")` to populate logical scene/prop entries.
3. New media imports via `MediaAssetRegistry.import_media()` or MCP `register_asset` automatically write to `asset_registry.json` and `asset_store/`.
