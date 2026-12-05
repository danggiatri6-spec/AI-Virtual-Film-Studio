# Virtual Director Blocking Contract

## Purpose

The Virtual Director must convert dramatic intent into explicit, inspectable shot instructions before selecting a renderer or video provider. This contract is the provider-neutral representation of actor blocking and camera intent.

Implementation: `prototype/src/avfs/blocking.py`.

## Blocking beat

A `BlockingBeat` is a time-bounded state inside a shot. It contains:

- **ActorBlocking**: world position and rotation, facing target, gaze target, action and action target, left/right hand intent, screen side, and director notes.
- **InteractionBlocking**: initiator, receiver, intent, response, contact point, and emotional subtext. Direction is explicit; an interaction is not represented as an unordered pair of characters.
- **CameraBlocking**: shot type, optional camera position/target/lens, dialogue-axis identity and side, and camera movement.
- **Environment state**: optional state changes for props, doors, lighting, weather, and other scene elements.

World vectors use three values in `[x, y, z]` order. Coordinate handedness and forward-axis conventions must be taken from the active scene/runtime adapter; this schema does not silently impose a renderer-specific convention.

## Validation rules

`validate_blocking_beat` reports all detectable issues without repairing intent:

1. A beat must have a non-empty ID and a positive time range.
2. Actor IDs must be unique within the beat.
3. Positions, rotations, and camera vectors must contain three values.
4. Facing, gaze, action, and interaction targets must resolve to an actor or a caller-supplied scene target.
5. Interaction initiator and receiver must be distinct.
6. Screen-side and camera-axis-side values must use the enumerated values.

Callers should block generation when critical references are unresolved. They may show non-critical omissions as warnings, but must not invent gaze targets, hand intent, or screen direction.

## Director-to-renderer pipeline

1. Script analysis produces dramatic beats and character/scene references.
2. The Director creates one or more blocking beats per shot.
3. Validation checks actors, targets, timing, and camera-axis continuity.
4. The user reviews and confirms blocking.
5. An adapter translates the same confirmed intent into Blender spatial/action instructions and AI image/video prompts.
6. Rendered outputs are audited against the confirmed blocking metadata; deviations become review findings, not silent edits.

## Important implementation boundary

This increment adds the data contract, unit tests, and a backwards-compatible `ShotIR.blocking_beats` field. Legacy shots default to an empty list; malformed non-list payloads are rejected. Screenplay extraction, Blender execution, AI prompt construction, API persistence, and visual QA are not yet wired to this field. Those integrations must be performed incrementally with migration-safe defaults and end-to-end tests.

## Acceptance scenario

For a two-person keepsake scene, the Director must be able to express that Maya sits screen-left and presents a ring toward Liam, Liam sits screen-right and reaches toward the ring but stops before contact, both actors' facing targets are each other, their gaze targets are the ring, and the camera remains on a named side of the dialogue axis. This is the minimum data needed to preserve the intended relationship across storyboard and generation stages.
