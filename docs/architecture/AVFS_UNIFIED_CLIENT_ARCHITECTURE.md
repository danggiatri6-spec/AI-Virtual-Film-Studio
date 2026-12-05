# AVFS Unified Client & Local/Cloud Architecture (MVP-12.0 Audit)

Audited against GitHub `main` (`5814076dad2614872721781e3d77cf4c751c8da0`, 109 passing pytest tests).

## 1. Current Architecture Audit

| Area | Current State on `main` | Classification |
| --- | --- | --- |
| **Web Studio Frontend** | `prototype/web/` contains 3 static vanilla files (`studio.html`, `studio.js`, `studio.css`). No bundler, no TypeScript, no component hierarchy, no Chinese consumer UX. | **Needs Replacement / New React + TS Engineering** |
| **HTTP API (`avfs.server`)** | `ThreadingHTTPServer` in `prototype/src/avfs/server.py` with byte-range MP4 streaming, CSP headers, `/api/projects`, `/api/media`, `/api/series/<sid>/episodes`, `/api/jobs*`, `/api/projects/<pid>/{film,continuity,actor,camera,shot-meta,preview,final,generate}`. | **Adaptable** (needs `/api/health`, `/api/runtime`, `/api/projects/<pid>` detail, `/api/projects/<pid>/script`, bearer token auth for local loopback, CORS/dev proxy support, SSE/polling) |
| **MCP Tools (`avfs.mcp_server`)** | Wraps `project`, `planner`, `timeline`, `director`, `incremental`, `render`, `assets`, `jobs`. Shared in-process `_state["projects_root"]`. | **Directly Reusable** (preserved intact; HTTP server calls `mcp_server` + `JobManager`) |
| **Job System (`avfs.jobs`, `avfs.job_workers`)** | SQLite WAL-backed `JobManager` with `job_attempts`, `result_json`, `executor_metadata`, `completion_metadata`, `retry_safe`, `recover_interrupted_jobs()`, and 5 executors (`blender_render`, `ai_video_generation`, `continuity_review`, `media_processing`, `film_assembly`). | **Directly Reusable with Minor Hardening** (queued jobs on restart are left `queued` and need explicit `resume_queued_jobs()` / API dispatch) |
| **Asset Registry (`avfs.assets`, `avfs.media_registry`)** | `UnifiedAssetRegistry` (content-addressed SHA-256, versioning, sandboxed paths, series/episode scoping) and `MediaAssetRegistry`. | **Directly Reusable** (storage abstraction boundary needed for future cloud object storage) |
| **Project & Film Data Model (`avfs.project`, `avfs.film`, `avfs.shot_ir`)** | File-backed series/episode inheritance, optimistic revision locking (`RevisionConflictError` -> HTTP 409), `avfs-film` v1 schema, Shot IR (`deterministic`, `generative`, `hybrid`). | **Directly Reusable** |
| **Blender Dispatch (`avfs.render.blender`)** | `find_blender()` checks `AVFS_BLENDER_PATH`, `PATH`, and `C..F:\Program Files\Blender Foundation\Blender *\blender.exe`; executes headless subprocess (`blender -b -P ...`) with `keep_frames=False` MP4 output. | **Directly Reusable** for Local Portable; **Needs Worker Isolation** for Cloud |
| **Video Processing (`avfs.hybrid`, `avfs.video_gen`)** | `MockVideoGenerationProvider` and `VideoGenerationProvider` protocol; `render_hybrid_film` composites deterministic + generative shots. | **Directly Reusable** (cloud requires server-side provider credentials, never in browser) |
| **Local Data Paths & Config** | `AVFS_PROJECTS` env var or `projects/` under CWD; `.avfs_jobs.db`, `.avfs_assets.db`, `.gen_work` under `projects_root`. | **Adaptable** (Local Portable needs Electron-managed `userData` / portable data directory + dynamic loopback port + random session token) |
| **Windows Compatibility** | Python 3.12.8 venv, Blender 4.4.0 auto-detection, SQLite WAL with `busy_timeout=5000`, `ThreadingHTTPServer`. | **Directly Reusable** |
| **Test Coverage** | 109 pytest tests covering timeline, IK, planner, director, hybrid shots, assets, jobs, unification, and live Blender render. Zero frontend/Electron tests. | **Directly Reusable** (needs Vitest/React Testing Library + Python-Frontend integration tests) |

