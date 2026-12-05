"""MCP server for 3D Cel Studio (AVFS), adapted from Cel Studio (celstudio/mcp_server.py).

Original pattern: MIT License, Copyright (c) 2026 Cel Studio contributors.
Wraps `avfs.project`, `avfs.planner`, `avfs.timeline`, `avfs.director`, `avfs.incremental`,
and `avfs.render` with strict project-root path sandboxing and optimistic revision locking.
"""
from __future__ import annotations

from dataclasses import asdict
import copy
import os
import struct
import zlib
from pathlib import Path
from typing import Any

from . import project
from .assets import UnifiedAssetRegistry
from .film import FilmFormatError, validate_film as _validate_film
from .incremental import render_incremental_shots
from .job_workers import register_default_executors
from .jobs import JobManager
from .planner import plan_screenplay
from .render import render_scene
from .render.blender import find_blender, render_with_blender
from .render.software import render_with_software
from .scene_registry import SCENE_REGISTRY, get_scene_definition
from .timeline import evaluate_scene

_state: dict[str, Any] = {"projects_root": None, "job_managers": {}}


def configure(projects_root: str | Path | None = None) -> Path:
    """Configure the sandboxed projects root directory."""
    root = Path(projects_root or os.environ.get("AVFS_PROJECTS") or Path.cwd() / "projects").expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    _state["projects_root"] = root
    return root


def _root() -> Path:
    if _state["projects_root"] is None:
        return configure()
    return _state["projects_root"]


def list_projects() -> dict[str, Any]:
    """List standalone films and series under the sandboxed projects root."""
    root = _root()
    return {"projects_root": str(root), "projects": project.list_projects(root)}


def create_project(
    project_id: str,
    title: str = "",
    *,
    kind: str = "film",
    fps: int = 24,
) -> dict[str, Any]:
    """Create a series (`kind='series'`), episode (`<series>/<ep>`), or standalone film."""
    root = _root()
    if kind == "series":
        pdir = project.create_series(root, project_id, title=title, fps=fps)
        return {"kind": "series", "series_id": project_id, "path": str(pdir)}
    pdir = project.create_project(root, project_id, title=title, fps=fps)
    return {"kind": "episode" if "/" in project_id else "film", "project_id": project_id, "path": str(pdir)}


def list_episodes(series_id: str) -> list[dict[str, Any]]:
    """List episodes inside a series."""
    return project.list_episodes(_root(), series_id)


def get_film(project_id: str) -> dict[str, Any]:
    """Load the effective avfs-film v1 document (with series inheritance) and revision."""
    film = project.load_effective_film(_root(), project_id)
    return {"project_id": project_id, "revision": film.get("revision", 1), "film": film}


