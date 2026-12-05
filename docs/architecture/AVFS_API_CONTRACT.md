# AVFS Unified HTTP & SSE API Contract (MVP-12.0)

All Local Portable and Cloud Web clients communicate with AVFS Python Core through this contract.

## Authentication & Transport

- **Local Portable**: Loopback-only (`127.0.0.1`), dynamically allocated port (`--port 0`), random per-session `Authorization: Bearer <token>` (or `?token=<token>` for `<video>`/`<img>` media streaming).
- **Cloud Web**: HTTPS with user bearer token and project-level isolation.
- `/api/health` is unauthenticated so Electron / load-balancer probes can check liveness. All other `/api/*` endpoints return `401 {"error": "Unauthorized", "code": "UNAUTHORIZED"}` when `auth_token` is configured and missing/invalid.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Liveness & `auth_required` check |
| `GET` | `/api/runtime` | Runtime mode, `projects_root`, Blender availability, job counts |
| `GET` | `/api/projects` | List all projects (`?q=` optional search filter) |
| `POST` | `/api/projects` | Create project (`project_id`, `title`, `kind`, `fps`) |
| `GET` | `/api/projects/<pid>` | Project summary (`revision`, `title`, `description`, `updated_at`, `fps`, `duration`, `scene_count`, `shot_count`, `actor_count`, `film`) |
| `PATCH` | `/api/projects/<pid>` | Update `title` / `description` with optional `expected_revision` |
| `DELETE` | `/api/projects/<pid>` | Delete sandboxed project directory |
| `GET` | `/api/projects/<pid>/film` | Effective film JSON + `revision` |
| `GET` / `PUT` | `/api/projects/<pid>/script` | Read or save raw script text (`script.txt`) with `expected_revision` |
| `POST` | `/api/projects/<pid>/script` | Save and directly compile screenplay into film |
| `POST` | `/api/projects/<pid>/analyze` | Submit `script_analysis` job (`LLMDirectorBackend` with `rule_based` fallback) |
| `GET` / `PUT` | `/api/projects/<pid>/analysis` | Read or save/confirm structured script analysis (`analysis.json`) |
| `GET` / `PUT` | `/api/projects/<pid>/cast` | Read or save/confirm project characters, scenes, and `UnifiedAssetRegistry` references |
| `POST` | `/api/projects/<pid>/assets` | Register a project-scoped reference asset in `UnifiedAssetRegistry` |
| `POST` | `/api/projects/<pid>/shots/generate` | Compile confirmed analysis into traceable `avfs-film` shots |
| `GET` | `/api/projects/<pid>/shots` | List structured shots (`shot_id`, `scene_id`, `actors`, `description`, `story_beat`, `production_status`) |
| `PATCH` | `/api/projects/<pid>/shots/<sid>` | Update shot `description`, `production_status`, `actors`, or `camera` |
| `POST` | `/api/projects/<pid>/shots/<sid>/regenerate` | Submit `blender_render` or `ai_video_generation` job for a single shot |
| `POST` | `/api/projects/<pid>/director/plan` | Run AI Director 8-dimension analysis and persist `production_plan.json` |
| `GET` | `/api/projects/<pid>/director/plan` | Read persisted `ProductionPlan` |
| `PATCH` | `/api/projects/<pid>/director/plan/shots/<sid>` | Override or confirm a shot's `ShotProductionDecision` |
| `POST` | `/api/projects/<pid>/director/execute` | Execute `ProductionPlan` via `JobManager` (`film_assembly`) and register MP4 output |
| `GET` | `/api/providers` | List configured video providers (`gemini`, `runway`, `mock`) and 12-item capability matrix (no secrets exposed) |
| `GET` | `/api/projects/<pid>/generation-attempts` | List `GenerationAttempt` history (cost, inputs, outputs, failures, retries) |
| `POST` | `/api/projects/<pid>/generation-attempts/<aid>/resume` | Resume polling an external `provider_task_id` after restart |
| `GET` | `/api/assets/<aid>/file` | Serve registered `UnifiedAssetRegistry` image/video asset |
| `GET` / `PUT` | `/api/projects/<pid>/shots/<sid>/keyframes` | Read or update/confirm `KeyframePlan` for a shot |
| `POST` | `/api/projects/<pid>/shots/<sid>/keyframes/plan` | Generate `uniform` / `action_dense` / manual `KeyframePlan` |
| `POST` | `/api/projects/<pid>/shots/<sid>/keyframes/render` | Render keyframes via Blender 4.4.0 and optional 6s action preview MP4 |
| `POST` | `/api/projects/<pid>/shots/<sid>/keyframes/generate-video` | Adapt `KeyframeVideoInput` to provider capability mode and submit generation job |
| `POST` | `/api/projects/<pid>/preview` | Submit `blender_render` preview job |
| `POST` | `/api/projects/<pid>/final` | Submit `blender_render` final MP4 job |
| `POST` | `/api/projects/<pid>/generate` | Submit `ai_video_generation` job |
| `GET` | `/api/assets` | List unified assets (`?asset_type=...&tag=...`) |
| `GET` | `/api/media` / `/api/media/<aid>/file` | List media & byte-range stream media files |
| `GET` | `/api/jobs` | List jobs (`?project_id=...&status=...&job_type=...`) |
| `POST` | `/api/jobs` | Submit typed job |
| `GET` | `/api/jobs/<jid>` | Query job state, progress, `result`, `error`, `attempt_history` |
| `GET` | `/api/jobs/<jid>/events` | Server-Sent Events (`text/event-stream`) job progress stream |
| `GET` | `/api/jobs/<jid>/history` | Query `job_attempts` history |
| `POST` | `/api/jobs/<jid>/cancel` | Cancel queued/running job |
| `POST` | `/api/jobs/<jid>/retry` | Retry failed/cancelled job (`force_reconcile` for external providers) |
