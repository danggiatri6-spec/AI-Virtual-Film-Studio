# Unified Asset Registry Architecture (`MVP-11.5`)

**Module:** `prototype/src/avfs/assets.py` (`UnifiedAsset`, `UnifiedAssetRegistry`)  
**Validation:** `prototype/src/avfs/asset_validation.py` (`validate_film_asset_references`)

## 1. Unified Asset Model

`UnifiedAsset` provides one common versioned record for both physical media files (`video`, `image`, `audio`, `generated_output`) and logical/structured assets (`scene`, `prop`, `environment`, `character_reference`, `wardrobe_reference`, `hair_reference`, `accessory_reference`, `other`):

- **Identity & Versioning**: `asset_id` (validated against `^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$` with no `..`), `version` (1-based integer), `created_at`, `updated_at`.
- **Storage & Integrity**: `storage_uri` (relative to registry root inside `asset_store/`), `file_extension`, `file_size`, `sha256`. Logical assets keep `storage_uri=None`.
- **Semantic Metadata**: `asset_type`, `name`, `description`, `media_type`, `metadata`, `tags`, `source`.

## 2. Storage, Deduplication & Sandboxing

- All physical assets are copied into `<root>/asset_store/<asset_id>_v<version><ext>`.
- **SHA-256 Deduplication**: Before copying a file, `register_asset()` computes its SHA-256 digest. If an identical digest already exists, it returns `(existing_asset, True)` without duplicating file storage.
- **Path Sandboxing**: `resolve_storage_path()` rejects `..`, absolute paths, and any resolved path outside `self.root`.
- **Integrity Verification**: `verify_asset()` confirms file existence and recalculates SHA-256 against the stored digest.

## 3. Domain Registry Integration

- **Media Registry (`media_registry.py`)**: `MediaAssetRegistry` remains the media-specific facade (magic-byte header checks for PNG/JPEG/WAV/MP4/MOV/WebM, `duration`/`resolution`/`frame_rate`), delegating all storage, hashing, and sandboxing to `UnifiedAssetRegistry`.
- **Scene Registry (`scene_registry.py`)**: Retains spatial layout, bounds, and interaction points (`living_room_01`), and exposes `register_scene_assets()` to link scenes and props into `UnifiedAssetRegistry`.
- **Project Inheritance (`project.py`)**: `load_effective_film()` merges `series.json` shared `action_clips`, `actors`, `props`, `sets`, and `references` into episodes without mutating `series.json`.

## 4. Reference Validation & MVP-12 Contract

- `validate_film_asset_references(film, registry)` returns `{"errors": [...], "warnings": [...]}` with exact JSON paths (e.g. `scenes[0].shots[2].media_asset`, `scenes[0].actors[0].reference_set_id`).
- **MVP-12 Character Consistency Manager Contract**: MVP-12 will store character identity sheets (`character_reference`), outfits (`wardrobe_reference`), hairstyles (`hair_reference`), and accessories (`accessory_reference`) in `UnifiedAssetRegistry`, referencing them by `(asset_id, version)` from `series.json` and `actors[].reference_set_id`.
