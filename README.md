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
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
avfs validate examples\living_room_scene.json
avfs sample examples\living_room_scene.json --actor maya --time 2.5
pytest
```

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
- [ ] MVP-02: reusable asset library and action clip registry
- [ ] MVP-03: Blender preview renderer
- [ ] MVP-04: pose tracks, contact targets and camera tracks
- [ ] MVP-05: screenplay-to-performance plan using AI
- [ ] MVP-06: optional SL adapter
- [ ] MVP-07: UVW adapter when its interface is available

## Status

Early prototype. Film-data validation and basic deterministic transform sampling are committed. The Python tests have been added but have not yet been executed in this environment. No production renderer is claimed yet.

Never commit passwords, API tokens, cookies or session data.
