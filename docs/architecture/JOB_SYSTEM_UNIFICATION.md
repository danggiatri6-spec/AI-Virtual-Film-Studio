# Job System Unification (MVP-11.7)

## Single Authoritative Source of Truth

All AVFS background and synchronous production tasks now share one authoritative SQLite-backed `JobManager` (`<projects_root>/.avfs_jobs.db`):

- **Removed legacy `StudioBackend.jobs` & `StudioBackend.start_job`**: `avfs.server.StudioBackend` no longer maintains an in-memory task dictionary.
- **Unified Web Studio routes**:
  - `POST /api/projects/<pid>/preview` → submits a `blender_render` job (`mode="preview"`, `keyframes_only=True`).
  - `POST /api/projects/<pid>/final` → submits a `blender_render` job (`mode="final"`).
  - `POST /api/projects/<pid>/generate` → submits an `ai_video_generation` job.
  - `GET /api/jobs`, `POST /api/jobs`, `GET /api/jobs/<jid>`, `GET /api/jobs/<jid>/history`, `POST /api/jobs/<jid>/cancel`, `POST /api/jobs/<jid>/retry`.
- **Compatibility Adapter**: `StudioBackend.serialize_job(job)` derives `"id"` and `"kind"` directly from `Job.job_id` and `Job.job_type` without maintaining separate state.
- **Web UI Polling (`prototype/web/studio.js`)**: `pollJob(jid)` polls `/api/jobs/${jid}` and handles unified statuses (`succeeded` / `completed`, `failed`, `cancelled`) and progress percentages.

## Persistent Rich Results

- `JobManager` persists `result_json`, `output_assets`, `error`, `completion_metadata`, `executor_metadata`, `worker_owner`, and `retry_safe` directly in SQLite (`jobs` and `job_attempts`).
- `get_job_result(job_id)` reads `result_json` directly from SQLite and works across process restarts.
- Non-serializable executor results (`TypeError` / `ValueError` from `json.dumps(..., allow_nan=False)`) fail explicitly with `NON_SERIALIZABLE_RESULT` rather than silently dropping data.
- Binary video/image bytes are never stored in SQLite; only `UnifiedAssetRegistry` asset IDs and JSON metadata are persisted.
