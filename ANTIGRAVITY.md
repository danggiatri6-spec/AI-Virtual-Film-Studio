# Antigravity Handoff — AI Virtual Film Studio

This file is the implementation brief for the Antigravity coding agent. Work in this repository; do not create a separate project.

## Product objective

Build a low-cost, repeatable virtual film pipeline inspired by Cel Studio's data-driven workflow:

- AI authors a structured film document and reusable assets.
- A deterministic timeline/animation engine evaluates performance data.
- A renderer produces frames and video.
- Do not use generative video as the per-frame rendering mechanism.

The product is intended to support a 3D implementation. Keep the film format independent of any particular runtime. Second Life (SL) is a possible adapter; UVW is a future adapter when its interface is available.

## Current baseline

Start by inspecting the whole repository and its current branch before editing. Preserve existing SL/UVW experiments and architecture unless a change is justified and documented.

The new Python prototype is under `prototype/`:
- `src/avfs/film.py`: JSON loading and validation
- `src/avfs/timeline.py`: deterministic actor root-transform sampling
- `src/avfs/cli.py`: `avfs validate` and `avfs sample`
- `examples/living_room_scene.json`: two-actor living-room sample
- `docs/film-format.md`: format notes
- `tests/`: unit tests

## Required first task: run and repair tests

On Windows with Python 3.11+:

```powershell
cd prototype
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
pytest -q
avfs validate examples\living_room_scene.json
avfs sample examples\living_room_scene.json --actor maya --time 2.5
```

If Python 3.11 is unavailable, use an installed supported Python >=3.11 and report the version. Fix all failures. Add regression tests for each bug. Do not report tests as passing unless they were actually run; include command output or a concise test summary.

## Implementation sequence

### Task 1 — Stabilize the film data core
- Review validation for malformed nested objects, duplicate IDs, invalid shot ranges, non-finite floats, and keyframes beyond scene duration.
- Add typed data models or JSON Schema only if they materially improve correctness and maintainability.
- Add tests for valid and invalid cases.
- Ensure CLI errors are actionable and exit non-zero.

### Task 2 — Define performance tracks
Extend the schema in a backwards-compatible, versioned way for:
- reusable action clips (walk, stand, sit, turn, embrace, etc.)
- actor root transform tracks
- optional bone/pose keyframes
- gaze targets and facial/emotion annotations
- hand/foot contact targets and prop interaction references
- camera tracks and shot cuts

Do not pretend root-position interpolation alone creates a believable full-body performance. Keep action clip playback separate from AI-authored pose corrections. Use quaternion interpolation for 3D rotations in the engine layer; avoid naive Euler interpolation across wrap boundaries.

### Task 3 — Build a minimal Blender renderer
- Check installed Blender version and available Python integration.
- Implement a renderer adapter that can load a scene, place simple proxy actors and props, apply sampled transforms, animate camera cuts, and render a short preview.
- First target is a greybox scene with two clearly distinguishable proxy actors, sofa, coffee table, door, and three camera shots.
- Produce a reproducible MP4 or image sequence from the sample JSON.
- Make Blender optional; core validation and timeline tests must run without Blender.
- Document exact setup and render commands for Windows.

### Task 4 — Validate the production workflow
Demonstrate:
1. same JSON + same assets/settings renders repeatably;
2. changing one keyframe changes only the relevant time segment;
3. prop placement remains fixed across camera shots;
4. camera cuts follow the film document;
5. no diffusion/video model is called during ordinary rendering.

## Engineering constraints

- Keep changes small, modular, tested and documented.
- Avoid adding heavyweight dependencies without a clear need.
- Do not hardcode machine-specific paths.
- Do not commit secrets, tokens, cookies, credentials, private local files, or generated large binaries.
- Keep generated renders outside Git unless a tiny fixture is needed.
- Use a feature branch and open a pull request if repository permissions allow; otherwise commit to a clearly named branch and summarize.
- Before changing public schema, update docs and tests.
- Preserve existing functionality and explain any breaking change.
- Do not add direct SL Puppetry or UVW integration before the standalone film pipeline is validated.

## Definition of done for the first development pass

- All prototype tests pass on the target environment.
- CLI validate/sample commands work against the example scene.
- Film schema and limitations are documented.
- A Blender greybox render can be produced from the sample scene, or a precise blocker report is supplied.
- README describes actual verified status only.

## Final report format

Return:
1. Environment and tool versions.
2. Files changed.
3. Commands run and actual test results.
4. Render output location and a screenshot/frame if produced.
5. Known limitations and next recommended task.
