"""Local Web Studio HTTP server for 3D Cel Studio (AVFS), adapted from Cel Studio (celstudio/server.py).

Original pattern: MIT License, Copyright (c) 2026 Cel Studio contributors.
Provides project/episode browsing, shot inspection, preview frame serving, actor/camera
updates, background render jobs, and byte-range MP4 streaming with CSP headers.
"""
from __future__ import annotations

from dataclasses import asdict
import argparse
import hmac
import json
import mimetypes
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import mcp_server, project
from .ai_director import (
    CapabilityProfile,
    evaluate_shot,
    plan_production,
    production_plan_to_dict,
    recommend_keyframe_layout,
)
from .assets import AssetRegistryError
from .bible import (
    LockViolationError,
    apply_asset_upgrade_policy,
    build_asset_manifest,
    check_bible_readiness,
    create_new_asset_version,
    extract_bibles_from_script_or_film,
    generate_bible_references,
    import_global_asset_into_bible,
    load_bible,
    lock_bible_assets,
    publish_bible_asset_to_global,
    save_bible,
    select_slot_version,
    update_character_profile,
    update_environment_profile,
    update_prop_profile,
)
from .continuity import audit_asset_continuity, check_continuity
from .film import FilmFormatError
from .global_assets import GlobalAssetLibrary
from .image_gen import list_image_providers
from .scene_blockout_render import render_semantic_scene_references
from .semantic_scene import (
    compose_semantic_scene,
    create_new_semantic_scene_version,
    export_scene_references_for_provider,
    load_semantic_scene,
    save_semantic_scene,
    validate_semantic_scene,
)
from .planner import bind_bibles_to_film, plan_storyboard_with_bibles
from .job_workers import register_default_executors
from .jobs import Job, JobError, JobManager
from .keyframe_adapter import KeyframeVideoInput, adapt_keyframe_input_for_provider
from .keyframe_planner import (
    KeyframeCharacterState,
    KeyframePlan,
    KeyframeSpec,
    build_action_preview_video,
    build_keyframe_plan,
    evaluate_keyframe_at,
    keyframe_plan_to_dict,
    render_keyframe_plan,
)
from .media_registry import MediaAssetRegistry, MediaRegistryError
from .planner import StoryBeat, StoryPlan, compile_story_plan_to_film
from .render.blender import find_blender
from .video_gen import (
    GeminiVideoGenerationProvider,
    MockVideoGenerationProvider,
    RunwayVideoGenerationProvider,
    get_video_provider,
)

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
APP_DIST_DIR = Path(__file__).resolve().parents[2] / "app" / "dist"
MAX_BODY = 16 * 1024 * 1024


class StudioBackend:
    """Thread-safe studio state backed by the authoritative SQLite JobManager."""

    def __init__(self, projects_root: str | Path, *, auth_token: str | None = None) -> None:
        self.projects_root = mcp_server.configure(projects_root)
        self.auth_token = auth_token if auth_token is not None else (os.environ.get("AVFS_AUTH_TOKEN") or None)
        self.media_registry = MediaAssetRegistry(self.projects_root)
        self.video_provider = MockVideoGenerationProvider(self.projects_root / ".gen_work")
        self.job_manager = JobManager(self.projects_root / ".avfs_jobs.db")
        register_default_executors(self.job_manager, self.projects_root, video_provider=self.video_provider)
        self.job_manager.resume_queued_jobs(run_async=True)

    @staticmethod
    def serialize_job(job: Job) -> dict[str, Any]:
        """Serialize a Job with compatibility aliases derived directly from JobManager."""
        data = asdict(job)
        data["id"] = job.job_id
        data["kind"] = job.job_type
        return data

    def get_job(self, job_id: str) -> dict[str, Any]:
        try:
            return self.serialize_job(self.job_manager.get_job(job_id))
        except JobError as exc:
            raise project.ProjectError(str(exc)) from exc


