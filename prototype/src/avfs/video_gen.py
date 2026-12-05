"""Provider-independent asynchronous AI Video Generation Adapters & Capability Contracts."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import struct
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

from .media_registry import MediaAsset, MediaAssetRegistry

PROVIDER_CAPABILITY_KEYS: tuple[str, ...] = (
    "image_reference",
    "multiple_references",
    "character_reference",
    "first_frame",
    "last_frame",
    "video_reference",
    "negative_prompt",
    "seed",
    "duration_control",
    "resolution_control",
    "aspect_ratio",
    "reference_strength",
)

CAPABILITY_STATES: tuple[str, ...] = ("supported", "unsupported", "unknown")


class ProviderError(RuntimeError):
    """Base error for AI Video Provider failures."""


class ProviderAuthError(ProviderError):
    """Raised when provider credentials are missing or rejected (HTTP 401/403)."""


class ProviderTimeoutError(ProviderError):
    """Raised when provider submission or polling exceeds timeout."""


class ProviderRequestError(ProviderError):
    """Raised on provider HTTP/network/validation errors."""


class VideoGenerationProvider(Protocol):
    """Provider-independent interface for asynchronous AI video generation."""

    provider_name: str
    model_name: str

    def capabilities(self) -> dict[str, str]: ...

    def generate_video(
        self,
        prompt: str,
        *,
        reference_assets: list[str] | None = None,
        duration: float = 4.0,
        parameters: dict[str, Any] | None = None,
    ) -> str: ...

    def get_generation_status(self, task_id: str) -> dict[str, Any]: ...

    def retrieve_video(
        self,
        task_id: str,
        registry: MediaAssetRegistry,
        *,
        asset_id: str | None = None,
    ) -> MediaAsset: ...

    def cancel_generation(self, task_id: str) -> dict[str, Any]: ...


@dataclass
class _MockTask:
    task_id: str
    prompt: str
    reference_assets: list[str]
    duration: float
    parameters: dict[str, Any]
    status: str = "completed"
    output_asset_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def _minimal_mp4_bytes(tag: bytes = b"isom") -> bytes:
    """Create a minimal valid ISO-BMFF MP4 container header for mock/test video fixtures."""
    ftyp_body = tag + struct.pack(">I", 512) + b"isomiso2mp41"
    ftyp = struct.pack(">I", 8 + len(ftyp_body)) + b"ftyp" + ftyp_body
    free_body = b"AVFS_MOCK_VIDEO"
    free = struct.pack(">I", 8 + len(free_body)) + b"free" + free_body
    return ftyp + free


def _validate_mp4_file(path: Path) -> None:
    data = path.read_bytes()
    if len(data) < 12 or data[4:8] != b"ftyp":
        raise ProviderRequestError(f"Downloaded file '{path.name}' is not a valid MP4 container.")


class MockVideoGenerationProvider:
    """Deterministic zero-credential mock video generation provider for testing and offline prototyping."""

    provider_name = "mock-video-provider"
    model_name = "mock-gen-v1"

    def __init__(self, work_dir: str | Path) -> None:
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self._tasks: dict[str, _MockTask] = {}

    def capabilities(self) -> dict[str, str]:
        return {
            "image_reference": "supported",
            "multiple_references": "unsupported",
            "character_reference": "unknown",
            "first_frame": "supported",
            "last_frame": "unsupported",
            "video_reference": "unsupported",
            "negative_prompt": "unsupported",
            "seed": "supported",
            "duration_control": "supported",
            "resolution_control": "supported",
            "aspect_ratio": "supported",
            "reference_strength": "unknown",
        }

    def generate_video(
        self,
        prompt: str,
        *,
        reference_assets: list[str] | None = None,
        duration: float = 4.0,
        parameters: dict[str, Any] | None = None,
    ) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        tid = f"task-{uuid.uuid4().hex[:10]}"
        self._tasks[tid] = _MockTask(
            task_id=tid,
            prompt=prompt,
            reference_assets=list(reference_assets or []),
            duration=float(duration),
            parameters=dict(parameters or {}),
            status="completed",
        )
        return tid

    def get_generation_status(self, task_id: str) -> dict[str, Any]:
        if task_id not in self._tasks:
            raise KeyError(f"Unknown generation task_id '{task_id}'.")
        t = self._tasks[task_id]
        return {
            "task_id": t.task_id,
            "provider": self.provider_name,
            "model": self.model_name,
            "status": t.status,
            "progress": 1.0 if t.status == "completed" else 0.0,
            "duration": t.duration,
            "output_asset_id": t.output_asset_id,
        }

    def retrieve_video(
        self,
        task_id: str,
        registry: MediaAssetRegistry,
        *,
        asset_id: str | None = None,
    ) -> MediaAsset:
        if task_id not in self._tasks:
            raise KeyError(f"Unknown generation task_id '{task_id}'.")
        t = self._tasks[task_id]
        if t.status == "cancelled":
            raise RuntimeError(f"Task '{task_id}' was cancelled.")

        tmp_mp4 = self.work_dir / f"{task_id}.mp4"
        payload = _minimal_mp4_bytes() + t.prompt.encode("utf-8")
        tmp_mp4.write_bytes(payload)

        res = t.parameters.get("resolution", [1280, 720])
        fps = float(t.parameters.get("fps", 24.0))
        asset, _ = registry.import_media(
            tmp_mp4,
            asset_id=asset_id,
            source_type="generated",
            duration=t.duration,
            resolution=res,
            frame_rate=fps,
            metadata={
                "provider": self.provider_name,
                "model": self.model_name,
                "prompt": t.prompt,
                "reference_assets": t.reference_assets,
                "task_id": task_id,
                "parameters": t.parameters,
            },
        )
        t.output_asset_id = asset.asset_id
        return asset

    def cancel_generation(self, task_id: str) -> dict[str, Any]:
        if task_id not in self._tasks:
            raise KeyError(f"Unknown generation task_id '{task_id}'.")
        t = self._tasks[task_id]
        t.status = "cancelled"
        return {"task_id": task_id, "status": "cancelled"}


class RunwayVideoGenerationProvider:
    """Real Runway REST API adapter (`gen4_turbo`) using stdlib urllib; secrets never persisted."""

    provider_name = "runway"
    model_name = "gen4_turbo"
    DEFAULT_BASE_URL = "https://api.dev.runwayml.com/v1"
    API_VERSION = "2024-11-06"

    def __init__(
        self,
        work_dir: str | Path,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        request_timeout_s: float = 30.0,
        poll_timeout_s: float = 300.0,
        poll_interval_s: float = 2.0,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self._api_key = api_key if api_key is not None else os.environ.get("RUNWAYML_API_SECRET")
        self.base_url = (base_url or os.environ.get("RUNWAYML_BASE_URL") or self.DEFAULT_BASE_URL).rstrip("/")
        self.request_timeout_s = request_timeout_s
        self.poll_timeout_s = poll_timeout_s
        self.poll_interval_s = poll_interval_s
        self._opener = opener or urllib.request.urlopen
        self._local_meta: dict[str, dict[str, Any]] = {}

    def is_configured(self) -> bool:
        return bool(self._api_key and self._api_key.strip())

    def capabilities(self) -> dict[str, str]:
        return {
            "image_reference": "supported",
            "multiple_references": "unsupported",
            "character_reference": "unknown",
            "first_frame": "supported",
            "last_frame": "unknown",
            "video_reference": "unsupported",
            "negative_prompt": "unsupported",
            "seed": "supported",
            "duration_control": "supported",
            "resolution_control": "supported",
            "aspect_ratio": "supported",
            "reference_strength": "unknown",
        }

    def _require_key(self) -> str:
        if not self.is_configured():
            raise ProviderAuthError("RUNWAYML_API_SECRET is not configured.")
        return self._api_key.strip()  # type: ignore[union-attr]

    def _http_json(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self._require_key()
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {key}",
                "X-Runway-Version": self.API_VERSION,
                "Content-Type": "application/json",
            },
        )
        try:
            with self._opener(req, timeout=self.request_timeout_s) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
            if exc.code in (401, 403):
                raise ProviderAuthError(f"Runway authentication failed ({exc.code}).") from exc
            raise ProviderRequestError(f"Runway API error ({exc.code}): {body}") from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError) or isinstance(exc, TimeoutError):
                raise ProviderTimeoutError(f"Runway API request timed out: {exc}") from exc
            raise ProviderRequestError(f"Runway network error: {exc}") from exc

    def generate_video(
        self,
        prompt: str,
        *,
        reference_assets: list[str] | None = None,
        duration: float = 5.0,
        parameters: dict[str, Any] | None = None,
    ) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        params = dict(parameters or {})
        dur_int = 10 if float(duration) > 7.5 else 5
        ratio = str(params.get("ratio") or "1280:720")

        payload: dict[str, Any] = {
            "model": self.model_name,
            "promptText": prompt.strip(),
            "duration": dur_int,
            "ratio": ratio,
        }
        if "seed" in params and params["seed"] is not None:
            payload["seed"] = int(params["seed"])
        if params.get("prompt_image"):
            payload["promptImage"] = params["prompt_image"]
            endpoint = "/image_to_video"
        else:
            endpoint = "/text_to_video"

        res = self._http_json("POST", endpoint, payload)
        tid = res.get("id")
        if not tid:
            raise ProviderRequestError(f"Runway response missing task id: {res}")
        self._local_meta[str(tid)] = {
            "prompt": prompt.strip(),
            "duration": float(dur_int),
            "reference_assets": list(reference_assets or []),
            "parameters": params,
        }
        return str(tid)

    def get_generation_status(self, task_id: str) -> dict[str, Any]:
        res = self._http_json("GET", f"/tasks/{task_id}")
        raw_status = str(res.get("status", "PENDING")).upper()
        status_map = {
            "PENDING": "queued",
            "THROTTLED": "queued",
            "RUNNING": "running",
            "SUCCEEDED": "completed",
            "FAILED": "failed",
            "CANCELLED": "cancelled",
        }
        mapped = status_map.get(raw_status, "running")
        output = res.get("output") or []
        meta = self._local_meta.get(task_id, {})
        return {
            "task_id": task_id,
            "provider": self.provider_name,
            "model": self.model_name,
            "status": mapped,
            "raw_status": raw_status,
            "progress": float(res.get("progress", 1.0 if mapped == "completed" else 0.0)),
            "output_urls": list(output) if isinstance(output, list) else [],
            "failure_reason": res.get("failure") or res.get("failureCode"),
            "duration": meta.get("duration"),
            "actual_cost": res.get("cost"),
        }

    def retrieve_video(
        self,
        task_id: str,
        registry: MediaAssetRegistry,
        *,
        asset_id: str | None = None,
    ) -> MediaAsset:
        deadline = time.monotonic() + self.poll_timeout_s
        status_info: dict[str, Any] = {}
        while True:
            status_info = self.get_generation_status(task_id)
            st = status_info["status"]
            if st == "completed":
                break
            if st == "cancelled":
                raise ProviderRequestError(f"Runway task '{task_id}' was cancelled.")
            if st == "failed":
                raise ProviderRequestError(
                    f"Runway task '{task_id}' failed: {status_info.get('failure_reason') or 'unknown error'}"
                )
            if time.monotonic() >= deadline:
                raise ProviderTimeoutError(f"Runway task '{task_id}' timed out after {self.poll_timeout_s}s.")
            time.sleep(self.poll_interval_s)

        urls = status_info.get("output_urls") or []
        if not urls:
            raise ProviderRequestError(f"Runway task '{task_id}' succeeded with no output URL.")

        dl_req = urllib.request.Request(urls[0], method="GET")
        tmp_mp4 = self.work_dir / f"runway_{task_id}.mp4"
        try:
            with self._opener(dl_req, timeout=self.request_timeout_s) as resp:
                tmp_mp4.write_bytes(resp.read())
            _validate_mp4_file(tmp_mp4)
            meta = self._local_meta.get(task_id, {})
            asset, _ = registry.import_media(
                tmp_mp4,
                asset_id=asset_id,
                source_type="generated",
                duration=meta.get("duration"),
                metadata={
                    "provider": self.provider_name,
                    "model": self.model_name,
                    "provider_task_id": task_id,
                    "reference_assets": meta.get("reference_assets", []),
                },
            )
            return asset
        finally:
            if tmp_mp4.exists():
                tmp_mp4.unlink()

    def cancel_generation(self, task_id: str) -> dict[str, Any]:
        self._http_json("DELETE", f"/tasks/{task_id}")
        return {"task_id": task_id, "status": "cancelled"}


class GeminiVideoGenerationProvider:
    """Official Google Gemini API / Veo video generation adapter (`predictLongRunning`).

    Reads `GEMINI_API_KEY` from environment; never persists or exposes secrets.
    """

    provider_name = "gemini"
    DEFAULT_MODEL = "veo-3.1-fast-generate-preview"
    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    # Official documented per-second estimates (USD/s) for 720p tiers; actual_cost is never fabricated.
    _ESTIMATED_USD_PER_SEC: dict[str, float] = {
        "veo-3.1-fast-generate-preview": 0.10,
        "veo-3.1-generate-preview": 0.40,
    }

    def __init__(
        self,
        work_dir: str | Path,
        *,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str | None = None,
        request_timeout_s: float = 30.0,
        poll_timeout_s: float = 300.0,
        poll_interval_s: float = 5.0,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self._api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY")
        self.model_name = model_name or os.environ.get("AVFS_GEMINI_VIDEO_MODEL") or self.DEFAULT_MODEL
        self.base_url = (base_url or os.environ.get("GEMINI_BASE_URL") or self.DEFAULT_BASE_URL).rstrip("/")
        self.request_timeout_s = request_timeout_s
        self.poll_timeout_s = poll_timeout_s
        self.poll_interval_s = poll_interval_s
        self._opener = opener or urllib.request.urlopen
        self._local_meta: dict[str, dict[str, Any]] = {}

    def is_configured(self) -> bool:
        return bool(self._api_key and self._api_key.strip())

    def capabilities(self) -> dict[str, str]:
        return {
            "image_reference": "supported",
            "multiple_references": "supported",
            "character_reference": "unknown",
            "first_frame": "supported",
            "last_frame": "unknown",
            "video_reference": "unsupported",
            "negative_prompt": "supported",
            "seed": "unsupported",
            "duration_control": "supported",
            "resolution_control": "supported",
            "aspect_ratio": "supported",
            "reference_strength": "unsupported",
        }

    def estimate_cost(self, duration: float) -> float | None:
        rate = self._ESTIMATED_USD_PER_SEC.get(self.model_name)
        if rate is None:
            return None
        return round(float(duration) * rate, 4)

    def _require_key(self) -> str:
        if not self.is_configured():
            raise ProviderAuthError("GEMINI_API_KEY is not configured.")
        return self._api_key.strip()  # type: ignore[union-attr]

    def _http_json(self, method: str, path_or_url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self._require_key()
        url = path_or_url if path_or_url.startswith("http") else f"{self.base_url}/{path_or_url.lstrip('/')}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "x-goog-api-key": key,
                "Content-Type": "application/json",
            },
        )
        try:
            with self._opener(req, timeout=self.request_timeout_s) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
            if exc.code in (401, 403):
                raise ProviderAuthError(f"Gemini authentication failed ({exc.code}).") from exc
            raise ProviderRequestError(f"Gemini API error ({exc.code}): {body}") from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError) or isinstance(exc, TimeoutError):
                raise ProviderTimeoutError(f"Gemini API request timed out: {exc}") from exc
            raise ProviderRequestError(f"Gemini network error: {exc}") from exc

    @staticmethod
    def _encode_image_part(path_str: str) -> dict[str, str]:
        p = Path(path_str)
        if not p.is_file():
            raise ProviderRequestError(f"Reference image file not found: {p}")
        mime = mimetypes.guess_type(p.name)[0] or "image/png"
        return {
            "bytesBase64Encoded": base64.b64encode(p.read_bytes()).decode("ascii"),
            "mimeType": mime,
        }

    def generate_video(
        self,
        prompt: str,
        *,
        reference_assets: list[str] | None = None,
        duration: float = 4.0,
        parameters: dict[str, Any] | None = None,
    ) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        params = dict(parameters or {})
        dur_choices = (4, 6, 8)
        dur_sec = min(dur_choices, key=lambda d: abs(d - float(duration)))
        aspect = str(params.get("aspect_ratio") or "16:9")
        resolution = str(params.get("resolution_label") or "720p")

        instance: dict[str, Any] = {"prompt": prompt.strip()}
        if params.get("first_frame_path"):
            instance["image"] = self._encode_image_part(str(params["first_frame_path"]))

        ref_paths = [str(x) for x in (params.get("reference_image_paths") or []) if x][:3]
        if ref_paths:
            instance["referenceImages"] = [
                {"referenceType": "asset", "image": self._encode_image_part(rp)} for rp in ref_paths
            ]

        req_params: dict[str, Any] = {
            "aspectRatio": aspect,
            "durationSeconds": dur_sec,
            "resolution": resolution,
        }
        if params.get("negative_prompt"):
            req_params["negativePrompt"] = str(params["negative_prompt"])

        res = self._http_json(
            "POST",
            f"models/{self.model_name}:predictLongRunning",
            {"instances": [instance], "parameters": req_params},
        )
        op_name = res.get("name")
        if not op_name:
            raise ProviderRequestError(f"Gemini predictLongRunning response missing operation name: {res}")

        self._local_meta[str(op_name)] = {
            "prompt": prompt.strip(),
            "duration": float(dur_sec),
            "reference_assets": list(reference_assets or []),
            "parameters": params,
            "estimated_cost": self.estimate_cost(dur_sec),
        }
        return str(op_name)

    def get_generation_status(self, task_id: str) -> dict[str, Any]:
        res = self._http_json("GET", task_id.lstrip("/"))
        done = bool(res.get("done", False))
        err = res.get("error")
        meta = self._local_meta.get(task_id, {})

        if err:
            status = "failed"
            failure_reason = err.get("message") or str(err)
            output_urls: list[str] = []
        elif done:
            status = "completed"
            failure_reason = None
            samples = (
                res.get("response", {})
                .get("generateVideoResponse", {})
                .get("generatedSamples", [])
            )
            output_urls = [
                s["video"]["uri"]
                for s in samples
                if isinstance(s, dict) and isinstance(s.get("video"), dict) and s["video"].get("uri")
            ]
        else:
            status = "running"
            failure_reason = None
            output_urls = []

        return {
            "task_id": task_id,
            "provider": self.provider_name,
            "model": self.model_name,
            "status": status,
            "progress": 1.0 if status == "completed" else 0.5,
            "output_urls": output_urls,
            "failure_reason": failure_reason,
            "duration": meta.get("duration"),
            "estimated_cost": meta.get("estimated_cost"),
            "actual_cost": None,
        }

    def retrieve_video(
        self,
        task_id: str,
        registry: MediaAssetRegistry,
        *,
        asset_id: str | None = None,
    ) -> MediaAsset:
        deadline = time.monotonic() + self.poll_timeout_s
        status_info: dict[str, Any] = {}
        while True:
            status_info = self.get_generation_status(task_id)
            st = status_info["status"]
            if st == "completed":
                break
            if st == "failed":
                raise ProviderRequestError(
                    f"Gemini task '{task_id}' failed: {status_info.get('failure_reason') or 'unknown error'}"
                )
            if time.monotonic() >= deadline:
                raise ProviderTimeoutError(f"Gemini task '{task_id}' timed out after {self.poll_timeout_s}s.")
            time.sleep(self.poll_interval_s)

        urls = status_info.get("output_urls") or []
        if not urls:
            raise ProviderRequestError(f"Gemini task '{task_id}' completed with no video URI.")

        key = self._require_key()
        dl_req = urllib.request.Request(urls[0], method="GET", headers={"x-goog-api-key": key})
        safe_name = task_id.replace("/", "_").replace(":", "_")[-24:]
        tmp_mp4 = self.work_dir / f"gemini_{safe_name}.mp4"
        try:
            with self._opener(dl_req, timeout=self.request_timeout_s) as resp:
                tmp_mp4.write_bytes(resp.read())
            _validate_mp4_file(tmp_mp4)
            meta = self._local_meta.get(task_id, {})
            asset, _ = registry.import_media(
                tmp_mp4,
                asset_id=asset_id,
                source_type="generated",
                duration=meta.get("duration"),
                metadata={
                    "provider": self.provider_name,
                    "model": self.model_name,
                    "provider_task_id": task_id,
                    "reference_assets": meta.get("reference_assets", []),
                },
            )
            return asset
        finally:
            if tmp_mp4.exists():
                tmp_mp4.unlink()

    def cancel_generation(self, task_id: str) -> dict[str, Any]:
        try:
            self._http_json("POST", f"{task_id.lstrip('/')}:cancel", {})
        except ProviderError:
            pass
        return {"task_id": task_id, "status": "cancelled"}


def get_video_provider(provider_id: str | None, work_dir: str | Path) -> VideoGenerationProvider:
    """Resolve a VideoGenerationProvider by ID (never exposing secrets)."""
    pid = (provider_id or "auto").lower()
    if pid == "gemini":
        return GeminiVideoGenerationProvider(work_dir)
    if pid == "runway":
        return RunwayVideoGenerationProvider(work_dir)
    if pid == "auto":
        if os.environ.get("GEMINI_API_KEY"):
            return GeminiVideoGenerationProvider(work_dir)
        if os.environ.get("RUNWAYML_API_SECRET"):
            return RunwayVideoGenerationProvider(work_dir)
    return MockVideoGenerationProvider(work_dir)
