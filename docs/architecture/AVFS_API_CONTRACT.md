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
| `GET` | `/api/projects` | List all projects (`{projects: [...]}`) |
| `POST` | `/api/projects` | Create project (`project_id`, `title`, `kind`, `fps`) |
| `GET` | `/api/projects/<pid>` | Project summary (`revision`, `title`, `fps`, `duration`, `scene_count`, `shot_count`, `actor_count`, `film`) |
| `GET` | `/api/projects/<pid>/film` | Effective film JSON + `revision` |
| `POST` | `/api/projects/<pid>/script` | Import & parse screenplay text (`script`, optional `expected_revision`) |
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
