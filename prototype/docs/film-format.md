# AVFS Film Format v1

The film document is renderer-independent JSON. All timeline values are in seconds; positions use meters. The prototype uses Euler rotation degrees for readability.

## Top level

- `format`: `avfs-film`
- `version`: `1`
- `title`: film title
- `fps`: target frame rate
- `scenes`: ordered scenes

## Scene structure

A scene contains a stable ID, duration, set reference, fixed props, actors and shots. Asset references are logical library keys rather than machine-specific paths. Props define their transforms once so furniture remains spatially consistent across shots.

## Actor keyframes

Each actor has an asset reference and ordered keyframes. A keyframe may contain:

- `time`: seconds from scene start
- `transform.position`: [x, y, z]
- `transform.rotation`: [x, y, z] Euler degrees
- `transform.scale`: [x, y, z]
- `action`: semantic action label (for example `walk`, `sit`, `embrace`)
- `emotion`: semantic expression label for a future facial system

The first milestone samples actor root transforms only. Detailed per-bone poses, reusable motion clips, gaze, facial curves, contact constraints and camera interpolation are follow-on features.

## Determinism

The renderer must not invoke a generative image/video model for every frame. With identical film data, asset versions, renderer version and render settings, output should be reproducible. AI may help author or revise assets and animation data, but rendering itself is repeatable.

## Planned extensions

1. Reusable action clips and blend windows.
2. Bone-level pose tracks and quaternion interpolation.
3. Hand/foot contact targets and prop interaction constraints.
4. Camera curves and shot transitions.
5. Dialogue, audio and lip-sync tracks.
6. Blender renderer, then optional SL and UVW adapters.
