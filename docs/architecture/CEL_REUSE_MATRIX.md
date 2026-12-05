# Cel Studio (`scorpile/CartoonAI`) → AVFS Module Reuse & Provenance Matrix

**Audit Date:** 2026-12-05  
**AVFS Baseline Commit:** `314e9d0` (`MVP-11.1`)  
**Reference Repository:** `https://github.com/scorpile/CartoonAI` (MIT License, Copyright (c) 2026 Cel Studio contributors)

## Classification Legend

- **A**: Directly reused source code (verbatim or near-verbatim port)
- **B**: Modified or adapted source code (structural/algorithmic adaptation from Cel Studio)
- **C**: Design patterns inspired by Cel Studio but independently implemented
- **D**: AVFS original implementation (3D film engine, AI Director, Hybrid Pipeline)
- **E**: Unused Cel Studio capabilities (available in `CartoonAI`, not yet leveraged in AVFS)
- **F**: Independently reimplemented in AVFS despite an equivalent Cel Studio capability

---

## 1. Source Provenance & Reuse Matrix

| Original Cel Studio Path (Lines) | AVFS Destination Path (Lines) | Class | History / Provenance Evidence | Measurable Overlap | Maintenance Owner |
|---|---|---|---|---|---|
| `celstudio/v2/anim.py` (97) | `prototype/src/avfs/easing.py` (84) | **B** | Imported in `3f9befc`; keeps all 13 `EASES`, `_back_out`, `_back_in`, `_elastic`, `_bounce`, `hash01`, `noise1`. Dropped `Track` class; added `apply_ease()` and type hints. | High (~80% algorithmic & formula overlap; exact constants `1.70158`, `7.5625`, `2166136261`) | AVFS Core (MIT-attributed) |
| `celstudio/v2/project.py` (1039) | `prototype/src/avfs/project.py` (303) | **F** | Created in `2f337d6` (`MVP-09`). Independently reimplemented `series.json` + `episodes/<ep>` + `revision` lock for `avfs-film` v1. Did **not** reuse `effective()`, `_strip()`, `references` inheritance, `warnings()`, `ScriptError(path=...)`, or `compile_project()`. | Low (~10–15% conceptual API overlap; independent implementation) | AVFS Core |
| `celstudio/mcp_server.py` (444) | `prototype/src/avfs/mcp_server.py` (394) | **C** | Created in `2f337d6` (`MVP-09`). Inspired by `CartoonAI`'s `_state`, `_home`, `configure()`, `FastMCP` registration, and `contact_sheet` concept, but rewritten to wrap `avfs.*` functions and pure-Python PNG stitching. Missing `render_video` async job + `render_status` polling and `apply_actions`. | Low (~15–20% structural pattern overlap) | AVFS Core |
| `celstudio/server.py` (207) | `prototype/src/avfs/server.py` (271) | **B** | Created in `2f337d6` (`MVP-09`), extended in `928ab1e`. Reuses `ThreadingHTTPServer`, `MAX_BODY`, CSP header string, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and byte-range `206 Partial Content` streaming logic; adapted routes for AVFS REST APIs. | Moderate (~45% HTTP handler & range-streaming structure) | AVFS Web Studio |
| `web/studio.html` (31), `web/studio.js` (2734), `web/studio.css` (133) | `prototype/web/studio.html` (33), `studio.js` (128), `studio.css` (13) | **C** | Created in `2f337d6`, extended in `928ab1e`. Minimalist UI inspired by Cel Studio's dark layout, project/shot sidebar, and preview/video stage, but independently written from scratch (128 lines vs 2,734 lines). | Very Low (<5% code overlap; layout concept only) | AVFS Web Studio |
| `celstudio/v2/direct.py` (708) | *(Not ported)* | **E** | Contains `@recorded` verb-logging DSL, `call_verb()`, `LAGS` (eyes lead, extremities drag), `EXPRESSIONS` presets, `Take`/`Prop`/`Shot`/`Film`. AVFS has no equivalent Python authoring DSL. | 0% | Unused (Candidate for P1) |
| `celstudio/v2/api.py` (1168) | `prototype/src/avfs/project.py` + `server.py` | **E / F** | `Service` layer (`keep_number_format`, `_Holder`, `copy_episode`, `series_convert`, `library` usage search, `check_script` dry-run). AVFS reimplemented basic CRUD in `mcp_server.py` + `server.py` without these helpers. | 0% direct code overlap | Unused (Candidate for P1) |
| `skills/cartoon-production/SKILL.md` (60) | *(Not ported)* | **E** | Structured agent production workflow (`Discover -> Read -> Learn Verbs -> Write with expected_revision -> Review -> Deliver`). AVFS has no equivalent agent skill in repo. | 0% | Unused (Candidate for P0/P1) |
| `celstudio/v2/i18n.py` (437) | *(Not ported)* | **E** | Bilingual (`en`/`es`) message rendering for errors and UI. | 0% | Unused (P2 optional) |
| `celstudio/model.py` (31) | `prototype/src/avfs/project.py` | **C** | `identifier` regex & `asset_path` sandbox concept mirrored in `validate_identifier()` and `resolve_project_dir()`. | Low | AVFS Core |
| `celstudio/v2/__main__.py` (71) | `prototype/src/avfs/cli.py` (166) | **D** | AVFS CLI (`validate`, `sample`, `render`, `export-protocol`, `plan`, `serve`) developed independently from `MVP-01`. | 0% | AVFS Core |
| `celstudio/v2/stage.py` (660), `puppet.py` (1160), `gfx.py` (74), `fx.py` (845) | `avfs/render/blender.py` (506), `software.py` (413) | **E (2D Excluded)** | 2D CPU Skia cut-out compositor (`skia-python`, `numpy`). Intentionally excluded; superseded by AVFS 3D Engine + Blender. | 0% (incompatible domain) | N/A (Excluded) |

