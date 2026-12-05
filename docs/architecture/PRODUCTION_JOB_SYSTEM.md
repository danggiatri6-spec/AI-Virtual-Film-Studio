# AVFS Unified Production Job System

## Overview

The **Unified Production Job System** (`avfs.jobs`, `avfs.job_workers`) provides persistent, thread- and process-safe asynchronous execution for AVFS production workloads without requiring external broker infrastructure (such as Celery or Redis).

## Job Model

Each job is represented by `avfs.jobs.Job` and persisted in SQLite (`PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;`) at `<projects_root>/.avfs_jobs.db`:

| Field | Type | Description |
| --- | --- | --- |
| `job_id` | `str` | Unique job identifier (`job_<12-hex>`) |
| `project_id` | `str` | Target project ID |
| `episode_id` | `str \| None` | Optional episode ID |
| `job_type` | `str` | One of `blender_render`, `ai_video_generation`, `continuity_review`, `media_processing`, `film_assembly` |
| `status` | `str` | One of `queued`, `running`, `succeeded`, `failed`, `cancelled` |
| `progress` | `float` | Normalized progress in `[0.0, 1.0]` |
| `input_revision` | `int \| None` | Optional film revision snapshot |
| `input_parameters` | `dict[str, Any]` | JSON-serialized job parameters |
| `output_assets` | `list[str]` | Asset IDs registered in `UnifiedAssetRegistry` |
| `error` | `dict[str, Any] \| None` | Structured error (`code`, `message`, `details`) |
| `attempt_count` | `int` | Number of execution attempts |
| `created_at` | `str` | UTC ISO-8601 timestamp |
| `started_at` | `str \| None` | UTC ISO-8601 start timestamp |
| `completed_at` | `str \| None` | UTC ISO-8601 completion timestamp |
| `idempotency_key` | `str \| None` | Optional deduplication key |

## Worker Executors (`avfs.job_workers`)

`register_default_executors(manager, projects_root, video_provider=None)` wires all five `JOB_TYPES`:

- **`blender_render`**: Invokes `render_with_blender` / `render_scene` (with `keep_frames=False` by default per the Global Development Output Policy) and registers the resulting MP4 in `UnifiedAssetRegistry`.
- **`ai_video_generation`**: Submits generation requests to `VideoGenerationProvider` (`MockVideoGenerationProvider` by default) and registers the retrieved video asset in `MediaAssetRegistry` / `UnifiedAssetRegistry`.
- **`continuity_review`**: Runs `check_continuity` and `validate_film_asset_references` against the effective film document.
- **`media_processing`**: Registers or verifies media assets via `MediaAssetRegistry`.
- **`film_assembly`**: Invokes `render_hybrid_film` and registers the assembled MP4 in `UnifiedAssetRegistry`.

## MCP & Web Studio Integration

- **MCP (`avfs.mcp_server`)**: Exposes `submit_job`, `get_job`, `list_jobs`, `cancel_job`, and `retry_job`. `render_final_film(..., async_mode=False)` executes through `JobManager` (`blender_render`) while preserving the synchronous render result dictionary when `async_mode=False`.
- **Web Studio (`avfs.server`)**: Exposes `GET /api/jobs`, `POST /api/jobs`, `GET /api/jobs/<job_id>`, `POST /api/jobs/<job_id>/cancel`, and `POST /api/jobs/<job_id>/retry` on `StudioBackend.job_manager`.

## Structured Validation Issues

`FilmFormatError.to_issue()` (`avfs.film`) and `validate_film_asset_references` (`avfs.asset_validation`) emit structured validation issues with `code`, `severity`, `json_path`, `message`, and `suggested_fix`.
