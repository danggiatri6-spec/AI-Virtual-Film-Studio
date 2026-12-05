# AVFS Film Format v1

The film document is renderer-independent JSON. All timeline values are in seconds; positions use meters. The format uses Euler rotation degrees (`[x, y, z]`) for readability, while the timeline engine converts rotations to normalized quaternions and uses shortest-path SLERP for interpolation.

## Top level

- `format`: `avfs-film`
- `version`: `1`
- `title`: film title (optional non-empty string)
- `fps`: target frame rate (positive finite number)
- `action_clips`: optional object mapping clip IDs to reusable clip metadata (`duration`, `loop`)
- `scenes`: ordered non-empty array of scenes

## Scene structure

A scene contains:
- `id`: unique non-empty string
- `duration`: positive finite number (seconds)
- `set`: optional object with logical `asset` key
- `props`: optional array of fixed props (`id`, `asset`, `transform`). Props define their transforms once so furniture remains spatially consistent across shots.
- `actors`: optional array of actors
- `shots`: optional array of shots (`id`, `start`, `end`, `camera`)

Asset references are logical library keys rather than machine-specific paths.

## Actor keyframes and performance tracks

Each actor has an `id`, optional `asset`, optional `display_name`, `keyframes`, and optional `action_tracks`:

### `keyframes`
Ordered by strictly increasing `time` within `[0, scene.duration]`:
- `time`: seconds from scene start
- `transform`: `{position: [x, y, z], rotation: [x, y, z], scale: [x, y, z]}`
- `action`: semantic action label (for example `walk`, `sit`, `embrace`)
- `emotion`: semantic expression label
- `emotion_intensity`: optional number in `[0, 1]`
- `pose`: optional object mapping bone names (e.g. `head`, `torso`, `left_arm`, `right_arm`) to `{position, rotation, scale}` overrides
- `gaze`: optional `{target: <actor_or_prop_id | [x, y, z]>, weight: 0..1}`
- `contacts`: optional array of `{effector, target_id, anchor?, weight?}`

### `action_tracks`
Optional array of reusable action clip intervals kept separate from AI-authored `pose` corrections:
- `clip`: clip ID (e.g. `walk`, `sit`, `embrace`)
- `start`, `end`: interval within `[0, scene.duration]`
- `blend_in`, `blend_out`: optional non-negative blend durations
- `loop`: optional boolean
- `speed`: optional positive playback multiplier

## Shots and camera

Each shot defines `id`, `start`, `end` within `[0, scene.duration]`, and `camera`:
- `position`: `[x, y, z]`
- `target`: `[x, y, z]`
- `lens_mm`: positive focal length in millimeters
- `keyframes`: optional array of `{time, position?, target?, lens_mm?}` within `[shot.start, shot.end]` for smooth camera moves.

## Determinism

The renderer must not invoke a generative image/video model for every frame. With identical film data, asset versions, renderer version and render settings, output is bit-for-bit reproducible.
