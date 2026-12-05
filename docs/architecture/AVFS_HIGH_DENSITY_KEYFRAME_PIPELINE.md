# AVFS High-Density Keyframe Driven Video Generation (MVP-12.4)

## 1. Keyframe Planner (`avfs.keyframe_planner`)

- **Defaults**: `duration = 6.0s`, `fps = 24`, `9` keyframes at `[0.0, 0.75, 1.5, 2.25, 3.0, 3.75, 4.5, 5.25, 6.0]`.
- **Sampling Strategies**:
  - `uniform`: evenly spaced timestamps.
  - `action_dense`: increases sampling density around `sit`, `stand_up`, `turn`, `hug`, `hold_hug`, `release_hug`, `reach`, and keyframe transitions.
  - `manual`: user-adjusted, added, or deleted timestamps; each edit re-evaluates `evaluate_scene(scene, t)`.
- **9 Required Fields per Keyframe**: `timestamp`, `actor_id`, `role_id`, `world_position`, `bone_pose` (19 bones), `head_orientation`, `action_stage` + `semantic_description`, `scene_state`, `camera`, and Blender-rendered `asset_id`.

## 2. Blender 4.4.0 Keyframe Rendering & Action Preview

- `render_keyframe_plan()` invokes `render_with_blender(..., timestamps=...)` to render **only** the planned keyframe timestamps (not a full 24fps image sequence) from the same continuous scene and animation.
- Supports single-keyframe re-rendering (`only_keyframe_id`) and registers formal keyframe PNGs in `UnifiedAssetRegistry`.
- `build_action_preview_video()` encodes a low-resolution 6-second timestamp-timed preview MP4 via FFmpeg (if available) or Blender VSE, explicitly marked `preview_mode = "timestamp_frame_hold_preview"` and `is_true_3d_interpolation = False`.

## 3. Provider Adaptation Layer (`avfs.keyframe_adapter`)

`adapt_keyframe_input_for_provider()` maps `KeyframeVideoInput` honestly based on verified provider capabilities:

- **Mode A (`native_multi_keyframe`)**: Only when `timestamped_keyframes == "supported"`.
- **Mode B (`reference_video`)**: When `video_reference == "supported"` and preview MP4 exists (explicitly noting trajectory lock is not guaranteed).
- **Mode C (`segmented`)**: Splits into consecutive `(kf[i], kf[i+1])` segments when `first_frame == "supported"` (attaching up to 3 `reference_images` when `multiple_references == "supported"`).
- **Mode D (`first_frame`)**: Single-shot fallback with explicit precision warning.
