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
from .continuity import check_continuity
from .film import FilmFormatError
from .job_workers import register_default_executors
from .jobs import Job, JobError, JobManager
from .media_registry import MediaAssetRegistry, MediaRegistryError
from .render.blender import find_blender
from .video_gen import MockVideoGenerationProvider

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
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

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
                if path == "/api/projects":
                    return self._send(mcp_server.list_projects())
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
                        scenes = film.get("scenes", [])
                        shots = [sh for sc in scenes for sh in sc.get("shots", [])]
                        return self._send(
                            {
                                "project_id": pid,
                                "revision": doc["revision"],
                                "title": film.get("title", pid),
                                "fps": film.get("fps", 24),
                                "duration": sum(float(sc.get("duration", 0.0)) for sc in scenes),
                                "scene_count": len(scenes),
                                "shot_count": len(shots),
                                "actor_count": len(film.get("actors", [])),
                                "film": film,
                            }
                        )
                return self._send({"error": "Not found"}, 404)
            except (project.ProjectError, MediaRegistryError, FilmFormatError, ValueError) as exc:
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
                        return self._send(
                            mcp_server.import_screenplay(
                                pid,
                                body["script"],
                                expected_revision=body.get("expected_revision"),
                            )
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
