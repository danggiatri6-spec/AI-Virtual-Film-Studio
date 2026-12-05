# AVFS Filmmaking Workflow — Product and Engineering Contract

**Status:** Draft implementation contract  
**Target:** Hybrid AI Film Studio (AI executes; user reviews, edits, and overrides)  
**Scope:** Film-making workflow only. Provider expansion is intentionally deferred.

## 1. Product principle

AVFS is not a prompt-to-video wrapper. It is a production workspace in which a screenplay is transformed into a reviewable, editable, reproducible film package. AI departments propose work; the user retains approval and override authority at every production gate.

Canonical chain:

`Project → Screenplay → Story Breakdown → Asset Bible → Scene Blocking → Director's Shot Plan → Performance Plan → Keyframes → Shot Generation → Edit & Sound → Final Master`

Each stage consumes versioned outputs from the previous stage. A downstream stage must never silently overwrite an approved upstream decision.

## 2. Production workspaces

### 2.1 Screenwriting

Outputs: logline, synopsis, genre, tone, target duration; scene headings and locations; stable character IDs and aliases; dialogue events with speaker, text, delivery intention and timing estimate; action beats with actor, action, target, motivation, emotion and consequence; unresolved assumptions.

Acceptance:
- arbitrary character names; no hard-coded cast vocabulary;
- Chinese and English screenplay conventions;
- dialogue speaker is distinct from action subject;
- scene and beat durations are estimated and totalled;
- user can edit and approve the breakdown before asset extraction.

### 2.2 Art department and asset Bible

Each character, environment and prop has a stable ID, descriptive specification, visual references, version, approval state and project/global-library provenance.

Character profile separates identity, wardrobe/outfit version, voice/performance traits, visual style, negative constraints and reference slots (front, three-quarter, profile, full body). Internal actor marker color is for planning/debug overlays only and must never become visible wardrobe/body color in final generated media.

Environment profile includes spatial layout, scale, entrances, furniture/prop anchors, lighting/time-of-day and camera-safe zones. Prop profile includes dimensions, appearance, owner/holder, continuity state and interaction affordances.

Acceptance:
- extraction creates editable drafts, not silently approved assets;
- reference generation is separate from approval;
- assets can be approved/locked with version history;
- every shot binds exact asset versions through an asset manifest;
- changing a locked asset requires an explicit upgrade/impact decision.

### 2.3 Scene blocking and spatial continuity

A scene has a persistent world coordinate system and named anchors. Every actor has a world transform, body-facing target, head-facing target, gaze target, posture and interaction state.

Blocking models actor relationships and screen position; left/right, near/far, distance and facing; eye-line and 180-degree axis; hand/prop ownership and contact target; entry/exit paths, furniture occupancy and collision constraints; shot in/out continuity.

Acceptance:
- relationships are explicit constraints, not only prose;
- positions/orientations can be previewed from top, camera and side views;
- no unexplained position flips across adjacent shots;
- hand interaction target is explicit (e.g. both hands oriented toward the other actor or held prop);
- internal marker colors appear in blocking/debug views only.

### 2.4 Virtual Director and shot design

Each shot has a stable ID and editable shot card: dramatic purpose/story beat; shot size, angle, lens/framing and camera movement; camera position/target and screen direction; active characters and blocking; performance actions/reactions/gaze/prop contacts; lighting and environment continuity; dialogue/audio cues; start/end state and continuity references; production method recommendation; confidence, constraints, warnings and user override.

The director plans coverage and editorial logic, not one arbitrary camera per beat. Dialogue scenes should support establishing/two-shot, singles/over-shoulders, inserts and reaction shots when duration permits.

Acceptance:
- shot durations sum to scene duration within configured tolerance;
- all beats/dialogue are covered or explicitly marked omitted;
- cuts respect screen direction and axis unless a motivated crossing is specified;
- users can edit/reorder/duplicate/delete shots and override production method;
- generation waits for review or explicit user auto-approval.

### 2.5 Performance and keyframes

Performance events are causal and actor-specific. Each event contains motivation, emotion, action, target, preconditions, expected result, timing, contact/gaze constraints and reaction mode. A beat distinguishes initiator, receiver and observer.

