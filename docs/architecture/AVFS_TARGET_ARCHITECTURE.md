# AVFS Target Architecture — Unified 3D Cel Studio

**Baseline:** `AI-Virtual-Film-Studio` (`314e9d0`) + `CartoonAI` (`scorpile/CartoonAI`)  
**Principle:** Cel Studio provides the production framework; AVFS provides the 3D & hybrid film engine; Blender provides 3D rendering. The 2D Skia compositor (`celstudio/v2/stage.py`, `puppet.py`, `gfx.py`, `fx.py`) is **excluded**.

---

## 1. Nine-Layer Target Architecture

```text
+-----------------------------------------------------------------------------+
| 1. Cel Studio Production Framework  [Adapted / Inherited]                   |
|    - project.py (series.json, episodes/<ep>, revision lock, references)     |
|    - mcp_server.py (sandboxed MCP tools, async job_id + render_status)      |
|    - server.py + web/ (ThreadingHTTPServer, CSP, Range MP4, Web Studio)     |
|    - skills/avfs-production/SKILL.md (agent workflow & review discipline)   |
+-----------------------------------------------------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------------+
| 2. AVFS Film DSL & Compiler         [Adapted + AVFS Original]               |
|    - avfs-film v1 schema & path-aware validator (film.py)                   |
|    - Optional Python authoring verbs + LAGS/EXPRESSIONS (from direct.py)    |
+-----------------------------------------------------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------------+
| 3. AI Director & Agent Orchestration [AVFS Original]                        |
|    - StoryBeat IR -> LLMDirectorBackend / RuleBasedSemanticExtractor        |
|    - Camera Director (7 shot types, 180-deg axis rule, bounds clamping)     |
+-----------------------------------------------------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------------+
| 4. Character, Scene & Asset Management [Unified AVFS + Cel Inheritance]     |
|    - series.json shared library + assets.py + scene_registry.py             |
|    - media_registry.py (SHA-256 deduplicated video/image/audio store)       |
|    - Planned MVP-12 Character Consistency Manager (references + identity)     |
+-----------------------------------------------------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------------+
| 5. Shot IR & Performance Planning    [AVFS Original]                        |
|    - shot_ir.py (deterministic | generative | hybrid)                       |
|    - performance.py (PerformanceEvent, causal initiate/accept/reject/evade) |
|    - actions.py, ik.py, spatial.py, orientation.py, easing.py (from anim.py)|
+-----------------------------------------------------------------------------+
          |                                             |
          v                                             v
+-----------------------------------+   +-------------------------------------+
| 6. Blender Deterministic Engine   |   | 7. AI Video Provider Adapters       |
|    [AVFS Original]                |   |    [AVFS Original]                  |
|    - Smooth-skinned 19-bone rig   |   |    - VideoGenerationProvider        |
|    - Stylized facial geometry     |   |    - Async generate/status/retrieve |
|    - Preview / Final / Shot modes |   |    - MockVideoGenerationProvider    |
|    - incremental.py (SHA-256)     |   |    - Future HTTP/ComfyUI adapters   |
+-----------------------------------+   +-------------------------------------+
          |                                             |
          +----------------------+----------------------+
                                 |
                                 v
+-----------------------------------------------------------------------------+
| 8. Hybrid Timeline & Film Assembly   [AVFS Original]                        |
|    - hybrid.py (Blender PNGs + imported/AI MP4s + stills + WAV/MP3 audio)   |
|    - Heterogeneous FPS/resolution fit, trimming, Blender VSE MP4 export     |
+-----------------------------------------------------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------------+
| 9. Continuity & Quality Assurance    [AVFS Original]                        |
|    - continuity.py (non-blocking metadata warnings, motion_direction)       |
|    - orientation.py (body/head/face/gaze geometric metadata)                |
|    - production_report.py (JSON/MD shot & media inventory)                  |
+-----------------------------------------------------------------------------+
```

---

## 2. Code Provenance Boundaries

| Layer | Inherited / Adapted from Cel Studio | Original AVFS Implementation |
|---|---|---|
| **1. Production Framework** | `server.py` (HTTP + Range streaming), `mcp_server.py` (tool surface & sandboxing), `project.py` (series/episode + revision), `SKILL.md` | `cli.py`, `StudioBackend` hybrid/media routes |
| **2. Film DSL & Compiler** | `direct.py` (`@recorded`, `LAGS`, `EXPRESSIONS` — planned P1), `keep_number_format` | `film.py` (`avfs-film` v1 validator) |
| **3. AI Director** | — | `planner.py`, `director.py` |
| **4. Assets & Scenes** | `series.json` library & `references` inheritance pattern | `assets.py`, `scene_registry.py`, `media_registry.py` |
| **5. Shot IR & Performance** | `anim.py` → `easing.py` (13 `EASES`, `hash01`, `noise1`) | `shot_ir.py`, `performance.py`, `timeline.py`, `actions.py`, `ik.py`, `spatial.py`, `orientation.py` |
| **6. Blender Engine** | — | `render/blender.py`, `render/software.py`, `incremental.py` |
| **7. AI Video Adapters** | — | `video_gen.py` |
| **8. Hybrid Assembly** | — | `hybrid.py` |
| **9. Continuity & QA** | — | `continuity.py`, `production_report.py`, `test_mvp*` suite |

---

## 3. Single Source of Truth Rules

1. **One Film Format**: `avfs-film` v1 is the sole runtime format. No `schema_version: 2` 2D channel format.
2. **One Asset Resolution Chain**: `Episode local override` → `Series shared library (series.json)` → `AVFS Registry (assets.py / scene_registry.py / media_registry.py)`.
3. **One Timeline Evaluator**: `timeline.py` (`evaluate_scene`) drives both `software.py` and `blender.py`; `hybrid.py` orchestrates `deterministic` + `generative` + `audio_tracks`.
4. **Video-Only Validation Policy**: Validation renders output MP4s directly (`keep_frames=False`), without persisting standalone PNGs or contact sheets.
