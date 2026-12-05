"""Adaptation layer between AVFS KeyframePlan and VideoGenerationProviders (MVP-12.4)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

INPUT_MODES: tuple[str, ...] = (
    "native_multi_keyframe",
    "reference_video",
    "segmented",
    "first_frame",
)


@dataclass
class KeyframeVideoInput:
    """Unified high-density keyframe input payload before provider-specific adaptation."""

    duration: float
    fps: int
    keyframes: list[dict[str, Any]]
    timestamps: list[float]
    character_references: list[str] = field(default_factory=list)
    scene_references: list[str] = field(default_factory=list)
    action_description: str = ""
    camera_description: str = ""
    continuity_constraints: dict[str, Any] = field(default_factory=dict)


def adapt_keyframe_input_for_provider(
    kf_input: KeyframeVideoInput,
    *,
    provider_id: str,
    capabilities: dict[str, str],
    preview_video_path: str | None = None,
    prefer_single_shot: bool = False,
) -> dict[str, Any]:
    """Select the honest input mode based on verified provider capabilities.

    Never presents a plain image list as timestamped keyframe control, and never
    claims reference video guarantees exact trajectory locking.
    """
    warnings: list[str] = []
    kfs = list(kf_input.keyframes)

    if capabilities.get("timestamped_keyframes") == "supported":
        selected_mode = "native_multi_keyframe"
        adapted = {
            "keyframes": kfs,
            "timestamps": list(kf_input.timestamps),
        }
    elif capabilities.get("video_reference") == "supported" and preview_video_path:
        selected_mode = "reference_video"
        adapted = {
            "reference_video_path": preview_video_path,
            "first_frame": kfs[0] if kfs else None,
        }
        warnings.append("参考视频仅用于动作节奏引导，不保证精确锁定 3D 动作轨迹。")
    elif capabilities.get("first_frame") == "supported" and len(kfs) >= 2 and not prefer_single_shot:
        selected_mode = "segmented"
        segments: list[dict[str, Any]] = []
        # Group into consecutive segments (or up to 3 reference images if multiple_references supported)
        for i in range(len(kfs) - 1):
            seg_dur = max(0.5, round(kf_input.timestamps[i + 1] - kf_input.timestamps[i], 3))
            seg: dict[str, Any] = {
                "segment_index": i,
                "start_time": kf_input.timestamps[i],
                "end_time": kf_input.timestamps[i + 1],
                "duration": seg_dur,
                "first_frame": kfs[i],
                "last_frame_hint": kfs[i + 1] if capabilities.get("last_frame") == "supported" else None,
            }
            if capabilities.get("multiple_references") == "supported":
                seg["reference_images"] = [kfs[i], kfs[i + 1], kfs[-1]][:3]
            segments.append(seg)
        adapted = {
            "segment_count": len(segments),
            "segments": segments,
        }
        warnings.append(
            f"Provider '{provider_id}' 不支持单次输入 {len(kfs)} 张带时间戳关键帧；已适配为分段模式（{len(segments)} 段）由 AVFS 拼接。"
        )
    else:
        selected_mode = "first_frame"
        adapted = {
            "first_frame": kfs[0] if kfs else None,
        }
        warnings.append("当前引擎仅使用首帧参考，中间动作轨迹与姿态控制精度较低。")

    return {
        "provider_id": provider_id,
        "selected_input_mode": selected_mode,
        "trajectory_lock_guaranteed": False,
        "unsupported_warnings": warnings,
        "adapted_payload": adapted,
        "input_summary": {
            "duration": kf_input.duration,
            "fps": kf_input.fps,
            "keyframe_count": len(kfs),
            "timestamps": list(kf_input.timestamps),
            "character_references": list(kf_input.character_references),
            "scene_references": list(kf_input.scene_references),
        },
        "raw_input": asdict(kf_input),
    }
