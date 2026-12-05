"""Worker executors connecting JobManager to Blender, AI Video, Continuity, and Asset Registry."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import project
from .asset_validation import validate_film_asset_references
from .continuity import check_continuity
from .hybrid import render_hybrid_film
from .jobs import CancelCheck, Job, JobManager, ProgressCallback
from .media_registry import MediaAssetRegistry
from .render import render_scene
from .render.blender import render_with_blender
from .video_gen import MockVideoGenerationProvider, VideoGenerationProvider


def register_default_executors(
    manager: JobManager,
    projects_root: str | Path,
    *,
    video_provider: VideoGenerationProvider | None = None,
) -> None:
    """Register all 5 AVFS worker executors on a JobManager instance."""
    root = Path(projects_root).resolve()
    provider = video_provider or MockVideoGenerationProvider(root / ".gen_work")

    def exec_blender_render(job: Job, report_progress: ProgressCallback, is_cancelled: CancelCheck) -> dict[str, Any]:
        params = job.input_parameters
        pdir = project.resolve_project_dir(root, job.project_id)
        film = project.load_effective_film(root, job.project_id)
        report_progress(0.2)
        if is_cancelled():
            return {"output_assets": []}

        mode = params.get("mode", "final")
        backend = params.get("backend", "auto")
        width = int(params.get("width", 1280 if mode == "final" else 480))
        height = int(params.get("height", 720 if mode == "final" else 270))
        fps = float(params.get("fps", film["fps"] if mode == "final" else 3.0))
        keep_frames = bool(params.get("keep_frames", False))
        out_dir = pdir / "renders" / mode
        mp4_path = Path(params["mp4_path"]) if params.get("mp4_path") else (out_dir / f"{pdir.name}.mp4")

        if backend == "blender" and not params.get("keyframes_only", False):
            res = render_with_blender(
                film,
                out_dir,
                scene_id=params.get("scene_id"),
                width=width,
                height=height,
                fps=fps,
                mp4_path=mp4_path,
                keep_frames=keep_frames,
            )
        else:
            res = render_scene(
                film,
                out_dir,
                scene_id=params.get("scene_id"),
                backend=backend,
                mode=mode,
                width=width,
                height=height,
                fps=fps,
                keyframes_only=bool(params.get("keyframes_only", False)),
                mp4_path=mp4_path if backend == "blender" else None,
            )

        report_progress(0.85)
        output_assets: list[str] = []
        reg = project.get_project_asset_registry(root)
        mp4_file = res.get("mp4")
        if mp4_file and Path(mp4_file).is_file():
            asset, _ = reg.register_asset(
                asset_id=params.get("output_asset_id") or f"{pdir.name}_{job.job_id}",
                asset_type="video",
                name=f"{pdir.name} render",
                source_path=mp4_file,
                media_type="video",
                metadata={"job_id": job.job_id, "fps": fps, "resolution": [width, height]},
                source="blender_render",
                allow_new_version=True,
            )
            output_assets.append(asset.asset_id)
        total_dur = sum(float(sc.get("duration", 0.0)) for sc in film.get("scenes", []))
        return {
            "output_assets": output_assets,
            "result": res,
            "executor_metadata": {
                "provider": res.get("backend", params.get("backend", "auto")),
                "model": None,
                "duration": total_dur,
                "estimated_cost": None,
                "actual_cost": None,
                "mode": params.get("mode", "final"),
            },
        }

    def exec_ai_video(job: Job, report_progress: ProgressCallback, is_cancelled: CancelCheck) -> dict[str, Any]:
        params = job.input_parameters
        prompt = params.get("prompt")
        if not prompt:
            raise ValueError("ai_video_generation requires 'prompt' in input_parameters.")
        duration = float(params.get("duration", 4.0))
        ref_assets = list(params.get("reference_assets", []))
        gen_params = dict(params.get("parameters", {}))

        report_progress(0.2)
        tid = provider.generate_video(prompt, reference_assets=ref_assets, duration=duration, parameters=gen_params)
        if is_cancelled():
            provider.cancel_generation(tid)
            return {"output_assets": []}

        report_progress(0.6)
        status = provider.get_generation_status(tid)
        if status.get("status") == "failed":
            raise RuntimeError(f"Provider task {tid} failed.")

        mreg = MediaAssetRegistry(root)
        asset = provider.retrieve_video(tid, mreg, asset_id=params.get("output_asset_id"))
        report_progress(0.95)
        cost_meta = params.get("cost_metadata") if isinstance(params.get("cost_metadata"), dict) else {}
        return {
            "output_assets": [asset.asset_id],
            "provider": status.get("provider"),
            "model": status.get("model"),
            "duration": duration,
            "task_id": tid,
            "executor_metadata": {
                "provider": status.get("provider"),
                "model": status.get("model"),
                "duration": duration,
                "provider_task_id": tid,
                "estimated_cost": cost_meta.get("estimated_usd"),
                "actual_cost": cost_meta.get("actual_usd"),
            },
        }

    def exec_continuity_review(job: Job, report_progress: ProgressCallback, is_cancelled: CancelCheck) -> dict[str, Any]:
        film = project.load_effective_film(root, job.project_id)
        reg = project.get_project_asset_registry(root)
        report_progress(0.5)
        warnings = check_continuity(film)
        ref_check = validate_film_asset_references(film, registry=reg)
        return {"output_assets": [], "continuity_warnings": warnings, "asset_validation": ref_check}

    def exec_media_processing(job: Job, report_progress: ProgressCallback, is_cancelled: CancelCheck) -> dict[str, Any]:
        params = job.input_parameters
        src = params.get("source_path")
        if not src:
            raise ValueError("media_processing requires 'source_path'.")
        mreg = MediaAssetRegistry(root)
        report_progress(0.5)
        asset, _ = mreg.import_media(
            src,
            asset_id=params.get("asset_id"),
            source_type=params.get("source_type", "imported"),
            duration=params.get("duration"),
            resolution=params.get("resolution"),
            frame_rate=params.get("frame_rate"),
        )
        return {"output_assets": [asset.asset_id]}

    def exec_film_assembly(job: Job, report_progress: ProgressCallback, is_cancelled: CancelCheck) -> dict[str, Any]:
        params = job.input_parameters
        pdir = project.resolve_project_dir(root, job.project_id)
        film = project.load_effective_film(root, job.project_id)
        mreg = MediaAssetRegistry(root)
        out_dir = pdir / "renders" / "assembly"
        mp4_out = out_dir / f"{pdir.name}_hybrid.mp4"
        report_progress(0.3)
        res = render_hybrid_film(
            film,
            out_dir,
            registry=mreg,
            backend=params.get("backend", "auto"),
            mode=params.get("mode", "final"),
            export_mp4=mp4_out if params.get("export_mp4", True) else None,
        )
        output_assets: list[str] = []
        if res.get("mp4") and Path(res["mp4"]).is_file():
            reg = project.get_project_asset_registry(root)
            asset, _ = reg.register_asset(
                asset_id=params.get("output_asset_id") or f"{pdir.name}_hybrid_{job.job_id}",
                asset_type="video",
                name=f"{pdir.name} hybrid assembly",
                source_path=res["mp4"],
                media_type="video",
                source="film_assembly",
                allow_new_version=True,
            )
            output_assets.append(asset.asset_id)
        total_dur = sum(float(sc.get("duration", 0.0)) for sc in film.get("scenes", []))
        return {
            "output_assets": output_assets,
            "result": res,
            "executor_metadata": {
                "provider": res.get("backend", params.get("backend", "auto")),
                "model": None,
                "duration": total_dur,
                "estimated_cost": None,
                "actual_cost": None,
                "mode": params.get("mode", "final"),
            },
        }

    manager.register_executor("blender_render", exec_blender_render)
    manager.register_executor("ai_video_generation", exec_ai_video)
    manager.register_executor("continuity_review", exec_continuity_review)
    manager.register_executor("media_processing", exec_media_processing)
    manager.register_executor("film_assembly", exec_film_assembly)
