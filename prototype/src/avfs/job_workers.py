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
from .planner import LLMDirectorBackend
from .render import render_scene
from .render.blender import render_with_blender
from .scene_registry import get_scene_definition
from .video_gen import MockVideoGenerationProvider, VideoGenerationProvider, get_video_provider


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
        resume_tid = params.get("resume_provider_task_id")
        if not prompt and not resume_tid:
            raise ValueError("ai_video_generation requires 'prompt' in input_parameters.")
        duration = float(params.get("duration", 4.0))
        ref_assets = list(params.get("reference_assets", []))
        gen_params = dict(params.get("parameters", {}))
        active_provider = (
            provider
            if (video_provider is not None and not params.get("provider_id"))
            else get_video_provider(params.get("provider_id"), root / ".gen_work")
        )
        shot_id = params.get("shot_id")
        prior_attempts = [
            a for a in project.get_generation_attempts(root, job.project_id) if a.get("shot_id") == shot_id
        ]
        retry_count = len(prior_attempts)

        report_progress(0.2)
        try:
            if resume_tid:
                tid = str(resume_tid)
            else:
                tid = active_provider.generate_video(
                    str(prompt),
                    reference_assets=ref_assets,
                    duration=duration,
                    parameters=gen_params,
                )
        except Exception as exc:
            project.record_generation_attempt(
                root,
                job.project_id,
                {
                    "attempt_id": f"gen-{job.job_id}-{retry_count + 1}",
                    "job_id": job.job_id,
                    "shot_id": shot_id,
                    "provider_id": active_provider.provider_name,
                    "model_id": active_provider.model_name,
                    "provider_task_id": None,
                    "estimated_cost": (params.get("cost_metadata") or {}).get("estimated_usd"),
                    "actual_cost": None,
                    "duration": duration,
                    "resolution": gen_params.get("resolution", [1280, 720]),
                    "input_asset_ids": ref_assets,
                    "output_asset_ids": [],
                    "asset_manifest": params.get("asset_manifest"),
                    "failure_reason": str(exc),
                    "retry_count": retry_count,
                    "status": "failed",
                },
            )
            raise
        if is_cancelled():
            active_provider.cancel_generation(tid)
            return {"output_assets": []}

        report_progress(0.6)
        try:
            mreg = MediaAssetRegistry(root)
            asset = active_provider.retrieve_video(tid, mreg, asset_id=params.get("output_asset_id"))
            status = active_provider.get_generation_status(tid)
        except Exception as exc:
            project.record_generation_attempt(
                root,
                job.project_id,
                {
                    "attempt_id": f"gen-{job.job_id}-{retry_count + 1}",
                    "job_id": job.job_id,
                    "shot_id": shot_id,
                    "provider_id": active_provider.provider_name,
                    "model_id": active_provider.model_name,
                    "provider_task_id": tid,
                    "estimated_cost": (params.get("cost_metadata") or {}).get("estimated_usd"),
                    "actual_cost": None,
                    "duration": duration,
                    "resolution": gen_params.get("resolution", [1280, 720]),
                    "input_asset_ids": ref_assets,
                    "output_asset_ids": [],
                    "asset_manifest": params.get("asset_manifest"),
                    "failure_reason": str(exc),
                    "retry_count": retry_count,
                    "status": "failed",
                },
            )
            raise

        report_progress(0.95)
        cost_meta = params.get("cost_metadata") if isinstance(params.get("cost_metadata"), dict) else {}
        est_cost = cost_meta.get("estimated_usd")
        if est_cost is None and hasattr(active_provider, "estimate_cost"):
            est_cost = active_provider.estimate_cost(duration)
        actual_cost = status.get("actual_cost")
        attempt_rec = project.record_generation_attempt(
            root,
            job.project_id,
            {
                "attempt_id": f"gen-{job.job_id}-{retry_count + 1}",
                "job_id": job.job_id,
                "shot_id": shot_id,
                "provider_id": status.get("provider", active_provider.provider_name),
                "model_id": status.get("model", active_provider.model_name),
                "provider_task_id": tid,
                "estimated_cost": est_cost,
                "actual_cost": actual_cost,
                "duration": duration,
                "resolution": asset.resolution or gen_params.get("resolution", [1280, 720]),
                "input_asset_ids": ref_assets,
                "output_asset_ids": [asset.asset_id],
                "asset_manifest": params.get("asset_manifest"),
                "failure_reason": None,
                "retry_count": retry_count,
                "status": "succeeded",
            },
        )
        return {
            "output_assets": [asset.asset_id],
            "provider": status.get("provider"),
            "model": status.get("model"),
            "duration": duration,
            "task_id": tid,
            "generation_attempt": attempt_rec,
            "executor_metadata": {
                "provider": status.get("provider"),
                "model": status.get("model"),
                "duration": duration,
                "provider_task_id": tid,
                "estimated_cost": est_cost,
                "actual_cost": actual_cost,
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
        report_progress(0.2)

        # If executing a ProductionPlan, materialize any ai_video / hybrid shots that lack media_asset
        plan_doc = project.get_production_plan(root, job.project_id) if params.get("use_production_plan") else None
        shot_results: list[dict[str, Any]] = []
        if plan_doc:
            dec_map = {d["shot_id"]: d for d in plan_doc.get("decisions", [])}
            modified_film = False
            for sc in film.get("scenes", []):
                for sh in sc.get("shots", []):
                    dec = dec_map.get(sh["id"])
                    if not dec:
                        continue
                    mode = dec.get("selected_mode", "blender")
                    if mode in ("ai_video", "hybrid") and not sh.get("media_asset"):
                        dur = max(1.0, float(sh["end"]) - float(sh["start"]))
                        tid = provider.generate_video(
                            sh.get("description") or sh["id"],
                            duration=dur,
                        )
                        asset = provider.retrieve_video(tid, mreg, asset_id=f"{job.project_id}_{sh['id']}_ai")
                        sh["media_asset"] = asset.asset_id
                        sh["production_mode"] = "generative" if mode == "ai_video" else "hybrid"
                        sh["production_status"] = "completed"
                        modified_film = True
                        shot_results.append({"shot_id": sh["id"], "mode": mode, "asset_id": asset.asset_id})
                    elif mode == "blender":
                        sh["production_mode"] = "deterministic"
                        sh["production_status"] = "completed"
                        shot_results.append({"shot_id": sh["id"], "mode": mode, "asset_id": None})
            if modified_film:
                project.save_film(root, job.project_id, film)

        report_progress(0.45)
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
            "shot_results": shot_results,
            "executor_metadata": {
                "provider": res.get("backend", params.get("backend", "auto")),
                "model": None,
                "duration": total_dur,
                "estimated_cost": None,
                "actual_cost": None,
                "mode": params.get("mode", "final"),
            },
        }

    def exec_script_analysis(job: Job, report_progress: ProgressCallback, is_cancelled: CancelCheck) -> dict[str, Any]:
        params = job.input_parameters
        script_info = project.get_script(root, job.project_id)
        script_text = (params.get("script") if isinstance(params.get("script"), str) else script_info["script"]).strip()
        if not script_text:
            raise ValueError("剧本内容不能为空，请先编写或粘贴剧本。")
        film = project.load_effective_film(root, job.project_id)
        report_progress(0.25)
        if is_cancelled():
            return {"output_assets": []}

        extractor = LLMDirectorBackend(fallback_to_rules=True)
        plan = extractor.extract_story_plan(
            script_text,
            title=film.get("title", job.project_id),
            fps=int(film.get("fps", 24)),
        )
        report_progress(0.75)

        raw_lines = [ln.strip() for ln in script_text.splitlines() if ln.strip()]
        segments = []
        appearances = []
        transitions = []
        shot_reqs = []
        prev_scene: str | None = None
        for b in plan.beats:
            seg_id = f"seg-{b.beat_index + 1:02d}"
            seg_summary = raw_lines[b.beat_index] if b.beat_index < len(raw_lines) else b.cause
            segments.append(
                {
                    "segment_id": seg_id,
                    "beat_index": b.beat_index,
                    "summary": seg_summary,
                    "scene_id": b.scene_id,
                    "actors": list(b.actors),
                    "action_intent": b.action_intent,
                    "target_id": b.target_id,
                    "target_point": b.target_point,
                    "emotion": b.emotion,
                    "shot_intent": b.shot_intent,
                    "duration_s": b.duration_s,
                    "dialogue": b.dialogue,
                    "reaction_mode": b.reaction_mode,
                }
            )
            appearances.append(
                {
                    "segment_id": seg_id,
                    "actors": list(b.actors),
                    "relationship": b.relationship,
                }
            )
            if b.scene_id != prev_scene:
                transitions.append(
                    {
                        "from_scene": prev_scene,
                        "to_scene": b.scene_id,
                        "at_segment": seg_id,
                    }
                )
                prev_scene = b.scene_id
            shot_reqs.append(
                {
                    "segment_id": seg_id,
                    "scene_id": b.scene_id,
                    "actors": list(b.actors),
                    "shot_intent": b.shot_intent,
                    "duration_s": b.duration_s,
                }
            )

        scene_def = get_scene_definition(plan.scene_id)
        characters = [
            {
                "id": aid,
                "name": aid.replace("_", " ").title(),
                "description": "",
                "reference_asset_ids": [],
            }
            for aid in plan.actors
        ]
        scenes = [
            {
                "id": plan.scene_id,
                "name": scene_def.scene_id,
                "description": f"场景资产：{scene_def.asset_key}",
            }
        ]
        analysis = {
            "project_id": job.project_id,
            "analysis_source": plan.planner_source,
            "confirmed": False,
            "segments": segments,
            "characters": characters,
            "scenes": scenes,
            "character_appearances": appearances,
            "scene_transitions": transitions,
            "shot_requirements": shot_reqs,
        }
        saved = project.save_analysis(root, job.project_id, analysis)
        return {
            "output_assets": [],
            "analysis": saved,
            "executor_metadata": {
                "provider": plan.planner_source,
                "duration": sum(b.duration_s for b in plan.beats),
            },
        }

    def exec_bible_reference_generation(
        job: Job,
        report_progress: ProgressCallback,
        is_cancelled: CancelCheck,
    ) -> dict[str, Any]:
        from .bible import extract_bibles_from_script_or_film, generate_bible_references, load_bible, save_bible

        params = job.input_parameters
        pdir = project.resolve_project_dir(root, job.project_id)
        bible_obj = load_bible(pdir, project_id=job.project_id)
        if bible_obj is None:
            film = project.load_effective_film(root, job.project_id)
            bible_obj = extract_bibles_from_script_or_film(job.project_id, film=film)
            save_bible(pdir, bible_obj)
        report_progress(0.2)
        if is_cancelled():
            return {"output_assets": []}
        res = generate_bible_references(
            root,
            job.project_id,
            bible_obj,
            provider_id=str(params.get("provider_id") or "mock"),
            target_ids=params.get("target_ids"),
            slots=params.get("slots"),
            job_id=job.job_id,
        )
        report_progress(1.0)
        return {
            "output_assets": [g["asset_id"] for g in res.get("generated", []) if g.get("asset_id")],
            "bible": bible_obj.to_dict(),
            **res,
        }

    manager.register_executor("blender_render", exec_blender_render)
    manager.register_executor("ai_video_generation", exec_ai_video)
    manager.register_executor("continuity_review", exec_continuity_review)
    manager.register_executor("media_processing", exec_media_processing)
    manager.register_executor("film_assembly", exec_film_assembly)
    manager.register_executor("script_analysis", exec_script_analysis)
    manager.register_executor("bible_reference_generation", exec_bible_reference_generation)