Keyframe policy:
- default example: 6 seconds → 9 keyframes;
- action-aware timestamps add density around contacts, turns and transitions;
- every keyframe binds exact character/environment/prop versions;
- semantic descriptions explain what changes at that frame;
- subtle facial expression/eye performance may be delegated to the video model, while blocking, screen direction, gross body pose and contact intent remain explicit controls.

Acceptance:
- keyframe plan can be reviewed/edited before generation;
- required actors and props remain consistent;
- action transitions/contact moments receive adequate samples;
- preview renders are distinct from final AI generation.

### 2.6 Editorial, sound and delivery

The timeline is authoritative: video tracks for generated clips, deterministic renders, stills and overlays; dialogue, voice, ambience, Foley, music and mix tracks; trim/split/reorder/transition/speed/sync; shot handles and continuity notes; frame rate, resolution, aspect ratio, color and audio loudness; versioned exports and production report.

Acceptance:
- each timeline clip links to its source shot and generation attempt;
- audio timing is independently editable;
- missing/failed shots are visible and cannot silently yield a misleading master;
- export settings and source asset manifest are recorded.

## 3. Approval gates

1. Script lock: user approves story breakdown and character roster.
2. Asset lock: user approves required character, environment and prop references.
3. Scene lock: user approves blocking and spatial layout.
4. Director lock: user approves shot list, camera and performance plan.
5. Keyframe lock: user approves keyframe preview and continuity.
6. Picture lock: user approves shot results and edit.
7. Master approval: user approves sound mix and final export.

AI may prepare downstream drafts early, but labels them provisional and records the upstream revision they used.

## 4. Canonical data and versioning

Project, screenplay, scene, character, environment, prop, shot, performance event, keyframe, generation attempt and timeline clip each have stable IDs independent of display names. Approved stages store immutable revisions plus a current-revision pointer. Each shot stores `asset_manifest`, `continuity_in`, `continuity_out`, `director_plan`, `performance_plan` and `generation_metadata`. Replanning creates a revision and impact report; it does not erase approved work. User overrides survive regeneration.

## 5. Implementation sequence

### Phase A — production data contract and workflow integrity
- audit API/UI against this contract;
- normalize story breakdown and shot metadata without breaking avfs-film v1;
- persist approval/revision state and explicit user overrides;
- add contract tests for arbitrary names, multi-actor dialogue, timing and asset binding.

### Phase B — Virtual Director
- introduce explicit actor blocking, relationship constraints, gaze/hand targets and camera axis;
- validate scene geometry and shot-to-shot continuity;
- provide top-down blocking preview and shot cards;
- preserve Blender rendering and existing AI provider adapters.

### Phase C — editable storyboard and keyframe workspace
- connect each shot to story beat, performance events and keyframe plan;
- add keyframe review/edit/approve workflow;
- support configurable default density (9 frames for a 6-second shot).

### Phase D — timeline and sound
- make timeline editing first-class;
- add dialogue/audio tracks, sync, mix and export validation;
- produce reproducible master manifests.

## 6. Current code observations (baseline branch)

The repository already contains foundations: `planner.py`, `performance.py`, `shot_ir.py`, `orientation.py`, `semantic_scene.py`, `keyframe_planner.py`, `timeline.py`, `hybrid.py`, Bible/global asset registry modules and corresponding UI pages.

Source inspection identified concrete gaps:
- rule-based screenplay extraction recognizes only a small hard-coded English name list and otherwise invents a default two-person cast;
- StoryBeat has no first-class dialogue speaker, hand target, actor blocking or camera-axis constraints;
- performance planning infers a second actor reaction from a small vocabulary rather than an explicit interaction graph;
- film compilation assigns initial positions by actor order and a fixed sofa/door layout, not a scene-specific blocking plan;
- orientation metadata is geometric planning data, not visual verification of generated pixels;
- the 9-frame default is useful, but keyframe descriptions and approval/editing need tighter connection to shot-level director intent.

These are source-audit findings, not claims that every UI path is already broken. Each change must be validated against existing tests and backward compatibility.

## 7. Non-goals for this phase

- no new paid provider integration or paid generation in tests;
- no replacement of avfs-film v1;
- no assumption Blender should simulate facial micro-expression;
- no silent conversion of internal marker colors into final rendered appearance.