## 2. Capability Classification Summary

### Directly Reusable
- Python core domain engine: `film.py`, `shot_ir.py`, `timeline.py`, `ik.py`, `actions.py`, `performance.py`, `orientation.py`, `spatial.py`, `director.py`, `planner.py`, `continuity.py`, `hybrid.py`, `incremental.py`, `production_report.py`.
- `project.py` (series/episode inheritance, revision locking) and `assets.py` / `media_registry.py` / `asset_validation.py`.
- `jobs.py` & `job_workers.py` (SQLite WAL job persistence, attempt history, reconciliation guard).
- `mcp_server.py` (all existing MCP tools remain untouched).

### Needs Adaptation
- `server.py`: Add `/api/health`, `/api/runtime`, `/api/projects/<pid>` (GET), `/api/projects/<pid>/script` (POST), `/api/assets` (unified asset query), loopback-only binding with dynamic port (`--port 0` / `AVFS_PORT`), optional random bearer token (`AVFS_AUTH_TOKEN`) for Local Portable Electron security, and SSE `/api/jobs/<jid>/events` (or clean polling).
- `jobs.py`: Add `resume_queued_jobs()` so `queued` jobs persisted before a restart can be dispatched cleanly on startup without duplicating `running` jobs or blindly retrying `retry_safe=False` tasks.

### Needs to Be Added
- Unified React + TypeScript + Vite frontend (`app/`):
  - `app/`, `pages/`, `components/`, `features/`, `services/`, `platform/`, `stores/`, `types/`.
  - Consumer-friendly Chinese-first AI short-drama UI with 5 main navigation tabs: 我的作品, 剧本创作, 角色与场景, 镜头与成片, 设置.
  - `PlatformAdapter` (`LocalPlatform` & `CloudPlatform`) + `CoreApiClient`.
- Electron Windows x64 shell (`desktop/`):
  - Context Isolation enabled, `nodeIntegration: false`, strict `preload.ts` IPC bridge.
  - Spawns Python Core on `127.0.0.1` with dynamic port and random per-session `AVFS_AUTH_TOKEN`, shuts down cleanly on quit.
- Frontend unit tests (Vitest + Testing Library) and real Python Core <-> React API integration tests.

## 3. Actual Blockers for Cloud Execution

1. **Single-node SQLite & local filesystem**: `JobManager` (`sqlite3`) and `UnifiedAssetRegistry` (`projects_root` local files) assume a single host filesystem; multi-replica cloud API servers require PostgreSQL + shared Object Storage (S3/GCS/OSS).
2. **In-process worker threads**: `JobManager._dispatch` spawns `threading.Thread` inside the API process; cloud deployment must separate the HTTP API tier from independent Blender/AI worker processes.
3. **No authentication / multi-tenant isolation**: `server.py` currently has no user accounts, JWT/session validation, or per-user project ACLs (MVP-12.0 adds local session bearer token auth and `CloudPlatform` interface boundaries; full multi-tenancy is deferred).
4. **Local Blender executable assumption**: `find_blender()` expects a local desktop Blender binary; cloud rendering requires dedicated GPU/CPU Blender worker containers.

## 4. Target Local vs. Cloud Boundaries

- **Runtime Environment**: `local` (Electron + loopback Python Core + SQLite + local disk) vs `cloud` (Browser + HTTPS API + future PostgreSQL + Object Storage + independent workers).
- **Logical Adapters**:
  - `CoreApiClient`: unified HTTP/SSE request client with bearer token injection and structured error mapping.
  - `StorageAdapter`: logical interface separating local filesystem paths from future object-storage presigned URLs.
  - `DatabaseAdapter` / `JobExecution`: `JobManager` continues using SQLite locally while keeping SQL isolated inside `jobs.py` / `assets.py` for future PostgreSQL migration.
