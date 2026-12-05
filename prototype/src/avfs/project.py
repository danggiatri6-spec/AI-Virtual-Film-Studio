"""Series, episode, and standalone project management adapted from Cel Studio (celstudio/v2/project.py).

Original pattern: MIT License, Copyright (c) 2026 Cel Studio contributors.
Uses `avfs-film` v1 as the sole film runtime format with series asset inheritance and
optimistic concurrency control (`revision`).
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import re
import shutil
from pathlib import Path
from typing import Any

from .assets import UnifiedAssetRegistry
from .film import FilmFormatError, validate_film

_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")


class ProjectError(ValueError):
    """Raised on invalid project IDs, missing projects, or sandbox violations."""


class RevisionConflictError(ProjectError):
    """Raised when `expected_revision` does not match the stored project revision."""


def validate_identifier(name: str, label: str = "identifier") -> str:
    if not isinstance(name, str) or not _ID_RE.fullmatch(name):
        raise ProjectError(
            f"Invalid {label} '{name}': must match ^[a-zA-Z0-9][a-zA-Z0-9_-]{{0,63}}$."
        )
    return name


def parse_project_id(project_id: str) -> tuple[str | None, str]:
    """Parse '<film>' or '<series>/<episode>' (or '<series>/episodes/<episode>')."""
    if not isinstance(project_id, str) or not project_id.strip():
        raise ProjectError("project_id must be a non-empty string.")
    if ".." in project_id or "\\" in project_id or project_id.startswith("/"):
        raise ProjectError(f"Unsafe project_id '{project_id}'.")
    parts = [p for p in project_id.strip("/").split("/") if p]
    if len(parts) == 1:
        return None, validate_identifier(parts[0], "project_id")
    if len(parts) == 2:
        return validate_identifier(parts[0], "series_id"), validate_identifier(parts[1], "episode_id")
    if len(parts) == 3 and parts[1] == "episodes":
        return validate_identifier(parts[0], "series_id"), validate_identifier(parts[2], "episode_id")
    raise ProjectError(f"Invalid project_id format '{project_id}'.")


def resolve_project_dir(projects_root: str | Path, project_id: str) -> Path:
    """Resolve and sandbox-check a project directory under projects_root."""
    root = Path(projects_root).resolve()
    series_id, item_id = parse_project_id(project_id)
    target = (root / series_id / "episodes" / item_id) if series_id else (root / item_id)
    resolved = target.resolve()
    if root not in resolved.parents:
        raise ProjectError(f"Path '{resolved}' escapes projects root '{root}'.")
    return resolved


def _default_film(title: str = "Untitled Film", fps: int = 24) -> dict[str, Any]:
    return {
        "format": "avfs-film",
        "version": 1,
        "title": title,
        "fps": fps,
        "revision": 1,
        "scenes": [
            {
                "id": "living_room_01",
                "duration": 4.0,
                "set": {"asset": "sets.modern_living_room", "units": "meters", "origin": "room_center"},
                "props": [],
                "actors": [],
                "shots": [
                    {
                        "id": "shot-01-establishing",
                        "start": 0.0,
                        "end": 4.0,
                        "camera": {"position": [0.0, 2.0, -4.0], "target": [0.0, 1.0, 0.0], "lens_mm": 35.0},
                    }
                ],
            }
        ],
    }


def create_series(
    projects_root: str | Path,
    series_id: str,
    title: str = "",
    *,
    fps: int = 24,
    library: dict[str, Any] | None = None,
) -> Path:
    """Create a series directory with shared library and revision=1."""
    sid = validate_identifier(series_id, "series_id")
    root = Path(projects_root).resolve()
    sdir = (root / sid).resolve()
    if root not in sdir.parents:
        raise ProjectError("Series path escapes projects root.")
    if sdir.exists():
        raise ProjectError(f"Series '{sid}' already exists.")
    (sdir / "episodes").mkdir(parents=True, exist_ok=True)
    series_doc = {
        "series_id": sid,
        "title": title or sid,
        "fps": fps,
        "revision": 1,
        "library": copy.deepcopy(library) if library is not None else {
            "action_clips": {},
            "actors": {},
            "props": {},
            "sets": {},
        },
    }
    (sdir / "series.json").write_text(json.dumps(series_doc, indent=2), encoding="utf-8")
    return sdir


def create_episode(
    projects_root: str | Path,
    series_id: str,
    episode_id: str,
    title: str = "",
    *,
    film: dict[str, Any] | None = None,
) -> Path:
    """Create an episode inside an existing series, inheriting series defaults."""
    sid = validate_identifier(series_id, "series_id")
    eid = validate_identifier(episode_id, "episode_id")
    root = Path(projects_root).resolve()
    sfile = root / sid / "series.json"
    if not sfile.is_file():
        raise ProjectError(f"Series '{sid}' does not exist.")
    series_doc = json.loads(sfile.read_text(encoding="utf-8"))

    edir = (root / sid / "episodes" / eid).resolve()
    if edir.exists():
        raise ProjectError(f"Episode '{sid}/{eid}' already exists.")
    edir.mkdir(parents=True, exist_ok=True)

    ep_film = copy.deepcopy(film) if film is not None else _default_film(title or f"{sid} - {eid}", fps=int(series_doc.get("fps", 24)))
    ep_film["revision"] = 1
    validate_film(ep_film)
    (edir / "film.json").write_text(json.dumps(ep_film, indent=2), encoding="utf-8")
    return edir


def create_project(
    projects_root: str | Path,
    project_id: str,
    title: str = "",
    *,
    fps: int = 24,
    film: dict[str, Any] | None = None,
) -> Path:
    """Create a standalone film project or '<series>/<episode>'."""
    series_id, item_id = parse_project_id(project_id)
    if series_id is not None:
        return create_episode(projects_root, series_id, item_id, title=title, film=film)
    pdir = resolve_project_dir(projects_root, item_id)
    if pdir.exists():
        raise ProjectError(f"Project '{item_id}' already exists.")
    pdir.mkdir(parents=True, exist_ok=True)
    doc = copy.deepcopy(film) if film is not None else _default_film(title or item_id, fps=fps)
    doc["revision"] = 1
    validate_film(doc)
    (pdir / "film.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return pdir


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _read_meta(pdir: Path) -> dict[str, Any]:
    mfile = pdir / "project_meta.json"
    if mfile.is_file():
        return json.loads(mfile.read_text(encoding="utf-8"))
    return {}


def _write_meta(pdir: Path, meta: dict[str, Any]) -> dict[str, Any]:
    mfile = pdir / "project_meta.json"
    mfile.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def list_projects(projects_root: str | Path, *, query: str | None = None) -> list[dict[str, Any]]:
    """List standalone films and series under projects_root."""
    root = Path(projects_root).resolve()
    if not root.exists():
        return []
    q = (query or "").strip().lower()
    out: list[dict[str, Any]] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        meta = _read_meta(entry)
        if (entry / "series.json").is_file():
            sdoc = json.loads((entry / "series.json").read_text(encoding="utf-8"))
            eps = list_episodes(root, entry.name)
            updated = meta.get("updated_at") or datetime.fromtimestamp(
                (entry / "series.json").stat().st_mtime, tz=timezone.utc
            ).replace(microsecond=0).isoformat()
            item = {
                "id": entry.name,
                "kind": "series",
                "title": sdoc.get("title", entry.name),
                "description": meta.get("description", ""),
                "revision": sdoc.get("revision", 1),
                "episode_count": len(eps),
                "updated_at": updated,
            }
        elif (entry / "film.json").is_file():
            fdoc = json.loads((entry / "film.json").read_text(encoding="utf-8"))
            updated = meta.get("updated_at") or datetime.fromtimestamp(
                (entry / "film.json").stat().st_mtime, tz=timezone.utc
            ).replace(microsecond=0).isoformat()
            item = {
                "id": entry.name,
                "kind": "film",
                "title": fdoc.get("title", entry.name),
                "description": meta.get("description", ""),
                "revision": fdoc.get("revision", 1),
                "scenes": len(fdoc.get("scenes", [])),
                "updated_at": updated,
            }
        else:
            continue
        if q and q not in item["id"].lower() and q not in item["title"].lower() and q not in item["description"].lower():
            continue
        out.append(item)
    return out


def list_episodes(projects_root: str | Path, series_id: str) -> list[dict[str, Any]]:
    """List episodes inside a series."""
    sid = validate_identifier(series_id, "series_id")
    root = Path(projects_root).resolve()
    sdir = (root / sid).resolve()
    if not (sdir / "series.json").is_file():
        raise ProjectError(f"Series '{sid}' not found.")
    ep_root = sdir / "episodes"
    if not ep_root.exists():
        return []
    out: list[dict[str, Any]] = []
    for entry in sorted(ep_root.iterdir(), key=lambda p: p.name):
        ffile = entry / "film.json"
        if entry.is_dir() and ffile.is_file():
            fdoc = json.loads(ffile.read_text(encoding="utf-8"))
            out.append(
                {
                    "project_id": f"{sid}/{entry.name}",
                    "episode_id": entry.name,
                    "title": fdoc.get("title", entry.name),
                    "revision": fdoc.get("revision", 1),
                    "shots": sum(len(sc.get("shots", [])) for sc in fdoc.get("scenes", [])),
                }
            )
    return out


def _series_for_episode(projects_root: str | Path, project_id: str) -> dict[str, Any] | None:
    series_id, _ = parse_project_id(project_id)
    if series_id is None:
        return None
    sfile = Path(projects_root).resolve() / series_id / "series.json"
    if not sfile.is_file():
        raise ProjectError(f"Series '{series_id}' not found.")
    return json.loads(sfile.read_text(encoding="utf-8"))


def load_effective_film(projects_root: str | Path, project_id: str) -> dict[str, Any]:
    """Load an episode or standalone film, merging shared series library without mutating it."""
    pdir = resolve_project_dir(projects_root, project_id)
    ffile = pdir / "film.json"
    if not ffile.is_file():
        raise ProjectError(f"Project '{project_id}' not found.")
    film = json.loads(ffile.read_text(encoding="utf-8"))

    series_doc = _series_for_episode(projects_root, project_id)
    if series_doc is not None:
        lib = series_doc.get("library", {})
        shared_clips = copy.deepcopy(lib.get("action_clips", {}))
        local_clips = copy.deepcopy(film.get("action_clips", {}))
        merged_clips = {**shared_clips, **local_clips}
        if merged_clips:
            film["action_clips"] = merged_clips

        # Inherit shared references without mutating series.json
        shared_refs = copy.deepcopy(lib.get("references", {}))
        if isinstance(shared_refs, dict) and shared_refs:
            local_refs = copy.deepcopy(film.get("references", {}))
            if isinstance(local_refs, dict):
                film["references"] = {**shared_refs, **local_refs}

        # Inherit shared actors, props, and sets into scenes (episode local overrides win)
        shared_actors = lib.get("actors", {})
        shared_props = lib.get("props", {})
        shared_sets = lib.get("sets", {})
        for scene in film.get("scenes", []):
            if "set" not in scene and scene.get("id") in shared_sets:
                scene["set"] = copy.deepcopy(shared_sets[scene["id"]])
            if isinstance(shared_props, dict) and shared_props:
                existing_prop_ids = {p.get("id") for p in scene.get("props", [])}
                for pid, pdef in shared_props.items():
                    if pid not in existing_prop_ids and isinstance(pdef, dict):
                        scene.setdefault("props", []).append(copy.deepcopy({"id": pid, **pdef}))
            for actor in scene.get("actors", []):
                aid = actor.get("id")
                if "asset" not in actor and aid in shared_actors and "asset" in shared_actors[aid]:
                    actor["asset"] = copy.deepcopy(shared_actors[aid]["asset"])
                if "display_name" not in actor and aid in shared_actors and "display_name" in shared_actors[aid]:
                    actor["display_name"] = copy.deepcopy(shared_actors[aid]["display_name"])
                if "reference_set_id" not in actor and aid in shared_actors and "reference_set_id" in shared_actors[aid]:
                    actor["reference_set_id"] = copy.deepcopy(shared_actors[aid]["reference_set_id"])

    validate_film(film)
    return film


def get_project_asset_registry(projects_root: str | Path) -> UnifiedAssetRegistry:
    """Return the shared UnifiedAssetRegistry rooted at projects_root."""
    return UnifiedAssetRegistry(projects_root)


def save_film(
    projects_root: str | Path,
    project_id: str,
    film: dict[str, Any],
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Validate and save film.json with optimistic concurrency control (`expected_revision`)."""
    pdir = resolve_project_dir(projects_root, project_id)
    ffile = pdir / "film.json"
    if not ffile.is_file():
        raise ProjectError(f"Project '{project_id}' not found.")

    current = json.loads(ffile.read_text(encoding="utf-8"))
    current_rev = int(current.get("revision", 1))
    if expected_revision is not None and expected_revision != current_rev:
        raise RevisionConflictError(
            f"Revision conflict for '{project_id}': expected {expected_revision}, found {current_rev}."
        )

    to_save = copy.deepcopy(film)
    validate_film(to_save)
    new_rev = current_rev + 1
    to_save["revision"] = new_rev
    ffile.write_text(json.dumps(to_save, indent=2), encoding="utf-8")
    meta = _read_meta(pdir)
    meta["updated_at"] = _utc_now()
    _write_meta(pdir, meta)
    return to_save


