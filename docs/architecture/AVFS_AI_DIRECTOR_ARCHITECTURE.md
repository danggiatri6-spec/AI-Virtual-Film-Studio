# AVFS AI Director & Hybrid Shot Production Architecture (MVP-12.2 Audit)

Audited against GitHub `main` (`47c90681289dc191add787185d603c5630536cb4`).

## 1. Existing Capability Audit

1. **Shot IR (`avfs.shot_ir`)**:
   - `ShotIR` already includes `shot_id`, `scene_id`, `duration`, `production_mode` (`deterministic` | `generative` | `hybrid`), `characters`, `environment`, `camera_description`, `visual_style`, `story_beat`, `input_references`, `continuity_in`, `continuity_out`, `production_status`, `media_asset`, and `generation_metadata`.
   - Gap: Does not yet carry a structured `ShotProductionDecision` (8-dimension analysis, required/unsupported capabilities, degraded constraints, fallback plan, user override).
2. **Planner (`avfs.planner`)**:
   - `LLMDirectorBackend(fallback_to_rules=True)` + `RuleBasedSemanticExtractor` + `compile_story_plan_to_film` already convert natural-language screenplay text into `StoryPlan` -> `StoryBeat` -> `PerformanceEvent` -> validated `avfs-film` JSON with `direct_shot()` camera framing and `validate_shot_continuity()`.
3. **Blender Executor (`avfs.actions`, `avfs.render.blender`)**:
   - Supports 10 procedural action clips (`hold_hug`, `hug`, `idle`, `look_at`, `reach`, `release_hug`, `sit`, `stand_up`, `turn`, `walk`), 19-bone humanoid rig with stylized head/eye orientation (`avfs.orientation`), two-bone arm IK, contact clearance, foot locking, and Blender 4.4.0 MP4 rendering (`keep_frames=False`).
   - Does NOT support complex facial lip-sync/micro-expressions, crowd physics, cloth/fluid simulation, or arbitrary unmodeled props.
4. **Provider Adapter (`avfs.video_gen`)**:
   - Defines `VideoGenerationProvider` protocol (`generate_video`, `get_generation_status`, `retrieve_video`, `cancel_generation`) and `MockVideoGenerationProvider` (`mock-video-provider` / `mock-gen-v1`). No live commercial API key adapter is bundled.
5. **JobManager (`avfs.jobs`, `avfs.job_workers`)**:
   - SQLite WAL-backed `JobManager` persists `result_json`, `output_assets`, `error`, `executor_metadata`, `completion_metadata`, `job_attempts`, and `retry_safe` guards across restarts.
6. **Unified Asset Registry (`avfs.assets`, `avfs.media_registry`)**:
   - `job_workers.py` automatically registers Blender/Assembly MP4 outputs (`asset_type="video"`) and AI Video outputs into `UnifiedAssetRegistry` / `MediaAssetRegistry` with SHA-256 deduplication.
7. **Film Assembly (`avfs.hybrid`)**:
   - `validate_hybrid_timeline` checks timeline contiguity, `media_asset` existence, `media_trim`, and `audio_tracks`; `render_hybrid_film` composites deterministic shots, generative `media_asset` clips, and audio tracks into an MP4.

## 2. Classification Matrix

| Capability | Status | Notes |
| --- | --- | --- |
| `ShotIR`, `StoryPlan`, `compile_story_plan_to_film` | **Directly Reusable** | Core narrative & film IR |
| `ACTION_LIBRARY` (10 clips), `blender.py`, `hybrid.py` | **Directly Reusable** | Deterministic rendering & hybrid assembly |
| `JobManager`, `UnifiedAssetRegistry`, `VideoGenerationProvider` | **Directly Reusable** | Execution, asset registration, provider abstraction |
| `server.py` & `ShotsAndFilmPage.tsx` | **Needs Adaptation** | Expose AI Director planning, per-shot decision/override, and production execution |
| `avfs.ai_director` (`ShotProductionDecision`, `ProductionPlan`) | **New Development** | 8-dimension analysis, capability matching, conservative unknown handling, fallback/manual review |
| Live Commercial Video API / Lip-Sync Facial Rig | **Currently Unavailable** | Unknown/unconfigured external capabilities must not be assumed supported |

## 3. AI Director Decision & Scheduling Flow

```text
剧本 / StoryBeat / ShotIR
        │
        ▼
  AI Director (8-dimension analysis + capability check)
        ├──► blender         ──► JobManager(blender_render)
        ├──► ai_video        ──► JobManager(ai_video_generation)
        ├──► hybrid          ──► JobManager(blender_render + ai_video + film_assembly)
        ├──► external_import ──► MediaAssetRegistry import
        └──► manual_review   ──► Blocked until user confirms degradation or overrides
```

- Unknown or unverified capabilities (e.g., realistic facial dialogue when no facial rig exists, or `ai_video` when no live provider is configured and mock is disallowed) are placed in `unsupported_capabilities` and never assumed supported.
- When critical constraints fail, `selected_mode` becomes `manual_review` with explicit `degraded_constraints` and `fallback_plan` until the user confirms or applies `user_override`.
