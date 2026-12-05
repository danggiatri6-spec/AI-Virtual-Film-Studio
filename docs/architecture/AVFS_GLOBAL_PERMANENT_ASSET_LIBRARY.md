# AVFS Global Permanent Asset Library (MVP-12.6)

## 1. Two-Tier Asset Architecture

- **Global Asset Library (`avfs.global_assets.GlobalAssetLibrary`)**:
  - Stored independently at `<projects_root>/.avfs_global_assets/global_assets.db` (SQLite) and `<projects_root>/.avfs_global_assets/files/`, mirrored into `UnifiedAssetRegistry`.
  - Supports 10 global types: `CHARACTER`, `ENVIRONMENT`, `PROP`, `COSTUME`, `MODEL_3D`, `CHARACTER_REFERENCE`, `ENVIRONMENT_REFERENCE`, `VISUAL_STYLE`, `MATERIAL`, `OTHER`.
  - Every asset has a permanent `global_asset_id` and immutable `GlobalAssetVersion` snapshots (`version_id`, `version_number`, `parent_version_id`, `content_hash`).
- **Project Asset Library (`project_asset_refs` + `bible.json`)**:
  - Binds global assets into a project using either `REFERENCE` (read-only structural reference) or `FORK` (independent branch with lineage tracking).
  - Separates permanent character identity from `project_role` (e.g., lead in Project A vs supporting role in Project B).
- **Project Deletion Protection & Backup/Restore**:
  - `delete_project()` only calls `detach_project(project_id)` to remove project reference rows; global assets and other projects are never deleted.
  - `export_backup()` and `restore_backup()` package and restore `global_assets.db` + all stored asset files as a portable `.zip` archive.