---

## 2. AVFS Original 3D & Hybrid Modules (Class D)

| AVFS Module (Lines) | Milestone | Responsibility |
|---|---|---|
| `prototype/src/avfs/film.py` (354) | MVP-01..11.1 | `avfs-film` v1 JSON loader and strict validator |
| `prototype/src/avfs/timeline.py` (459) | MVP-01..11.1 | Quaternion SLERP, action blending, pose, gaze, contacts, camera evaluation |
| `prototype/src/avfs/actions.py` (307) | MVP-05 | 10 procedural 3D humanoid action clips & 19-bone rig definitions |
| `prototype/src/avfs/ik.py` (131) | MVP-06 | Two-bone analytical arm IK, body-clearance envelope, foot locking |
| `prototype/src/avfs/scene_registry.py` (141) | MVP-07 | Fixed stage registry (`living_room_01`) with bounds & interaction points |
| `prototype/src/avfs/spatial.py` (81) | MVP-07 | Semantic spatial resolver (`sit_on`, `stand_beside`, `move_toward`, `face_target`) |
| `prototype/src/avfs/director.py` (110) | MVP-07..08 | 7-shot Camera Director & 180-degree continuity check |
| `prototype/src/avfs/performance.py` (96) | MVP-08 | `PerformanceEvent` causal layer (`initiate`/`accept`/`reject`/`evade`) |
| `prototype/src/avfs/planner.py` (525) | MVP-06..08 | `StoryBeat` IR, `RuleBasedSemanticExtractor`, `LLMDirectorBackend`, compiler |
| `prototype/src/avfs/incremental.py` (234) | MVP-08 | Shot-level SHA-256 dependency hashing & `_avfs_cache.json` incremental render |
| `prototype/src/avfs/shot_ir.py` (61) | MVP-10 | Backwards-compatible Shot IR (`deterministic` / `generative` / `hybrid`) |
| `prototype/src/avfs/media_registry.py` (168) | MVP-10 | Sandboxed, SHA-256-deduplicated media asset registry (video/image/audio) |
| `prototype/src/avfs/video_gen.py` (151) | MVP-10 | Provider-independent async `VideoGenerationProvider` & `MockVideoGenerationProvider` |
| `prototype/src/avfs/continuity.py` (110) | MVP-10..11 | Non-blocking metadata continuity auditor (`check_basis="metadata_only"`) |
| `prototype/src/avfs/hybrid.py` (372) | MVP-10..11 | Hybrid timeline validator & Blender VSE assembler (heterogeneous clips + audio) |
| `prototype/src/avfs/production_report.py` (92) | MVP-11 | JSON/Markdown shot, media, and continuity report generator |
| `prototype/src/avfs/orientation.py` (134) | MVP-11.1 | `body_forward`, `head_forward`, `face_forward`, `gaze_direction`, `face_visibility` |
| `prototype/src/avfs/render/blender.py` (506) | MVP-03..11.1 | Procedural smooth-skinned 19-bone humanoid + stylized face + Workbench/FFmpeg |
| `prototype/src/avfs/render/software.py` (413) | MVP-03 | Zero-dependency pure-Python 3D software preview rasterizer |
| `prototype/src/avfs/assets.py` (99) | MVP-03..07 | Logical proxy asset dimensions & colors |
| `prototype/src/avfs/protocol.py` (58) | MVP-03 | Legacy `ActorCommand` v0.1 JSON exporter (for dormant C# SL/UVW scaffold) |

---

## 3. Quantitative Reuse Summary

- **Relevant original Cel Studio modules inspected**: **18** (`mcp_server.py`, `model.py`, `server.py`, `v2/__main__.py`, `anim.py`, `api.py`, `direct.py`, `fx.py`, `gfx.py`, `i18n.py`, `project.py`, `puppet.py`, `stage.py`, `web/studio.html`, `web/studio.js`, `web/studio.css`, `skills/cartoon-production/SKILL.md`, `celstudio/__main__.py`)
- **Directly reused verbatim (Class A)**: **0**
- **Modified or adapted source code (Class B)**: **2** (`anim.py` -> `easing.py`; `server.py` -> `avfs/server.py`)
- **Inspired / independently implemented (Class C)**: **3** (`mcp_server.py`, `model.py`, `web/studio.*`)
- **Independently reimplemented equivalents despite existing Cel Studio code (Class F)**: **2** (`v2/project.py` -> `avfs/project.py`; `v2/api.py` CRUD helpers -> `mcp_server.py`/`server.py`)
- **Unused but high-value Cel Studio capabilities (Class E, excluding 2D Skia)**: **5** (`v2/direct.py`, `v2/project.py` two-tier `script.json`->`film.json` + `ScriptError(path)` + `references`, `v2/api.py` `keep_number_format` + `library` usage + async `render_video`/`render_status`, `skills/cartoon-production/SKILL.md`, `web/studio.js` full timeline/editor)
- **Limitation on exact overlap measurement**: Line-by-line AST/diff overlap cannot be computed automatically across `v2/project.py` vs `avfs/project.py` or `web/studio.js` because AVFS targets 3D `avfs-film` v1 JSON rather than `schema_version: 2` 2D Skia channels; overlap figures above are based on direct manual inspection of both source trees.
