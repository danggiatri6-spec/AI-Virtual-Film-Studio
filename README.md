# AI Virtual Film Studio

An AI-directed, data-driven film production system inspired by the workflow of Cel Studio.

**Core principle:** AI authors reusable assets and structured performance data; a deterministic animation/rendering engine turns that data into film frames. The system should not need to regenerate every video frame with a generative video model.

## Product direction

- Reusable library: actors, sets, props, costumes and animation clips.
- Structured film document: scenes, shots, actors, actions, pose tracks and camera tracks.
- Deterministic timeline evaluation and rendering.
- Backend-neutral actor and renderer interfaces.
- Second Life (SL) is an optional execution backend; UVW can be added later through an adapter.

Cel Studio is a workflow reference, not a runtime dependency. This repository will implement a 3D-oriented system rather than copying its 2D renderer.

## MVP-01: Film data core

1. Define a versioned JSON film format.
2. Validate scenes, actors, props, shots and time-based keyframes.
3. Sample actor transforms at arbitrary timestamps.
4. Include a small living-room scene with two actors.
5. Establish tests before adding a renderer.

## Repository layout

- Existing platform-neutral actor protocol and SL/UVW adapter foundation remain in the original project folders.
- `prototype/`: new Python film-data core, example scene, format documentation and tests.

The prototype is intentionally isolated so the existing SL work is preserved while we validate the Cel Studio-style pipeline.

## Windows quick start (prototype)

Requires Python 3.11+.

```powershell
cd prototype
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
avfs plan examples\quiet_reunion_screenplay.txt --title "The Quiet Reunion" --output examples\quiet_reunion.json
avfs validate examples\quiet_reunion.json
avfs sample examples\quiet_reunion.json --actor maya --time 2.5
# Fast preview render (default: 480x270, 3 FPS, or --keyframes-only for 1 frame per shot)
avfs render examples\quiet_reunion.json --output .\preview_frames --backend blender --mode preview --keyframes-only
# Start the local 3D Cel Studio Web UI
avfs serve --projects .\projects --port 8765
# Incremental shot-level preview & single-shot rendering
avfs render examples\sixty_second_drama.json --output .\inc_out --backend blender --mode preview --keyframes-only --incremental
avfs render examples\sixty_second_drama.json --output .\inc_out --backend blender --mode final --shot shot-07-reaction
# Final film render (1280x720, 24 FPS, PNG sequence + MP4)
avfs render examples\quiet_reunion.json --output .\final_frames --backend blender --mode final --mp4 .\final_frames\quiet_reunion.mp4
avfs export-protocol examples\quiet_reunion.json
pytest
```

`avfs render` uses Blender automatically if installed (`blender` on `PATH` or `AVFS_BLENDER_PATH`), and otherwise falls back to the built-in deterministic pure-Python 3D greybox software renderer (`--backend software`).

## Architecture

```text
Screenplay / AI Director
        |
        v
Film Document (JSON)
        |
        +---- Asset Library
        |
        v
Timeline + Animation Engine
        |
        v
Renderer Adapter (first: Blender)
        |
        v
Frames / MP4

Optional actor-execution adapters: SL, then UVW
```

## Development principles

- **Deterministic:** same film data, asset versions, renderer version and settings should reproduce the same frames.
- **Editable:** modify one actor, prop, action or camera track independently.
- **Spatially explicit:** furniture, actor positions, facing directions and contact points are represented as data.
- **Progressive fidelity:** start with blocking and simple animation; add detailed rigs and rendering later.
- **Backend-neutral:** film data must not depend on SL- or UVW-specific APIs.

## Planned milestones

- [x] Existing platform-neutral actor protocol foundation
- [x] MVP-01 prototype: film JSON validation and root-transform sampling
- [x] MVP-02: reusable asset library and action clip registry
- [x] MVP-03: deterministic greybox preview renderer (built-in software 3D + optional Blender `bpy` adapter)
- [x] MVP-04: pose tracks, contact targets, gaze, quaternion SLERP, and camera tracks
- [x] MVP-05: procedural 3D humanoid Armature, 10-action clip library (`idle`, `walk`, `turn`, `look_at`, `sit`, `stand_up`, `reach`, `hug`, `hold_hug`, `release_hug`), gaze/contacts/pose evaluation, and 24 FPS 1280×720 MP4 + PNG rendering
- [x] MVP-06: smooth-skinned humanoid mesh, two-bone analytical arm IK, body-clearance contact constraints, foot locking, smoothstep action blending, preview/final render modes, and Screenplay-to-Performance Planner (`avfs plan`)
- [x] MVP-07: Scene Asset Registry (`living_room_01`), semantic spatial relation resolver, 6-shot Camera Director, `StoryBeat` IR planner, and 31s end-to-end short drama (`quiet_reunion.json`) rendered to 24 FPS 720p MP4
- [x] MVP-08: 3D Cel Studio (`LLMDirectorBackend`, causal `PerformanceEvent` layer, `Reaction Shot` + continuity validation, shot-level `--incremental` / `--shot` rendering, and 60s emotional short drama `sixty_second_drama.json`)
- [x] MVP-09: Cel Studio Production Framework integration (`project.py` series/episode inheritance & `revision` locking, `mcp_server.py` 14+ MCP tools, `server.py` + `web/` 3D Cel Studio UI, and `easing.py` Cel easing curves)
- [x] MVP-10: Hybrid Shot Pipeline (`shot_ir.py` `deterministic`/`generative`/`hybrid` modes, `media_registry.py`, `video_gen.py` async provider adapter, `hybrid.py` mixed timeline + Blender VSE MP4 assembly, `continuity.py` warnings, and 30s `hybrid_action_film.json`)
- [x] MVP-11: Real 60s Hybrid Short Film Validation (`hybrid_60s_short.json` 9-shot + WAV audio tracks, heterogeneous FPS/resolution handling, clip trimming, `validate_hybrid_timeline`, `motion_direction` continuity audit, and `production_report.py`)
- [x] MVP-11.1: Facial Orientation & AI-Readable Character System (`orientation.py` `body_forward`/`head_forward`/`face_forward`/`gaze_direction`, `eyes_only` vs `head_and_eyes` gaze, stylized Blender face geometry, and video-only `facial_orientation_test.json`)

## Preview screenshots (`The Quiet Reunion`)

| Establishing (`sofa` sit + `door` entrance) | Two-Shot (`living_room_01` fixed props) |
|---|---|
| ![Establishing](docs/images/reunion_establishing.png) | ![Two-Shot](docs/images/reunion_twoshot.png) |
- [ ] MVP-06: optional SL adapter (protocol export bridge implemented via `avfs export-protocol`)
- [ ] MVP-07: UVW adapter when its interface is available

## Status

Runnable deterministic film studio prototype verified on Windows (Python 3.12 + Blender 4.4.0). Film JSON validation, quaternion SLERP timeline evaluation, performance tracks (`action_tracks`, `pose`, `gaze`, `contacts`), camera cuts, reusable proxy asset registry, pure-Python 3D greybox PNG sequence rendering, live Blender 4.4.0 Workbench rendering, and `ActorCommand` v0.1 protocol export are all implemented and verified.

Never commit passwords, API tokens, cookies or session data.