def get_project_meta(projects_root: str | Path, project_id: str) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    return _read_meta(pdir)


def update_project_meta(
    projects_root: str | Path,
    project_id: str,
    *,
    title: str | None = None,
    description: str | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    ffile = pdir / "film.json"
    if not ffile.is_file():
        raise ProjectError(f"Project '{project_id}' not found.")
    fdoc = json.loads(ffile.read_text(encoding="utf-8"))
    if title is not None and title.strip() and title.strip() != fdoc.get("title"):
        fdoc["title"] = title.strip()
        fdoc = save_film(projects_root, project_id, fdoc, expected_revision=expected_revision)
    elif expected_revision is not None and int(fdoc.get("revision", 1)) != expected_revision:
        raise RevisionConflictError(
            f"Revision conflict for '{project_id}': expected {expected_revision}, found {fdoc.get('revision', 1)}."
        )
    meta = _read_meta(pdir)
    if description is not None:
        meta["description"] = description
    meta["updated_at"] = _utc_now()
    _write_meta(pdir, meta)
    return {
        "project_id": project_id,
        "title": fdoc.get("title", project_id),
        "description": meta.get("description", ""),
        "revision": int(fdoc.get("revision", 1)),
        "updated_at": meta["updated_at"],
    }


def delete_project(projects_root: str | Path, project_id: str) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.exists():
        raise ProjectError(f"Project '{project_id}' not found.")
    from .global_assets import GlobalAssetLibrary

    shutil.rmtree(pdir)
    # Only detach project reference rows; never delete permanent global assets
    GlobalAssetLibrary(projects_root).detach_project(project_id)
    return {"deleted": True, "project_id": project_id}


def get_script(projects_root: str | Path, project_id: str) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    sfile = pdir / "script.txt"
    meta = _read_meta(pdir)
    ffile = pdir / "film.json"
    rev = int(json.loads(ffile.read_text(encoding="utf-8")).get("revision", 1)) if ffile.is_file() else 1
    return {
        "project_id": project_id,
        "script": sfile.read_text(encoding="utf-8") if sfile.is_file() else "",
        "updated_at": meta.get("script_updated_at"),
        "revision": rev,
    }


def save_script(
    projects_root: str | Path,
    project_id: str,
    script_text: str,
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    ffile = pdir / "film.json"
    if not ffile.is_file():
        raise ProjectError(f"Project '{project_id}' not found.")
    fdoc = json.loads(ffile.read_text(encoding="utf-8"))
    current_rev = int(fdoc.get("revision", 1))
    if expected_revision is not None and expected_revision != current_rev:
        raise RevisionConflictError(
            f"Revision conflict for '{project_id}': expected {expected_revision}, found {current_rev}."
        )
    (pdir / "script.txt").write_text(script_text, encoding="utf-8")
    now = _utc_now()
    meta = _read_meta(pdir)
    meta["script_updated_at"] = now
    meta["updated_at"] = now
    _write_meta(pdir, meta)
    return {
        "project_id": project_id,
        "script": script_text,
        "updated_at": now,
        "revision": current_rev,
    }


def get_analysis(projects_root: str | Path, project_id: str) -> dict[str, Any] | None:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    afile = pdir / "analysis.json"
    if not afile.is_file():
        return None
    return json.loads(afile.read_text(encoding="utf-8"))


def save_analysis(projects_root: str | Path, project_id: str, analysis_doc: dict[str, Any]) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    doc = copy.deepcopy(analysis_doc)
    doc["updated_at"] = _utc_now()
    (pdir / "analysis.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    meta = _read_meta(pdir)
    meta["updated_at"] = doc["updated_at"]
    _write_meta(pdir, meta)
    return doc


def get_production_plan(projects_root: str | Path, project_id: str) -> dict[str, Any] | None:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    pfile = pdir / "production_plan.json"
    if not pfile.is_file():
        return None
    return json.loads(pfile.read_text(encoding="utf-8"))


def save_production_plan(projects_root: str | Path, project_id: str, plan_doc: dict[str, Any]) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    doc = copy.deepcopy(plan_doc)
    doc["updated_at"] = _utc_now()
    (pdir / "production_plan.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    meta = _read_meta(pdir)
    meta["updated_at"] = doc["updated_at"]
    _write_meta(pdir, meta)
    return doc


def get_generation_attempts(projects_root: str | Path, project_id: str) -> list[dict[str, Any]]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    gfile = pdir / "generation_attempts.json"
    if not gfile.is_file():
        return []
    return json.loads(gfile.read_text(encoding="utf-8"))


def record_generation_attempt(
    projects_root: str | Path,
    project_id: str,
    attempt: dict[str, Any],
) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    attempts = get_generation_attempts(projects_root, project_id)
    item = copy.deepcopy(attempt)
    item.setdefault("created_at", _utc_now())
    attempts.append(item)
    (pdir / "generation_attempts.json").write_text(
        json.dumps(attempts, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return item


def get_keyframe_plan(projects_root: str | Path, project_id: str, shot_id: str) -> dict[str, Any] | None:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    sid = validate_identifier(shot_id, "shot_id")
    kfile = pdir / "keyframe_plans" / f"{sid}.json"
    if not kfile.is_file():
        return None
    return json.loads(kfile.read_text(encoding="utf-8"))


def save_keyframe_plan(
    projects_root: str | Path,
    project_id: str,
    shot_id: str,
    plan_doc: dict[str, Any],
) -> dict[str, Any]:
    pdir = resolve_project_dir(projects_root, project_id)
    if not pdir.is_dir():
        raise ProjectError(f"Project '{project_id}' not found.")
    sid = validate_identifier(shot_id, "shot_id")
    kdir = pdir / "keyframe_plans"
    kdir.mkdir(parents=True, exist_ok=True)
    doc = copy.deepcopy(plan_doc)
    doc["updated_at"] = _utc_now()
    (kdir / f"{sid}.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    meta = _read_meta(pdir)
    meta["updated_at"] = doc["updated_at"]
    _write_meta(pdir, meta)
    return doc