def make_handler(backend: StudioBackend):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def _cors_headers(self) -> None:
            origin = self.headers.get("Origin")
            if origin and (
                origin.startswith("http://127.0.0.1:")
                or origin.startswith("http://localhost:")
                or origin in ("http://127.0.0.1", "http://localhost", "null")
            ):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")

        def _is_authorized(self, parsed_query: str) -> bool:
            if not backend.auth_token:
                return True
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                candidate = auth[7:].strip()
                if hmac.compare_digest(candidate, backend.auth_token):
                    return True
            qs = parse_qs(parsed_query)
            q_tok = qs.get("token", [None])[0]
            if q_tok and hmac.compare_digest(q_tok, backend.auth_token):
                return True
            return False

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._cors_headers()
            self.end_headers()

        def _send(self, payload: Any, status: int = 200, ctype: str = "application/json; charset=utf-8") -> None:
            data = json.dumps(payload).encode("utf-8") if ctype.startswith("application/json") else payload
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self._cors_headers()
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data:; media-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

        def _send_file(self, path: Path) -> None:
            size = path.stat().st_size
            start, end, status = 0, size - 1, 200
            req_range = self.headers.get("Range")
            if req_range:
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", req_range)
                if not m or not any(m.groups()):
                    return self._send({"error": "Invalid range"}, 416)
                left, right = m.groups()
                if left:
                    start = int(left)
                    end = min(size - 1, int(right)) if right else size - 1
                else:
                    start = max(0, size - int(right))
                if start > end or start >= size:
                    return self._send({"error": "Range out of bounds"}, 416)
                status = 206

            self.send_response(status)
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(max(0, end - start + 1)))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = fh.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise ValueError("Invalid request body length.")
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                if path == "/api/health":
                    return self._send(
                        {
                            "status": "ok",
                            "service": "avfs-core",
                            "mode": "local",
                            "auth_required": bool(backend.auth_token),
                        }
                    )
                if path.startswith("/api/") and not self._is_authorized(parsed.query):
                    return self._send({"error": "Unauthorized", "code": "UNAUTHORIZED"}, 401)
                if path in ("/", "/studio.html"):
                    return self._send_file(WEB_DIR / "studio.html")
                if path in ("/studio.js", "/studio.css"):
                    return self._send_file(WEB_DIR / path.lstrip("/"))
                if path == "/api/runtime":
                    blender_exe = find_blender()
                    all_jobs = backend.job_manager.list_jobs()
                    return self._send(
                        {
                            "mode": "local",
                            "projects_root": str(backend.projects_root),
                            "blender_available": blender_exe is not None,
                            "blender_path": blender_exe,
                            "job_counts": {
                                "total": len(all_jobs),
                                "running": sum(1 for j in all_jobs if j.status == "running"),
                                "queued": sum(1 for j in all_jobs if j.status == "queued"),
                                "failed": sum(1 for j in all_jobs if j.status == "failed"),
                            },
                        }
                    )
                if path == "/api/providers":
                    gm = GeminiVideoGenerationProvider(backend.projects_root / ".gen_work")
                    rw = RunwayVideoGenerationProvider(backend.projects_root / ".gen_work")
                    mk = backend.video_provider
                    return self._send(
                        {
                            "providers": [
                                {
                                    "provider_id": "gemini",
                                    "label": "Google Gemini Veo",
                                    "model_id": gm.model_name,
                                    "configured": gm.is_configured(),
                                    "is_mock": False,
                                    "capabilities": gm.capabilities(),
                                },
                                {
                                    "provider_id": "runway",
                                    "label": "Runway Gen-4 Turbo",
                                    "model_id": rw.model_name,
                                    "configured": rw.is_configured(),
                                    "is_mock": False,
                                    "capabilities": rw.capabilities(),
                                },
                                {
                                    "provider_id": "mock",
                                    "label": "内置离线模拟",
                                    "model_id": mk.model_name,
                                    "configured": True,
                                    "is_mock": True,
                                    "capabilities": mk.capabilities(),
                                },
                            ]
                        }
                    )
                if path == "/api/image-providers":
                    return self._send({"providers": list_image_providers(backend.projects_root / ".gen_work")})
                if path == "/api/global-assets":
                    qs = parse_qs(parsed.query)
                    lib = GlobalAssetLibrary(backend.projects_root)
                    raw_tags = qs.get("tags", [""])[0]
                    tags = [t.strip() for t in raw_tags.split(",") if t.strip()] if raw_tags else None
                    items = lib.search_assets(
                        query=qs.get("q", [""])[0],
                        asset_type=qs.get("asset_type", [None])[0],
                        tags=tags,
                        sort_by=qs.get("sort_by", ["created_at"])[0],
                    )
                    return self._send({"assets": items})
                if path.startswith("/api/global-assets/files/"):
                    fname = path[len("/api/global-assets/files/") :].strip("/")
                    lib = GlobalAssetLibrary(backend.projects_root)
                    return self._send_file(lib.resolve_file_path(fname))
                if path.startswith("/api/global-assets/"):
                    gid = path[len("/api/global-assets/") :].strip("/")
                    lib = GlobalAssetLibrary(backend.projects_root)
                    latest = lib.get_asset_version(gid)
                    if latest is None:
                        return self._send({"error": "Global asset not found"}, 404)
                    return self._send(
                        {
                            "asset": latest.to_dict(),
                            "versions": [v.to_dict() for v in lib.list_versions(gid)],
                        }
                    )
                if path == "/api/assets":
                    qs = parse_qs(parsed.query)
                    reg = project.get_project_asset_registry(backend.projects_root)
                    items = [
                        asdict(a)
                        for a in reg.list_assets(
                            asset_type=qs.get("asset_type", [None])[0],
                            tag=qs.get("tag", [None])[0],
                        )
                    ]
                    return self._send({"count": len(items), "assets": items})
                if path.startswith("/api/assets/") and path.endswith("/file"):
                    aid = path[len("/api/assets/") : -len("/file")].strip("/")
                    reg = project.get_project_asset_registry(backend.projects_root)
                    return self._send_file(reg.resolve_storage_path(aid))
                if path == "/api/image-providers":
                    return self._send({"providers": list_image_providers(backend.projects_root / ".gen_work")})
                if path == "/api/global-assets":
                    lib = GlobalAssetLibrary(backend.projects_root)
                    ver = lib.create_asset(
                        asset_type=str(body.get("asset_type") or "OTHER"),
                        name=str(body["name"]),
                        description=str(body.get("description") or ""),
                        metadata=body.get("metadata"),
                        reference_images=body.get("reference_images"),
                        file_paths=body.get("file_paths"),
                        tags=body.get("tags"),
                        source_project_id=body.get("source_project_id"),
                    )
                    return self._send({"asset": ver.to_dict()}, 201)
                if path == "/api/global-assets/backup":
                    lib = GlobalAssetLibrary(backend.projects_root)
                    out = lib.export_backup(body.get("backup_path") or (backend.projects_root / ".avfs_global_assets" / "backup.zip"))
                    return self._send({"backup_path": str(out)})
                if path == "/api/global-assets/restore":
                    lib = GlobalAssetLibrary(backend.projects_root)
                    res = lib.restore_backup(body["backup_path"])
                    return self._send(res)
                if path.startswith("/api/global-assets/") and path.endswith("/versions"):
                    gid = path[len("/api/global-assets/") : -len("/versions")].strip("/")
                    lib = GlobalAssetLibrary(backend.projects_root)
                    ver = lib.create_new_version(
                        gid,
                        name=body.get("name"),
                        description=body.get("description"),
                        metadata=body.get("metadata"),
                        reference_images=body.get("reference_images"),
                        file_paths=body.get("file_paths"),
                        tags=body.get("tags"),
                        source_project_id=body.get("source_project_id"),
                    )
                    return self._send({"asset": ver.to_dict()}, 201)
                if path == "/api/projects":
                    qs = parse_qs(parsed.query)
                    q = qs.get("q", [None])[0]
                    return self._send({"projects": project.list_projects(backend.projects_root, query=q)})
                if path == "/api/media":
                    assets = [
                        {
                            "asset_id": a.asset_id,
                            "media_type": a.media_type,
                            "duration": a.duration,
                            "source_type": a.source_type,
                            "checksum": a.checksum,
                        }
                        for a in backend.media_registry.list_assets()
                    ]
                    return self._send({"assets": assets})
                if path.startswith("/api/media/") and path.endswith("/file"):
                    aid = path[len("/api/media/") : -len("/file")].strip("/")
                    return self._send_file(backend.media_registry.resolve_asset_path(aid))
                if path.startswith("/api/series/") and path.endswith("/episodes"):
                    sid = path[len("/api/series/") : -len("/episodes")].strip("/")
                    return self._send({"episodes": mcp_server.list_episodes(sid)})
                if path == "/api/jobs":
                    qs = parse_qs(parsed.query)
                    items = [
                        backend.serialize_job(j)
                        for j in backend.job_manager.list_jobs(
                            project_id=qs.get("project_id", [None])[0],
                            status=qs.get("status", [None])[0],
                            job_type=qs.get("job_type", [None])[0],
                        )
                    ]
                    return self._send({"count": len(items), "jobs": items})
                if path.startswith("/api/jobs/"):
                    rest = path[len("/api/jobs/") :].strip("/")
                    if rest.endswith("/history"):
                        jid = rest[: -len("/history")].strip("/")
                        attempts = [asdict(a) for a in backend.job_manager.get_job_history(jid)]
                        return self._send({"job_id": jid, "attempts": attempts})
                    if rest.endswith("/events"):
                        jid = rest[: -len("/events")].strip("/")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Cache-Control", "no-store")
                        self._cors_headers()
                        self.end_headers()
                        for _ in range(120):
                            payload = backend.get_job(jid)
                            self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode("utf-8"))
                            self.wfile.flush()
                            if payload["status"] in ("succeeded", "failed", "cancelled"):
                                break
                            time.sleep(0.25)
                        return
                    return self._send(backend.get_job(rest))
                if path.startswith("/api/projects/"):
                    rest = path[len("/api/projects/") :]
                    if rest.endswith("/film"):
                        pid = rest[: -len("/film")].strip("/")
                        return self._send(mcp_server.get_film(pid))
                    if rest.endswith("/script"):
                        pid = rest[: -len("/script")].strip("/")
                        return self._send(project.get_script(backend.projects_root, pid))
                    if rest.endswith("/analysis"):
                        pid = rest[: -len("/analysis")].strip("/")
                        return self._send({"project_id": pid, "analysis": project.get_analysis(backend.projects_root, pid)})
                    if "/semantic-scene/objects/" in rest:
                        pid, oid = rest.split("/semantic-scene/objects/", 1)
                        pid = pid.strip("/")
                        oid = oid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            raise ValueError("Semantic scene not found.")
                        if sc.locked:
                            raise ValueError(f"Scene {sc.scene_id} v{sc.version} is LOCKED. Create a new version first.")
                        obj = sc.get_object(oid)
                        if obj is None:
                            raise ValueError(f"Object '{oid}' not found in scene.")
                        if "position" in body:
                            obj.position = [float(x) for x in body["position"][:3]]
                        if "rotation" in body:
                            obj.rotation = [float(x) for x in body["rotation"][:3]]
                        if "dimensions" in body:
                            obj.dimensions = [float(x) for x in body["dimensions"][:3]]
                        obj.refresh_bounds()
                        save_semantic_scene(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict(), "validation": validate_semantic_scene(sc)})
                    if "/semantic-scene/cameras/" in rest:
                        pid, cid = rest.split("/semantic-scene/cameras/", 1)
                        pid = pid.strip("/")
                        cid = cid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            raise ValueError("Semantic scene not found.")
                        if sc.locked:
                            raise ValueError(f"Scene {sc.scene_id} v{sc.version} is LOCKED. Create a new version first.")
                        cam = sc.get_camera(cid)
                        if cam is None:
                            raise ValueError(f"Camera '{cid}' not found in scene.")
                        if "position" in body:
                            cam.position = [float(x) for x in body["position"][:3]]
                        if "target" in body:
                            cam.target = [float(x) for x in body["target"][:3]]
                        if "lens_mm" in body:
                            cam.lens_mm = float(body["lens_mm"])
                        save_semantic_scene(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict(), "validation": validate_semantic_scene(sc)})
                    if "/bible/characters/" in rest:
                        pid, cid = rest.split("/bible/characters/", 1)
                        pid = pid.strip("/")
                        cid = cid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        film = project.load_effective_film(backend.projects_root, pid)
                        char, impacted = update_character_profile(bible_obj, cid, body, film=film)
                        save_bible(pdir, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "character": char.to_dict(),
                                "impacted_shots": impacted,
                                "bible": bible_obj.to_dict(),
                            }
                        )
                    if "/bible/environments/" in rest:
                        pid, eid = rest.split("/bible/environments/", 1)
                        pid = pid.strip("/")
                        eid = eid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        film = project.load_effective_film(backend.projects_root, pid)
                        env, impacted = update_environment_profile(bible_obj, eid, body, film=film)
                        save_bible(pdir, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "environment": env.to_dict(),
                                "impacted_shots": impacted,
                                "bible": bible_obj.to_dict(),
                            }
                        )
                    if "/bible/props/" in rest:
                        pid, prid = rest.split("/bible/props/", 1)
                        pid = pid.strip("/")
                        prid = prid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        prop = update_prop_profile(bible_obj, prid, body)
                        save_bible(pdir, bible_obj)
                        return self._send({"project_id": pid, "prop": prop.to_dict(), "bible": bible_obj.to_dict()})
                    if rest.endswith("/cast"):
                        pid = rest[: -len("/cast")].strip("/")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        analysis = project.get_analysis(backend.projects_root, pid) or {}
                        meta = project.get_project_meta(backend.projects_root, pid)
                        cast_overrides = meta.get("cast_overrides", {})
                        reg = project.get_project_asset_registry(backend.projects_root)
                        proj_assets = [asdict(a) for a in reg.list_assets(tag=f"project:{pid}")]

                        char_map: dict[str, dict[str, Any]] = {}
                        for sc in film.get("scenes", []):
                            for act in sc.get("actors", []):
                                aid = act["id"]
                                ov = cast_overrides.get("characters", {}).get(aid, {})
                                char_map[aid] = {
                                    "id": aid,
                                    "name": ov.get("name") or act.get("display_name") or aid,
                                    "description": ov.get("description", ""),
                                    "reference_asset_ids": list(ov.get("reference_asset_ids", [])),
                                }
                        for ch in analysis.get("characters", []):
                            aid = ch["id"]
                            ov = cast_overrides.get("characters", {}).get(aid, {})
                            if aid not in char_map:
                                char_map[aid] = {
                                    "id": aid,
                                    "name": ov.get("name") or ch.get("name") or aid,
                                    "description": ov.get("description") or ch.get("description", ""),
                                    "reference_asset_ids": list(ov.get("reference_asset_ids") or ch.get("reference_asset_ids", [])),
                                }

                        scene_list = []
                        for sc in film.get("scenes", []):
                            sid = sc["id"]
                            ov = cast_overrides.get("scenes", {}).get(sid, {})
                            scene_list.append(
                                {
                                    "id": sid,
                                    "name": ov.get("name") or sid,
                                    "description": ov.get("description") or f"场景资产：{sc.get('set', {}).get('asset', '')}",
                                    "duration": sc.get("duration", 0.0),
                                }
                            )
                        return self._send(
                            {
                                "project_id": pid,
                                "revision": doc["revision"],
                                "characters": list(char_map.values()),
                                "scenes": scene_list,
                                "project_assets": proj_assets,
                                "confirmed": bool(cast_overrides.get("confirmed", False)),
                            }
                        )
                    if rest.endswith("/shots"):
                        pid = rest[: -len("/shots")].strip("/")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        shots_out = []
                        for sc in film.get("scenes", []):
                            sc_actors = [a["id"] for a in sc.get("actors", [])]
                            for sh in sc.get("shots", []):
                                shots_out.append(
                                    {
                                        "shot_id": sh["id"],
                                        "scene_id": sc["id"],
                                        "start": sh["start"],
                                        "end": sh["end"],
                                        "actors": sh.get("actors", sc_actors),
                                        "description": sh.get("description") or sh.get("story_beat") or sh["id"],
                                        "story_beat": sh.get("story_beat"),
                                        "production_mode": sh.get("production_mode", "deterministic"),
                                        "production_status": sh.get("production_status", "pending"),
                                        "camera": sh.get("camera", {}),
                                    }
                                )
                        return self._send({"project_id": pid, "revision": doc["revision"], "shots": shots_out})
                    if rest.endswith("/keyframes") and "/shots/" in rest:
                        pid, tail = rest.split("/shots/", 1)
                        pid = pid.strip("/")
                        sid = tail[: -len("/keyframes")].strip("/")
                        doc = mcp_server.get_film(pid)
                        target_shot = None
                        target_scene = None
                        for sc in doc["film"].get("scenes", []):
                            for sh in sc.get("shots", []):
                                if sh["id"] == sid:
                                    target_shot = sh
                                    target_scene = sc["id"]
                        if target_shot is None:
                            raise FilmFormatError(f"Shot '{sid}' not found.")
                        dec = evaluate_shot(target_scene, target_shot)
                        rec = recommend_keyframe_layout(target_shot, dec)
                        return self._send(
                            {
                                "project_id": pid,
                                "shot_id": sid,
                                "plan": project.get_keyframe_plan(backend.projects_root, pid, sid),
                                "recommendation": rec,
                            }
                        )
                    if rest.endswith("/director/plan"):
                        pid = rest[: -len("/director/plan")].strip("/")
                        return self._send(
                            {"project_id": pid, "plan": project.get_production_plan(backend.projects_root, pid)}
                        )
                    if rest.endswith("/generation-attempts"):
                        pid = rest[: -len("/generation-attempts")].strip("/")
                        return self._send(
                            {"project_id": pid, "attempts": project.get_generation_attempts(backend.projects_root, pid)}
                        )
                    if rest.endswith("/bible/audit"):
                        pid = rest[: -len("/bible/audit")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        film = project.load_effective_film(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        return self._send({"project_id": pid, **audit_asset_continuity(film, bible_obj)})
                    if rest.endswith("/bible"):
                        pid = rest[: -len("/bible")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        return self._send(
                            {
                                "project_id": pid,
                                "bible": bible_obj.to_dict() if bible_obj else None,
                                "readiness": check_bible_readiness(bible_obj),
                            }
                        )
                    if rest.endswith("/semantic-scene/validate"):
                        pid = rest[: -len("/semantic-scene/validate")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            return self._send({"project_id": pid, "summary": {"PASS": 0, "WARNING": 0, "FAIL": 1, "UNKNOWN": 0}, "checks": []})
                        return self._send({"project_id": pid, **validate_semantic_scene(sc)})
                    if rest.endswith("/semantic-scene"):
                        pid = rest[: -len("/semantic-scene")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        return self._send({"project_id": pid, "scene": sc.to_dict() if sc else None})
                    if rest.endswith("/global-assets"):
                        pid = rest[: -len("/global-assets")].strip("/")
                        lib = GlobalAssetLibrary(backend.projects_root)
                        return self._send({"project_id": pid, "refs": lib.list_project_refs(pid)})
                    if rest.endswith("/continuity"):
                        pid = rest[: -len("/continuity")].strip("/")
                        film = project.load_effective_film(backend.projects_root, pid)
                        return self._send({"warnings": check_continuity(film)})
                    if "/renders/" in rest:
                        pid, rel = rest.split("/renders/", 1)
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        target = (pdir / "renders" / rel).resolve()
                        if (pdir / "renders").resolve() not in target.parents or not target.is_file():
                            return self._send({"error": "Render artifact not found"}, 404)
                        return self._send_file(target)
                    pid = rest.strip("/")
                    if pid:
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        meta = project.get_project_meta(backend.projects_root, pid)
                        scenes = film.get("scenes", [])
                        shots = [sh for sc in scenes for sh in sc.get("shots", [])]
                        actor_ids = {a["id"] for sc in scenes for a in sc.get("actors", [])}
                        return self._send(
                            {
                                "project_id": pid,
                                "revision": doc["revision"],
                                "title": film.get("title", pid),
                                "description": meta.get("description", ""),
                                "updated_at": meta.get("updated_at"),
                                "fps": film.get("fps", 24),
                                "duration": sum(float(sc.get("duration", 0.0)) for sc in scenes),
                                "scene_count": len(scenes),
                                "shot_count": len(shots),
                                "actor_count": len(actor_ids),
                                "film": film,
                            }
                        )
                return self._send({"error": "Not found"}, 404)
            except (project.ProjectError, MediaRegistryError, AssetRegistryError, FilmFormatError, ValueError) as exc:
                return self._send({"error": str(exc)}, 400)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                if path.startswith("/api/") and not self._is_authorized(parsed.query):
                    return self._send({"error": "Unauthorized", "code": "UNAUTHORIZED"}, 401)
                body = self._read_json()
                if path == "/api/jobs":
                    job = backend.job_manager.submit_job(
                        project_id=body["project_id"],
                        job_type=body["job_type"],
                        episode_id=body.get("episode_id"),
                        input_revision=body.get("input_revision"),
                        input_parameters=body.get("input_parameters"),
                        idempotency_key=body.get("idempotency_key"),
                        retry_safe=body.get("retry_safe"),
                        run_async=bool(body.get("run_async", True)),
                    )
                    return self._send(backend.serialize_job(job), 202)
                if path.startswith("/api/jobs/"):
                    rest = path[len("/api/jobs/") :]
                    if rest.endswith("/cancel"):
                        jid = rest[: -len("/cancel")].strip("/")
                        return self._send(backend.serialize_job(backend.job_manager.cancel_job(jid)))
                    if rest.endswith("/retry"):
                        jid = rest[: -len("/retry")].strip("/")
                        job = backend.job_manager.retry_job(
                            jid,
                            run_async=bool(body.get("run_async", True)),
                            force_reconcile=bool(body.get("force_reconcile", False)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                if path == "/api/image-providers":
                    return self._send({"providers": list_image_providers(backend.projects_root / ".gen_work")})
                if path == "/api/global-assets":
                    lib = GlobalAssetLibrary(backend.projects_root)
                    ver = lib.create_asset(
                        asset_type=str(body.get("asset_type") or "OTHER"),
                        name=str(body["name"]),
                        description=str(body.get("description") or ""),
                        metadata=body.get("metadata"),
                        reference_images=body.get("reference_images"),
                        file_paths=body.get("file_paths"),
                        tags=body.get("tags"),
                        source_project_id=body.get("source_project_id"),
                    )
                    return self._send({"asset": ver.to_dict()}, 201)
                if path == "/api/global-assets/backup":
                    lib = GlobalAssetLibrary(backend.projects_root)
                    out = lib.export_backup(body.get("backup_path") or (backend.projects_root / ".avfs_global_assets" / "backup.zip"))
                    return self._send({"backup_path": str(out)})
                if path == "/api/global-assets/restore":
                    lib = GlobalAssetLibrary(backend.projects_root)
                    res = lib.restore_backup(body["backup_path"])
                    return self._send(res)
                if path.startswith("/api/global-assets/") and path.endswith("/versions"):
                    gid = path[len("/api/global-assets/") : -len("/versions")].strip("/")
                    lib = GlobalAssetLibrary(backend.projects_root)
                    ver = lib.create_new_version(
                        gid,
                        name=body.get("name"),
                        description=body.get("description"),
                        metadata=body.get("metadata"),
                        reference_images=body.get("reference_images"),
                        file_paths=body.get("file_paths"),
                        tags=body.get("tags"),
                        source_project_id=body.get("source_project_id"),
                    )
                    return self._send({"asset": ver.to_dict()}, 201)
                if path == "/api/projects":
                    return self._send(
                        mcp_server.create_project(
                            body["project_id"],
                            body.get("title", ""),
                            kind=body.get("kind", "film"),
                            fps=int(body.get("fps", 24)),
                        ),
                        201,
                    )
                if path.startswith("/api/projects/"):
                    rest = path[len("/api/projects/") :]
                    if rest.endswith("/actor"):
                        pid = rest[: -len("/actor")].strip("/")
                        return self._send(
                            mcp_server.update_actor_performance(
                                pid,
                                body["actor_id"],
                                keyframes=body.get("keyframes"),
                                action_tracks=body.get("action_tracks"),
                                expected_revision=body.get("expected_revision"),
                            )
                        )
                    if rest.endswith("/camera"):
                        pid = rest[: -len("/camera")].strip("/")
                        return self._send(
                            mcp_server.update_camera(
                                pid,
                                body["shot_id"],
                                body["camera"],
                                expected_revision=body.get("expected_revision"),
                            )
                        )
                    if rest.endswith("/shot-meta"):
                        pid = rest[: -len("/shot-meta")].strip("/")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        sid = body["shot_id"]
                        found = False
                        for sc in film["scenes"]:
                            for sh in sc.get("shots", []):
                                if sh["id"] == sid:
                                    for k in ("production_mode", "production_status", "story_beat", "media_asset", "continuity_in", "continuity_out"):
                                        if k in body:
                                            sh[k] = body[k]
                                    found = True
                        if not found:
                            raise FilmFormatError(f"Shot '{sid}' not found.")
                        saved = project.save_film(backend.projects_root, pid, film, expected_revision=body.get("expected_revision"))
                        return self._send({"project_id": pid, "shot_id": sid, "revision": saved["revision"]})
                    if rest.endswith("/keyframes/plan") and "/shots/" in rest:
                        pid, tail = rest.split("/shots/", 1)
                        pid = pid.strip("/")
                        sid = tail[: -len("/keyframes/plan")].strip("/")
                        doc = mcp_server.get_film(pid)
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        plan = build_keyframe_plan(
                            pid,
                            doc["film"],
                            sid,
                            strategy=body.get("strategy", "uniform"),
                            timestamps=body.get("timestamps"),
                            count=body.get("count"),
                            bible=bible_obj,
                        )
                        saved = project.save_keyframe_plan(backend.projects_root, pid, sid, keyframe_plan_to_dict(plan))
                        return self._send({"project_id": pid, "shot_id": sid, "plan": saved})
                    if rest.endswith("/keyframes/render") and "/shots/" in rest:
                        pid, tail = rest.split("/shots/", 1)
                        pid = pid.strip("/")
                        sid = tail[: -len("/keyframes/render")].strip("/")
                        doc = mcp_server.get_film(pid)
                        pdoc = project.get_keyframe_plan(backend.projects_root, pid, sid)
                        if not pdoc:
                            plan = build_keyframe_plan(pid, doc["film"], sid)
                        else:
                            plan = KeyframePlan(
                                project_id=pid,
                                shot_id=sid,
                                scene_id=pdoc["scene_id"],
                                duration=float(pdoc["duration"]),
                                fps=int(pdoc["fps"]),
                                strategy=pdoc.get("strategy", "uniform"),
                                keyframes=[
                                    KeyframeSpec(
                                        keyframe_id=k["keyframe_id"],
                                        timestamp=float(k["timestamp"]),
                                        characters=[KeyframeCharacterState(**c) for c in k["characters"]],
                                        scene_state=dict(k["scene_state"]),
                                        camera=dict(k["camera"]),
                                        asset_id=k.get("asset_id"),
                                    )
                                    for k in pdoc.get("keyframes", [])
                                ],
                                confirmed=bool(pdoc.get("confirmed", False)),
                                preview_video_asset_id=pdoc.get("preview_video_asset_id"),
                            )
                        render_keyframe_plan(
                            backend.projects_root,
                            doc["film"],
                            plan,
                            width=int(body.get("width", 480)),
                            height=int(body.get("height", 270)),
                            only_keyframe_id=body.get("keyframe_id"),
                        )
                        preview_info = None
                        if body.get("build_preview", True) and all(k.asset_id for k in plan.keyframes):
                            preview_info = build_action_preview_video(backend.projects_root, plan)
                        saved = project.save_keyframe_plan(backend.projects_root, pid, sid, keyframe_plan_to_dict(plan))
                        return self._send({"project_id": pid, "shot_id": sid, "plan": saved, "preview": preview_info})
                    if rest.endswith("/keyframes/generate-video") and "/shots/" in rest:
                        pid, tail = rest.split("/shots/", 1)
                        pid = pid.strip("/")
                        sid = tail[: -len("/keyframes/generate-video")].strip("/")
                        pdoc = project.get_keyframe_plan(backend.projects_root, pid, sid)
                        if not pdoc:
                            raise ValueError("请先生成并确认关键帧方案后再发起视频生成。")
                        prov_id = body.get("provider_id") or "mock"
                        prov = get_video_provider(prov_id, backend.projects_root / ".gen_work")
                        reg = project.get_project_asset_registry(backend.projects_root)
                        kfs = pdoc.get("keyframes", [])
                        kf_input = KeyframeVideoInput(
                            duration=float(pdoc["duration"]),
                            fps=int(pdoc["fps"]),
                            keyframes=[
                                {
                                    "keyframe_id": k["keyframe_id"],
                                    "asset_id": k.get("asset_id"),
                                    "timestamp": k["timestamp"],
                                    "image_path": str(reg.resolve_storage_path(k["asset_id"])) if k.get("asset_id") else None,
                                }
                                for k in kfs
                            ],
                            timestamps=[float(k["timestamp"]) for k in kfs],
                            character_references=list(body.get("character_references") or []),
                            scene_references=list(body.get("scene_references") or []),
                            action_description=str(body.get("prompt") or sid),
                            camera_description=str(body.get("camera_description") or ""),
                        )
                        prev_path = (
                            str(reg.resolve_storage_path(pdoc["preview_video_asset_id"]))
                            if pdoc.get("preview_video_asset_id")
                            else None
                        )
                        adapted = adapt_keyframe_input_for_provider(
                            kf_input,
                            provider_id=prov.provider_name,
                            capabilities=prov.capabilities(),
                            preview_video_path=prev_path,
                        )
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        film_doc = project.load_effective_film(backend.projects_root, pid)
                        shot_obj = next(
                            (sh for sc in film_doc.get("scenes", []) for sh in sc.get("shots", []) if sh["id"] == sid),
                            {"id": sid},
                        )
                        global_refs = GlobalAssetLibrary(backend.projects_root).list_project_refs(pid)
                        manifest = build_asset_manifest(
                            project_id=pid,
                            shot_id=sid,
                            shot=shot_obj,
                            bible=bible_obj,
                            provider_id=prov_id,
                            model_id=prov.capabilities().get("model_id", prov_id),
                            generation_params={"duration": kf_input.duration, "adapted_mode": adapted.get("selected_input_mode")},
                            global_refs=global_refs,
                        )
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="ai_video_generation",
                            input_parameters={
                                "shot_id": sid,
                                "provider_id": prov_id,
                                "prompt": kf_input.action_description,
                                "duration": kf_input.duration,
                                "reference_assets": [k["asset_id"] for k in kfs if k.get("asset_id")],
                                "asset_manifest": manifest,
                                "parameters": {"adapted_input": adapted},
                            },
                            run_async=bool(body.get("run_async", True)),
                        )
                        audit = audit_asset_continuity(film_doc, bible_obj) if bible_obj else None
                        return self._send(
                            {"job": backend.serialize_job(job), "adapted": adapted, "asset_manifest": manifest, "audit": audit},
                            202,
                        )
                    if rest.endswith("/shots/generate"):
                        pid = rest[: -len("/shots/generate")].strip("/")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        analysis = project.get_analysis(backend.projects_root, pid)
                        if not analysis or not analysis.get("segments"):
                            script_text = project.get_script(backend.projects_root, pid)["script"]
                            if not script_text.strip():
                                raise ValueError("请先编写并分析剧本后再生成镜头。")
                            res = mcp_server.import_screenplay(pid, script_text, expected_revision=body.get("expected_revision"))
                            return self._send(res)

                        segs = analysis["segments"]
                        scene_id = (analysis.get("scenes") or [{}])[0].get("id") or segs[0].get("scene_id") or "living_room_01"
                        actor_ids = [c["id"] for c in analysis.get("characters", []) if c.get("id")] or ["maya"]
                        beats = [
                            StoryBeat(
                                beat_index=idx,
                                scene_id=s.get("scene_id") or scene_id,
                                actors=list(s.get("actors") or actor_ids[:1]),
                                relationship="companion",
                                emotion=s.get("emotion", "calm"),
                                cause=s.get("summary", ""),
                                action_intent=s.get("action_intent", "idle"),
                                target_id=s.get("target_id"),
                                target_point=s.get("target_point"),
                                shot_intent=s.get("shot_intent", "wide"),
                                duration_s=float(s.get("duration_s", 2.0)),
                                dialogue=s.get("dialogue"),
                                reaction_mode=s.get("reaction_mode", "initiate"),
                            )
                            for idx, s in enumerate(segs)
                        ]
                        plan = StoryPlan(
                            title=film.get("title", pid),
                            fps=int(film.get("fps", 24)),
                            scene_id=scene_id,
                            actors=actor_ids,
                            beats=beats,
                            planner_source=analysis.get("analysis_source", "rule_based"),
                        )
                        compiled = compile_story_plan_to_film(plan)
                        for idx, sh in enumerate(compiled["scenes"][0].get("shots", [])):
                            if idx < len(segs):
                                sh["story_beat"] = segs[idx].get("segment_id")
                                sh["description"] = segs[idx].get("summary") or sh["id"]
                                sh["actors"] = list(segs[idx].get("actors") or [])
                                sh["production_mode"] = "deterministic"
                                sh["production_status"] = "pending"
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if (bible_obj is not None or bool(body.get("require_bible"))) and not bool(body.get("allow_skip_review", False)):
                            readiness = check_bible_readiness(bible_obj)
                            if not readiness["ready_for_storyboard"]:
                                missing = ", ".join(readiness["missing"])
                                raise ValueError(
                                    f"请先生成并审核人物与场景参考图后再生成正式分镜（缺少：{missing}）。"
                                )
                        if bible_obj is not None:
                            compiled = bind_bibles_to_film(compiled, bible_obj)
                        saved = project.save_film(
                            backend.projects_root,
                            pid,
                            compiled,
                            expected_revision=body.get("expected_revision"),
                        )
                        return self._send(
                            {
                                "project_id": pid,
                                "revision": saved["revision"],
                                "shots": len(compiled["scenes"][0]["shots"]),
                            }
                        )
                    if rest.endswith("/generate"):
                        pid = rest[: -len("/generate")].strip("/")
                        prompt = body.get("prompt", "Generated shot")
                        dur = float(body.get("duration", 4.0))
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="ai_video_generation",
                            input_parameters={"prompt": prompt, "duration": dur},
                            run_async=bool(body.get("run_async", True)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                    if rest.endswith("/preview"):
                        pid = rest[: -len("/preview")].strip("/")
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="blender_render",
                            input_parameters={
                                "mode": "preview",
                                "backend": body.get("backend", "auto"),
                                "keyframes_only": True,
                            },
                            run_async=bool(body.get("run_async", True)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                    if rest.endswith("/script"):
                        pid = rest[: -len("/script")].strip("/")
                        project.save_script(
                            backend.projects_root,
                            pid,
                            body["script"],
                            expected_revision=body.get("expected_revision"),
                        )
                        return self._send(
                            mcp_server.import_screenplay(
                                pid,
                                body["script"],
                                expected_revision=body.get("expected_revision"),
                            )
                        )
                    if rest.endswith("/analyze"):
                        pid = rest[: -len("/analyze")].strip("/")
                        if isinstance(body.get("script"), str) and body["script"].strip():
                            project.save_script(backend.projects_root, pid, body["script"])
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="script_analysis",
                            input_parameters={"script": body.get("script")},
                            run_async=bool(body.get("run_async", True)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                    if rest.endswith("/regenerate") and "/shots/" in rest:
                        pid, tail = rest.split("/shots/", 1)
                        pid = pid.strip("/")
                        sid = tail[: -len("/regenerate")].strip("/")
                        doc = mcp_server.get_film(pid)
                        target_shot = None
                        target_scene = None
                        for sc in doc["film"].get("scenes", []):
                            for sh in sc.get("shots", []):
                                if sh["id"] == sid:
                                    target_shot = sh
                                    target_scene = sc["id"]
                                    break
                        if target_shot is None:
                            raise FilmFormatError(f"Shot '{sid}' not found.")
                        mode = target_shot.get("production_mode", "deterministic")
                        if mode == "generative":
                            job = backend.job_manager.submit_job(
                                project_id=pid,
                                job_type="ai_video_generation",
                                input_parameters={
                                    "shot_id": sid,
                                    "provider_id": body.get("provider_id"),
                                    "prompt": target_shot.get("description") or sid,
                                    "duration": max(1.0, float(target_shot["end"]) - float(target_shot["start"])),
                                },
                                run_async=bool(body.get("run_async", True)),
                            )
                        else:
                            job = backend.job_manager.submit_job(
                                project_id=pid,
                                job_type="blender_render",
                                input_parameters={
                                    "mode": "preview",
                                    "scene_id": target_scene,
                                    "backend": body.get("backend", "auto"),
                                    "keyframes_only": True,
                                },
                                run_async=bool(body.get("run_async", True)),
                            )
                        return self._send(backend.serialize_job(job), 202)
                    if rest.endswith("/assets"):
                        pid = rest[: -len("/assets")].strip("/")
                        project.resolve_project_dir(backend.projects_root, pid)
                        reg = project.get_project_asset_registry(backend.projects_root)
                        asset, is_dup = reg.register_asset(
                            asset_type=body.get("asset_type", "character_reference"),
                            name=body["name"],
                            asset_id=body.get("asset_id"),
                            description=body.get("description", ""),
                            source_path=body.get("source_path"),
                            tags=list({f"project:{pid}", *(body.get("tags") or [])}),
                            source="studio_ui",
                            allow_new_version=True,
                        )
                        return self._send({"asset": asdict(asset), "duplicate": is_dup}, 201)
                    if rest.endswith("/director/plan"):
                        pid = rest[: -len("/director/plan")].strip("/")
                        doc = mcp_server.get_film(pid)
                        prov_id = body.get("provider_id")
                        prov = get_video_provider(prov_id, backend.projects_root / ".gen_work")
                        caps = CapabilityProfile.detect(
                            ai_video_available=bool(body.get("ai_video_available", True)),
                            ai_video_is_mock=(prov.provider_name == "mock-video-provider"),
                            provider_capabilities=prov.capabilities(),
                        )
                        plan = plan_production(
                            pid,
                            doc["film"],
                            revision=doc["revision"],
                            capabilities=caps,
                            overrides=body.get("overrides"),
                        )
                        saved = project.save_production_plan(backend.projects_root, pid, production_plan_to_dict(plan))
                        return self._send({"project_id": pid, "plan": saved})
                    if rest.endswith("/resume") and "/generation-attempts/" in rest:
                        pid, tail = rest.split("/generation-attempts/", 1)
                        pid = pid.strip("/")
                        att_id = tail[: -len("/resume")].strip("/")
                        attempts = project.get_generation_attempts(backend.projects_root, pid)
                        target = next((a for a in attempts if a.get("attempt_id") == att_id), None)
                        if not target or not target.get("provider_task_id"):
                            raise ValueError(f"GenerationAttempt '{att_id}' not found or missing provider_task_id.")
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="ai_video_generation",
                            input_parameters={
                                "shot_id": target.get("shot_id"),
                                "provider_id": target.get("provider_id"),
                                "duration": target.get("duration") or 5.0,
                                "resume_provider_task_id": target["provider_task_id"],
                            },
                            run_async=bool(body.get("run_async", True)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                    if rest.endswith("/director/execute"):
                        pid = rest[: -len("/director/execute")].strip("/")
                        plan_doc = project.get_production_plan(backend.projects_root, pid)
                        if not plan_doc:
                            doc = mcp_server.get_film(pid)
                            plan_doc = production_plan_to_dict(plan_production(pid, doc["film"], revision=doc["revision"]))
                            project.save_production_plan(backend.projects_root, pid, plan_doc)
                        unconfirmed = [
                            d["shot_id"]
                            for d in plan_doc.get("decisions", [])
                            if d.get("selected_mode") == "manual_review" and not d.get("confirmed")
                        ]
                        if unconfirmed and not body.get("skip_unconfirmed"):
                            raise ValueError(
                                f"镜头 {', '.join(unconfirmed)} 需要人工审核或确认降级后才能执行生产。"
                            )
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="film_assembly",
                            input_parameters={
                                "use_production_plan": True,
                                "backend": body.get("backend", "auto"),
                                "mode": body.get("mode", "final"),
                                "export_mp4": True,
                            },
                            run_async=bool(body.get("run_async", True)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                    if rest.endswith("/semantic-scene/compose"):
                        pid = rest[: -len("/semantic-scene/compose")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        doc = mcp_server.get_film(pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        sp_text = str(body.get("screenplay_text") or "")
                        if not sp_text and (pdir / "script.txt").is_file():
                            sp_text = (pdir / "script.txt").read_text(encoding="utf-8")
                        sc = compose_semantic_scene(pid, film=doc["film"], bible=bible_obj, screenplay_text=sp_text)
                        save_semantic_scene(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict(), "validation": validate_semantic_scene(sc)})
                    if rest.endswith("/semantic-scene/render-references"):
                        pid = rest[: -len("/semantic-scene/render-references")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            doc = mcp_server.get_film(pid)
                            sc = compose_semantic_scene(pid, film=doc["film"], bible=load_bible(pdir, project_id=pid))
                        res = render_semantic_scene_references(
                            backend.projects_root,
                            pid,
                            sc,
                            width=int(body.get("width", 640)),
                            height=int(body.get("height", 360)),
                        )
                        return self._send({"project_id": pid, **res, "validation": validate_semantic_scene(sc)})
                    if rest.endswith("/semantic-scene/lock"):
                        pid = rest[: -len("/semantic-scene/lock")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            raise ValueError("Semantic scene not found; compose first.")
                        sc.locked = True
                        for obj in sc.objects:
                            obj.lock_status = "LOCKED"
                        save_semantic_scene(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict()})
                    if rest.endswith("/semantic-scene/new-version"):
                        pid = rest[: -len("/semantic-scene/new-version")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            raise ValueError("Semantic scene not found.")
                        sc = create_new_semantic_scene_version(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict()})
                    if rest.endswith("/global-assets/publish"):
                        pid = rest[: -len("/global-assets/publish")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        res = publish_bible_asset_to_global(
                            backend.projects_root,
                            pid,
                            bible_obj,
                            str(body["local_asset_id"]),
                            tags=body.get("tags"),
                        )
                        return self._send({"project_id": pid, **res}, 201)
                    if rest.endswith("/global-assets/import"):
                        pid = rest[: -len("/global-assets/import")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            doc = mcp_server.get_film(pid)
                            bible_obj = extract_bibles_from_script_or_film(pid, film=doc["film"])
                        res = import_global_asset_into_bible(
                            backend.projects_root,
                            pid,
                            bible_obj,
                            str(body["global_asset_id"]),
                            version_id=body.get("version_id"),
                            mode=str(body.get("mode") or "REFERENCE"),
                            project_role=body.get("project_role"),
                        )
                        return self._send({"project_id": pid, **res})
                    if rest.endswith("/bible/extract"):
                        pid = rest[: -len("/bible/extract")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        doc = mcp_server.get_film(pid)
                        existing = load_bible(pdir, project_id=pid)
                        screenplay = str(body.get("screenplay_text") or "")
                        if not screenplay:
                            sp_file = pdir / "screenplay.txt"
                            if sp_file.is_file():
                                screenplay = sp_file.read_text(encoding="utf-8")
                        extracted = extract_bibles_from_script_or_film(
                            pid,
                            screenplay_text=screenplay,
                            film=doc["film"],
                            existing_bible=existing,
                        )
                        save_bible(pdir, extracted)
                        return self._send(
                            {
                                "project_id": pid,
                                "bible": extracted.to_dict(),
                                "readiness": check_bible_readiness(extracted),
                            }
                        )
                    if rest.endswith("/bible/generate-references"):
                        pid = rest[: -len("/bible/generate-references")].strip("/")
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="bible_reference_generation",
                            input_parameters={
                                "provider_id": str(body.get("provider_id") or "mock"),
                                "target_ids": body.get("target_ids"),
                                "slots": body.get("slots"),
                            },
                            run_async=bool(body.get("run_async", False)),
                        )
                        res_data = job.result or {}
                        return self._send(
                            {
                                "project_id": pid,
                                "job_id": job.job_id,
                                "job": backend.serialize_job(job),
                                "bible": res_data.get("bible"),
                                "generated": res_data.get("generated", []),
                                "failed": res_data.get("failed", []),
                                "readiness": res_data.get("readiness"),
                            }
                        )
                    if rest.endswith("/bible/select-version"):
                        pid = rest[: -len("/bible/select-version")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        slot_obj = select_slot_version(
                            bible_obj,
                            str(body["owner_id"]),
                            str(body["slot"]),
                            int(body["version"]),
                        )
                        save_bible(pdir, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "slot": slot_obj.to_dict(),
                                "bible": bible_obj.to_dict(),
                            }
                        )
                    if "/bible/assets/" in rest and rest.endswith("/version"):
                        pid, tail = rest.split("/bible/assets/", 1)
                        pid = pid.strip("/")
                        asset_id = tail[: -len("/version")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        film = project.load_effective_film(backend.projects_root, pid)
                        ver_res = create_new_asset_version(bible_obj, asset_id, body.get("updates") or {}, film=film)
                        save_bible(pdir, bible_obj)
                        return self._send({"project_id": pid, **ver_res, "bible": bible_obj.to_dict()})
                    if "/bible/assets/" in rest and rest.endswith("/upgrade"):
                        pid, tail = rest.split("/bible/assets/", 1)
                        pid = pid.strip("/")
                        asset_id = tail[: -len("/upgrade")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        film = project.load_effective_film(backend.projects_root, pid)
                        up_res = apply_asset_upgrade_policy(
                            film,
                            asset_id=asset_id,
                            new_version=int(body.get("new_version", 2)),
                            policy=str(body.get("policy") or "new_shots_only"),
                            selected_shot_ids=body.get("selected_shot_ids"),
                        )
                        saved = project.save_film(backend.projects_root, pid, film)
                        return self._send({"project_id": pid, "revision": saved["revision"], **up_res})
                    if rest.endswith("/bible/lock"):
                        pid = rest[: -len("/bible/lock")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found; extract Bible first.")
                        lock_res = lock_bible_assets(bible_obj, target_ids=body.get("target_ids"))
                        save_bible(pdir, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "bible": bible_obj.to_dict(),
                                "readiness": check_bible_readiness(bible_obj),
                                **lock_res,
                            }
                        )
                    if rest.endswith("/storyboard/plan"):
                        pid = rest[: -len("/storyboard/plan")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        doc = mcp_server.get_film(pid)
                        screenplay = str(body.get("screenplay_text") or "")
                        allow_skip = bool(body.get("allow_skip_review", False))
                        if screenplay.strip():
                            planned_film = plan_storyboard_with_bibles(
                                screenplay,
                                bible=bible_obj,
                                allow_skip_review=allow_skip,
                                title=str(body.get("title") or doc["film"].get("title", pid)),
                                fps=int(body.get("fps") or doc["film"].get("fps", 24)),
                            )
                        else:
                            if bible_obj is None or not bible_obj.characters or not bible_obj.environments:
                                raise ValueError(
                                    "Cannot generate formal storyboard: Character Bible and Environment Bible must be created first."
                                )
                            readiness = check_bible_readiness(bible_obj)
                            if not allow_skip and not readiness["ready_for_storyboard"]:
                                raise ValueError(f"Bible assets incomplete: {', '.join(readiness['missing'])}.")
                            planned_film = bind_bibles_to_film(doc["film"], bible_obj)
                        saved = project.save_film(backend.projects_root, pid, planned_film)
                        audit = audit_asset_continuity(planned_film, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "revision": saved["revision"],
                                "film": planned_film,
                                "audit": audit,
                            }
                        )
                    if rest.endswith("/final"):
                        pid = rest[: -len("/final")].strip("/")
                        job = backend.job_manager.submit_job(
                            project_id=pid,
                            job_type="blender_render",
                            input_parameters={
                                "mode": "final",
                                "backend": body.get("backend", "auto"),
                            },
                            run_async=bool(body.get("run_async", True)),
                        )
                        return self._send(backend.serialize_job(job), 202)
                return self._send({"error": "Not found"}, 404)
            except project.RevisionConflictError as exc:
                return self._send({"error": str(exc)}, 409)
            except (project.ProjectError, FilmFormatError, JobError, ValueError, KeyError) as exc:
                return self._send({"error": str(exc)}, 400)

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                if path.startswith("/api/") and not self._is_authorized(parsed.query):
                    return self._send({"error": "Unauthorized", "code": "UNAUTHORIZED"}, 401)
                body = self._read_json()
                if path.startswith("/api/projects/"):
                    rest = path[len("/api/projects/") :]
                    if rest.endswith("/keyframes") and "/shots/" in rest:
                        pid, tail = rest.split("/shots/", 1)
                        pid = pid.strip("/")
                        sid = tail[: -len("/keyframes")].strip("/")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        target_scene = next(
                            (sc for sc in film.get("scenes", []) if any(sh["id"] == sid for sh in sc.get("shots", []))),
                            None,
                        )
                        if target_scene is None:
                            raise FilmFormatError(f"Shot '{sid}' not found.")
                        kfs_in = body.get("keyframes", [])
                        new_kfs = [
                            asdict(
                                evaluate_keyframe_at(
                                    target_scene,
                                    float(k["timestamp"]),
                                    keyframe_id=k.get("keyframe_id") or f"kf-{idx + 1:02d}",
                                    action_clips=film.get("action_clips"),
                                    asset_id=k.get("asset_id"),
                                )
                            )
                            for idx, k in enumerate(sorted(kfs_in, key=lambda x: float(x["timestamp"])))
                        ]
                        body_to_save = dict(body)
                        body_to_save["keyframes"] = new_kfs
                        saved = project.save_keyframe_plan(backend.projects_root, pid, sid, body_to_save)
                        return self._send({"project_id": pid, "shot_id": sid, "plan": saved})
                    if rest.endswith("/script"):
                        pid = rest[: -len("/script")].strip("/")
                        return self._send(
                            project.save_script(
                                backend.projects_root,
                                pid,
                                body.get("script", ""),
                                expected_revision=body.get("expected_revision"),
                            )
                        )
                    if rest.endswith("/analysis"):
                        pid = rest[: -len("/analysis")].strip("/")
                        return self._send(
                            {"project_id": pid, "analysis": project.save_analysis(backend.projects_root, pid, body)}
                        )
                    if "/semantic-scene/objects/" in rest:
                        pid, oid = rest.split("/semantic-scene/objects/", 1)
                        pid = pid.strip("/")
                        oid = oid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            raise ValueError("Semantic scene not found.")
                        if sc.locked:
                            raise ValueError(f"Scene {sc.scene_id} v{sc.version} is LOCKED. Create a new version first.")
                        obj = sc.get_object(oid)
                        if obj is None:
                            raise ValueError(f"Object '{oid}' not found in scene.")
                        if "position" in body:
                            obj.position = [float(x) for x in body["position"][:3]]
                        if "rotation" in body:
                            obj.rotation = [float(x) for x in body["rotation"][:3]]
                        if "dimensions" in body:
                            obj.dimensions = [float(x) for x in body["dimensions"][:3]]
                        obj.refresh_bounds()
                        save_semantic_scene(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict(), "validation": validate_semantic_scene(sc)})
                    if "/semantic-scene/cameras/" in rest:
                        pid, cid = rest.split("/semantic-scene/cameras/", 1)
                        pid = pid.strip("/")
                        cid = cid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        sc = load_semantic_scene(pdir)
                        if sc is None:
                            raise ValueError("Semantic scene not found.")
                        if sc.locked:
                            raise ValueError(f"Scene {sc.scene_id} v{sc.version} is LOCKED. Create a new version first.")
                        cam = sc.get_camera(cid)
                        if cam is None:
                            raise ValueError(f"Camera '{cid}' not found in scene.")
                        if "position" in body:
                            cam.position = [float(x) for x in body["position"][:3]]
                        if "target" in body:
                            cam.target = [float(x) for x in body["target"][:3]]
                        if "lens_mm" in body:
                            cam.lens_mm = float(body["lens_mm"])
                        save_semantic_scene(pdir, sc)
                        return self._send({"project_id": pid, "scene": sc.to_dict(), "validation": validate_semantic_scene(sc)})
                    if "/bible/characters/" in rest:
                        pid, cid = rest.split("/bible/characters/", 1)
                        pid = pid.strip("/")
                        cid = cid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        film = project.load_effective_film(backend.projects_root, pid)
                        char, impacted = update_character_profile(bible_obj, cid, body, film=film)
                        save_bible(pdir, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "character": char.to_dict(),
                                "impacted_shots": impacted,
                                "bible": bible_obj.to_dict(),
                            }
                        )
                    if "/bible/environments/" in rest:
                        pid, eid = rest.split("/bible/environments/", 1)
                        pid = pid.strip("/")
                        eid = eid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        film = project.load_effective_film(backend.projects_root, pid)
                        env, impacted = update_environment_profile(bible_obj, eid, body, film=film)
                        save_bible(pdir, bible_obj)
                        return self._send(
                            {
                                "project_id": pid,
                                "environment": env.to_dict(),
                                "impacted_shots": impacted,
                                "bible": bible_obj.to_dict(),
                            }
                        )
                    if "/bible/props/" in rest:
                        pid, prid = rest.split("/bible/props/", 1)
                        pid = pid.strip("/")
                        prid = prid.strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        bible_obj = load_bible(pdir, project_id=pid)
                        if bible_obj is None:
                            raise ValueError("Project Bible not found.")
                        prop = update_prop_profile(bible_obj, prid, body)
                        save_bible(pdir, bible_obj)
                        return self._send({"project_id": pid, "prop": prop.to_dict(), "bible": bible_obj.to_dict()})
                    if rest.endswith("/cast"):
                        pid = rest[: -len("/cast")].strip("/")
                        pdir = project.resolve_project_dir(backend.projects_root, pid)
                        reg = project.get_project_asset_registry(backend.projects_root)
                        char_ov: dict[str, Any] = {}
                        for ch in body.get("characters", []):
                            refs = list(ch.get("reference_asset_ids") or [])
                            for aid in refs:
                                reg.get_asset(aid)
                            char_ov[ch["id"]] = {
                                "name": ch.get("name", ch["id"]),
                                "description": ch.get("description", ""),
                                "reference_asset_ids": refs,
                            }
                        scene_ov = {
                            sc["id"]: {"name": sc.get("name", sc["id"]), "description": sc.get("description", "")}
                            for sc in body.get("scenes", [])
                        }
                        meta = project.get_project_meta(backend.projects_root, pid)
                        meta["cast_overrides"] = {
                            "characters": char_ov,
                            "scenes": scene_ov,
                            "confirmed": bool(body.get("confirmed", False)),
                        }
                        meta["updated_at"] = project._utc_now()
                        project._write_meta(pdir, meta)
                        return self._send({"project_id": pid, "saved": True, "confirmed": meta["cast_overrides"]["confirmed"]})
                return self._send({"error": "Not found"}, 404)
            except project.RevisionConflictError as exc:
                return self._send({"error": str(exc)}, 409)
            except (project.ProjectError, FilmFormatError, JobError, ValueError, KeyError) as exc:
                return self._send({"error": str(exc)}, 400)

        def do_PATCH(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                if path.startswith("/api/") and not self._is_authorized(parsed.query):
                    return self._send({"error": "Unauthorized", "code": "UNAUTHORIZED"}, 401)
                body = self._read_json()
                if path.startswith("/api/projects/"):
                    rest = path[len("/api/projects/") :]
                    if "/director/plan/shots/" in rest:
                        pid, sid = rest.split("/director/plan/shots/", 1)
                        pid, sid = pid.strip("/"), sid.strip("/")
                        plan_doc = project.get_production_plan(backend.projects_root, pid)
                        if not plan_doc:
                            raise project.ProjectError(f"ProductionPlan for '{pid}' not found.")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        target_shot = None
                        target_scene = None
                        for sc in film.get("scenes", []):
                            for sh in sc.get("shots", []):
                                if sh["id"] == sid:
                                    target_shot = sh
                                    target_scene = sc["id"]
                        if target_shot is None:
                            raise FilmFormatError(f"Shot '{sid}' not found.")
                        updated_dec = asdict(
                            evaluate_shot(
                                target_scene,
                                target_shot,
                                user_override=body.get("user_override"),
                            )
                        )
                        if "confirmed" in body:
                            updated_dec["confirmed"] = bool(body["confirmed"])
                        plan_doc["decisions"] = [
                            updated_dec if d["shot_id"] == sid else d for d in plan_doc.get("decisions", [])
                        ]
                        saved_plan = project.save_production_plan(backend.projects_root, pid, plan_doc)
                        return self._send({"project_id": pid, "decision": updated_dec, "plan": saved_plan})
                    if "/shots/" in rest:
                        pid, sid = rest.split("/shots/", 1)
                        pid, sid = pid.strip("/"), sid.strip("/")
                        doc = mcp_server.get_film(pid)
                        film = doc["film"]
                        found = False
                        for sc in film.get("scenes", []):
                            for sh in sc.get("shots", []):
                                if sh["id"] == sid:
                                    for k in ("description", "production_status", "production_mode", "actors", "story_beat", "camera"):
                                        if k in body:
                                            sh[k] = body[k]
                                    found = True
                        if not found:
                            raise FilmFormatError(f"Shot '{sid}' not found.")
                        saved = project.save_film(backend.projects_root, pid, film, expected_revision=body.get("expected_revision"))
                        return self._send({"project_id": pid, "shot_id": sid, "revision": saved["revision"]})
                    pid = rest.strip("/")
                    if pid:
                        return self._send(
                            project.update_project_meta(
                                backend.projects_root,
                                pid,
                                title=body.get("title"),
                                description=body.get("description"),
                                expected_revision=body.get("expected_revision"),
                            )
                        )
                return self._send({"error": "Not found"}, 404)
            except project.RevisionConflictError as exc:
                return self._send({"error": str(exc)}, 409)
            except (project.ProjectError, FilmFormatError, JobError, ValueError, KeyError) as exc:
                return self._send({"error": str(exc)}, 400)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                if path.startswith("/api/") and not self._is_authorized(parsed.query):
                    return self._send({"error": "Unauthorized", "code": "UNAUTHORIZED"}, 401)
                if path.startswith("/api/projects/"):
                    pid = path[len("/api/projects/") :].strip("/")
                    if pid and "/" not in pid:
                        return self._send(project.delete_project(backend.projects_root, pid))
                return self._send({"error": "Not found"}, 404)
            except project.ProjectError as exc:
                return self._send({"error": str(exc)}, 400)

    return Handler


def create_server(
    projects_root: str | Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    auth_token: str | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer for the 3D Cel Studio Web UI."""
    backend = StudioBackend(projects_root, auth_token=auth_token)
    return ThreadingHTTPServer((host, port), make_handler(backend))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AVFS Local Core HTTP Server")
    parser.add_argument("--projects-root", default=os.environ.get("AVFS_PROJECTS") or "projects")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("AVFS_PORT") or 8765))
    parser.add_argument("--auth-token", default=os.environ.get("AVFS_AUTH_TOKEN") or None)
    args = parser.parse_args(argv)

    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("AVFS Local Core only allows loopback binding (127.0.0.1 / localhost).")

    srv = create_server(args.projects_root, host=args.host, port=args.port, auth_token=args.auth_token)
    actual_port = srv.server_address[1]
    print(json.dumps({"status": "listening", "host": args.host, "port": actual_port}), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