def update_film(
    project_id: str,
    film: dict[str, Any],
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Validate and save an updated film document with optimistic revision checking."""
    saved = project.save_film(_root(), project_id, film, expected_revision=expected_revision)
    return {"project_id": project_id, "revision": saved["revision"], "film": saved}


def validate_film_doc(film: dict[str, Any]) -> dict[str, Any]:
    """Validate an avfs-film v1 document without saving."""
    _validate_film(film)
    return {"valid": True, "title": film.get("title", "Untitled"), "scenes": len(film["scenes"])}


def import_screenplay(
    project_id: str,
    screenplay_text: str,
    *,
    title: str = "",
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Compile natural-language screenplay text via StoryBeat -> PerformanceEvent -> Film JSON and save."""
    current = project.load_effective_film(_root(), project_id)
    planned = plan_screenplay(screenplay_text, title=title or current.get("title", project_id), fps=int(current.get("fps", 24)))
    saved = project.save_film(_root(), project_id, planned, expected_revision=expected_revision)
    return {
        "project_id": project_id,
        "revision": saved["revision"],
        "shots": len(saved["scenes"][0].get("shots", [])),
        "duration": saved["scenes"][0]["duration"],
    }


def inspect_scene(
    project_id: str,
    *,
    scene_id: str | None = None,
    time_seconds: float = 0.0,
) -> dict[str, Any]:
    """Inspect evaluated scene state, registered props, actors, and shots at time_seconds."""
    film = project.load_effective_film(_root(), project_id)
    scenes = film["scenes"]
    if scene_id is not None:
        scenes = [s for s in scenes if s["id"] == scene_id]
        if not scenes:
            raise FilmFormatError(f"Scene '{scene_id}' not found.")
    scene = scenes[0]
    evaluated = evaluate_scene(scene, time_seconds, action_clips=film.get("action_clips"))
    reg_info = get_scene_definition(scene["id"]).objects if scene["id"] in SCENE_REGISTRY else {}
    return {
        "project_id": project_id,
        "scene_id": scene["id"],
        "duration": scene["duration"],
        "registered_objects": list(reg_info.keys()),
        "shots": [s["id"] for s in scene.get("shots", [])],
        "evaluated": evaluated,
    }


def render_preview(
    project_id: str,
    *,
    backend: str = "auto",
    keyframes_only: bool = True,
) -> dict[str, Any]:
    """Render a low-cost preview (480x270, representative keyframes or 3 FPS)."""
    pdir = project.resolve_project_dir(_root(), project_id)
    film = project.load_effective_film(_root(), project_id)
    out = pdir / "renders" / "preview"
    return render_scene(film, out, backend=backend, mode="preview", keyframes_only=keyframes_only)


def render_frame(
    project_id: str,
    *,
    time_seconds: float = 0.0,
    scene_id: str | None = None,
    backend: str = "auto",
    width: int = 480,
    height: int = 270,
) -> dict[str, Any]:
    """Render a single frame at `time_seconds`."""
    pdir = project.resolve_project_dir(_root(), project_id)
    film = project.load_effective_film(_root(), project_id)
    out = pdir / "renders" / "frames"
    use_blender = backend == "blender" or (backend == "auto" and find_blender() is not None)
    if use_blender:
        return render_with_blender(film, out, scene_id=scene_id, width=width, height=height, timestamps=[time_seconds])
    return render_with_software(film, out, scene_id=scene_id, width=width, height=height, timestamps=[time_seconds])


def _read_png_rgb(path: Path) -> tuple[int, int, bytearray]:
    """Minimal pure-Python reader for 8-bit RGB PNGs written by AVFS/Blender."""
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"Not a PNG file: {path}")
    pos = 8
    width = height = 0
    color_type = 2
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, _, color_type = struct.unpack(">IIBB", chunk[:10])
        elif tag == b"IDAT":
            idat.extend(chunk)
        elif tag == b"IEND":
            break
    raw = zlib.decompress(bytes(idat))
    bpp = 4 if color_type == 6 else 3
    stride = width * bpp
    rgb = bytearray(width * height * 3)
    prev = bytearray(stride)
    idx = 0
    for y in range(height):
        ftype = raw[idx]
        idx += 1
        row = bytearray(raw[idx : idx + stride])
        idx += stride
        if ftype == 1:
            for x in range(bpp, stride):
                row[x] = (row[x] + row[x - bpp]) & 0xFF
        elif ftype == 2:
            for x in range(stride):
                row[x] = (row[x] + prev[x]) & 0xFF
        elif ftype == 3:
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                row[x] = (row[x] + ((left + prev[x]) >> 1)) & 0xFF
        elif ftype == 4:
            for x in range(stride):
                a = row[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[x] = (row[x] + pr) & 0xFF
        prev = row
        out_row = y * width * 3
        if bpp == 3:
            rgb[out_row : out_row + width * 3] = row
        else:
            for x in range(width):
                rgb[out_row + x * 3 : out_row + x * 3 + 3] = row[x * 4 : x * 4 + 3]
    return width, height, rgb


def render_contact_sheet(
    project_id: str,
    *,
    backend: str = "auto",
    width: int = 320,
    height: int = 180,
    columns: int = 4,
) -> dict[str, Any]:
    """Render 1 representative frame per shot and stitch into a deterministic PNG contact sheet."""
    from .render.software import write_png

    pdir = project.resolve_project_dir(_root(), project_id)
    film = project.load_effective_film(_root(), project_id)
    out = pdir / "renders" / "contact_sheet_work"
    res = render_incremental_shots(
        film,
        out,
        backend=backend,
        mode="preview",
        width=width,
        height=height,
        keyframes_only=True,
    )
    tiles: list[Path] = []
    for shot in film["scenes"][0].get("shots", []):
        s_out = res["shot_outputs"].get(shot["id"])
        if s_out and s_out["frames"]:
            tiles.append(Path(s_out["frames"][0]))
        else:
            cached = out / "shots" / shot["id"] / "frame_0000.png"
            if cached.exists():
                tiles.append(cached)

    cols = max(1, columns)
    rows = max(1, (len(tiles) + cols - 1) // cols)
    sheet_w, sheet_h = cols * width, rows * height
    canvas = bytearray(sheet_w * sheet_h * 3)
    for idx, tile_path in enumerate(tiles):
        tw, th, trgb = _read_png_rgb(tile_path)
        r_idx, c_idx = divmod(idx, cols)
        for y in range(min(th, height)):
            src_start = y * tw * 3
            dst_start = ((r_idx * height + y) * sheet_w + c_idx * width) * 3
            copy_w = min(tw, width) * 3
            canvas[dst_start : dst_start + copy_w] = trgb[src_start : src_start + copy_w]

    sheet_path = pdir / "renders" / "contact_sheet.png"
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    write_png(sheet_path, sheet_w, sheet_h, canvas)
    return {"project_id": project_id, "tiles": len(tiles), "contact_sheet": str(sheet_path)}


def update_actor_performance(
    project_id: str,
    actor_id: str,
    *,
    keyframes: list[dict[str, Any]] | None = None,
    action_tracks: list[dict[str, Any]] | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Update one actor's keyframes and/or action_tracks with optimistic revision check."""
    film = project.load_effective_film(_root(), project_id)
    updated = copy.deepcopy(film)
    found = False
    for scene in updated["scenes"]:
        for actor in scene.get("actors", []):
            if actor["id"] == actor_id:
                if keyframes is not None:
                    actor["keyframes"] = keyframes
                if action_tracks is not None:
                    actor["action_tracks"] = action_tracks
                found = True
                break
    if not found:
        raise FilmFormatError(f"Actor '{actor_id}' not found in '{project_id}'.")
    saved = project.save_film(_root(), project_id, updated, expected_revision=expected_revision)
    return {"project_id": project_id, "actor_id": actor_id, "revision": saved["revision"]}


def update_camera(
    project_id: str,
    shot_id: str,
    camera: dict[str, Any],
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Update a shot's camera configuration with optimistic revision check."""
    film = project.load_effective_film(_root(), project_id)
    updated = copy.deepcopy(film)
    found = False
    for scene in updated["scenes"]:
        for shot in scene.get("shots", []):
            if shot["id"] == shot_id:
                shot["camera"] = camera
                found = True
                break
    if not found:
        raise FilmFormatError(f"Shot '{shot_id}' not found in '{project_id}'.")
    saved = project.save_film(_root(), project_id, updated, expected_revision=expected_revision)
    return {"project_id": project_id, "shot_id": shot_id, "revision": saved["revision"]}


def render_shot(
    project_id: str,
    shot_id: str,
    *,
    mode: str = "preview",
    backend: str = "auto",
    keyframes_only: bool = False,
) -> dict[str, Any]:
    """Render a single shot (or re-render only dirty shots via incremental cache)."""
    pdir = project.resolve_project_dir(_root(), project_id)
    film = project.load_effective_film(_root(), project_id)
    out = pdir / "renders" / "incremental"
    return render_incremental_shots(
        film,
        out,
        shot_id=shot_id,
        backend=backend,
        mode=mode,
        keyframes_only=keyframes_only,
    )


def render_final_film(
    project_id: str,
    *,
    backend: str = "auto",
    width: int = 1280,
    height: int = 720,
    fps: float = 24.0,
    async_mode: bool = False,
) -> dict[str, Any]:
    """Render the full 1280x720 24fps final film via the Unified Production Job System."""
    job = _job_mgr().submit_job(
        project_id=project_id,
        job_type="blender_render",
        input_parameters={
            "backend": backend,
            "width": width,
            "height": height,
            "fps": fps,
        },
        run_async=async_mode,
    )
    if async_mode:
        return asdict(job)
    if job.status == "failed":
        msg = (job.error or {}).get("message") or f"render_final_film failed for {project_id}"
        raise RuntimeError(msg)
    raw = job.result if isinstance(job.result, dict) else (_job_mgr().get_job_result(job.job_id) or {})
    result = dict(raw.get("result") if isinstance(raw.get("result"), dict) else raw)
    result["job_id"] = job.job_id
    result["output_assets"] = list(job.output_assets)
    return result


# ---------------------------------------------------------------------------
# Unified Production Job System MCP Tools (MVP-11.6)
# ---------------------------------------------------------------------------


def _job_mgr() -> JobManager:
    root = _root()
    key = str(root)
    managers = _state.setdefault("job_managers", {})
    mgr = managers.get(key)
    if mgr is None:
        mgr = JobManager(root / ".avfs_jobs.db")
        register_default_executors(mgr, root)
        managers[key] = mgr
    return mgr


def submit_job(
    project_id: str,
    job_type: str,
    *,
    episode_id: str | None = None,
    input_revision: int | None = None,
    input_parameters: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    run_async: bool = True,
) -> dict[str, Any]:
    """Submit a background production job to the Unified Production Job System."""
    job = _job_mgr().submit_job(
        project_id=project_id,
        job_type=job_type,
        episode_id=episode_id,
        input_revision=input_revision,
        input_parameters=input_parameters,
        idempotency_key=idempotency_key,
        run_async=run_async,
    )
    return asdict(job)


def get_job(job_id: str) -> dict[str, Any]:
    """Retrieve a production job by ID."""
    return asdict(_job_mgr().get_job(job_id))


def list_jobs(
    *,
    project_id: str | None = None,
    status: str | None = None,
    job_type: str | None = None,
) -> dict[str, Any]:
    """List production jobs filtered by project_id, status, and/or job_type."""
    items = [asdict(j) for j in _job_mgr().list_jobs(project_id=project_id, status=status, job_type=job_type)]
    return {"count": len(items), "jobs": items}


def cancel_job(job_id: str) -> dict[str, Any]:
    """Cancel a queued or running production job."""
    return asdict(_job_mgr().cancel_job(job_id))


def retry_job(job_id: str, *, run_async: bool = True, force_reconcile: bool = False) -> dict[str, Any]:
    """Retry a failed or cancelled production job."""
    return asdict(_job_mgr().retry_job(job_id, run_async=run_async, force_reconcile=force_reconcile))


def get_job_history(job_id: str) -> dict[str, Any]:
    """Return execution attempt history for a production job."""
    attempts = [asdict(a) for a in _job_mgr().get_job_history(job_id)]
    return {"job_id": job_id, "attempts": attempts}


# ---------------------------------------------------------------------------
# Unified Asset Registry MCP Tools (MVP-11.5)
# ---------------------------------------------------------------------------


def _asset_reg() -> UnifiedAssetRegistry:
    return project.get_project_asset_registry(_root())


def register_asset(
    *,
    asset_type: str,
    name: str,
    asset_id: str | None = None,
    description: str = "",
    source_path: str | None = None,
    media_type: str | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    source: str = "manual",
    allow_new_version: bool = False,
) -> dict[str, Any]:
    """Register a physical or logical asset in the unified project asset registry."""
    asset, is_dup = _asset_reg().register_asset(
        asset_type=asset_type,
        name=name,
        asset_id=asset_id,
        description=description,
        source_path=source_path,
        media_type=media_type,
        metadata=metadata,
        tags=tags,
        source=source,
        allow_new_version=allow_new_version,
    )
    return {"asset": asdict(asset), "duplicate": is_dup}


def get_asset(asset_id: str, *, version: int | None = None) -> dict[str, Any]:
    """Retrieve a registered asset by ID (and optional version)."""
    return asdict(_asset_reg().get_asset(asset_id, version=version))


def list_assets(*, asset_type: str | None = None, tag: str | None = None) -> dict[str, Any]:
    """List registered assets, optionally filtered by asset_type or tag."""
    items = [asdict(a) for a in _asset_reg().list_assets(asset_type=asset_type, tag=tag)]
    return {"count": len(items), "assets": items}


def search_assets(
    query: str = "",
    *,
    asset_type: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Search registered assets by query, asset_type, and tags."""
    items = [asdict(a) for a in _asset_reg().search_assets(query, asset_type=asset_type, tags=tags)]
    return {"count": len(items), "assets": items}


def validate_asset(asset_id: str, *, version: int | None = None) -> dict[str, Any]:
    """Verify asset existence, sandbox boundaries, and SHA-256 integrity."""
    return _asset_reg().verify_asset(asset_id, version=version)


def get_asset_versions(asset_id: str) -> dict[str, Any]:
    """List all recorded versions of an asset."""
    versions = [asdict(v) for v in _asset_reg().get_asset_versions(asset_id)]
    return {"asset_id": asset_id, "versions": versions}


def build_server(projects_root: str | Path | None = None):
    """Build a FastMCP server exposing all 3D Cel Studio tools (requires `mcp>=1.9`)."""
    from mcp.server.fastmcp import FastMCP

    configure(projects_root)
    mcp = FastMCP("avfs-cel-studio")
    for fn, name in (
        (list_projects, "list_projects"),
        (create_project, "create_project"),
        (list_episodes, "list_episodes"),
        (get_film, "get_film"),
        (update_film, "update_film"),
        (validate_film_doc, "validate_film"),
        (inspect_scene, "inspect_scene"),
        (render_preview, "render_preview"),
        (render_frame, "render_frame"),
        (render_contact_sheet, "render_contact_sheet"),
        (update_actor_performance, "update_actor_performance"),
        (update_camera, "update_camera"),
        (render_shot, "render_shot"),
        (render_final_film, "render_final_film"),
        (import_screenplay, "import_screenplay"),
        (register_asset, "register_asset"),
        (get_asset, "get_asset"),
        (list_assets, "list_assets"),
        (search_assets, "search_assets"),
        (validate_asset, "validate_asset"),
        (get_asset_versions, "get_asset_versions"),
        (submit_job, "submit_job"),
        (get_job, "get_job"),
        (list_jobs, "list_jobs"),
        (cancel_job, "cancel_job"),
        (retry_job, "retry_job"),
        (get_job_history, "get_job_history"),
    ):
        mcp.tool(name=name)(fn)
    return mcp
