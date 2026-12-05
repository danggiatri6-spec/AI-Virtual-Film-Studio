"""Image generation provider abstraction and reference-input adapter for AVFS Art Bibles."""
from __future__ import annotations

import base64
import json
import os
import struct
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .video_gen import ProviderAuthError, ProviderError, ProviderRequestError


def _minimal_png_bytes(width: int = 256, height: int = 256, rgb: tuple[int, int, int] = (72, 112, 168)) -> bytes:
    """Create a valid minimal RGB PNG without external dependencies (for unit-test mocks only)."""
    raw_row = b"\x00" + bytes(rgb) * width
    raw_data = raw_row * height
    compressed = zlib.compress(raw_data, level=6)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")


@dataclass
class ImageGenerationResult:
    """Result of generating a reference or storyboard image."""

    provider_id: str
    output_path: Path
    prompt: str
    actual_reference_inputs: list[str] = field(default_factory=list)
    reference_mode: str = "text_only"
    is_mock: bool = False
    is_real_generated: bool = False
    model: str = ""
    warnings: list[str] = field(default_factory=list)


class ImageGenerationProvider(Protocol):
    """Protocol for pluggable image generation providers."""

    provider_id: str

    def capabilities(self) -> dict[str, Any]:
        """Return verified capability flags for image generation."""
        ...

    def generate_image(
        self,
        *,
        prompt: str,
        output_path: str | Path,
        reference_images: list[str | Path] | None = None,
        aspect_ratio: str = "16:9",
        color_hint: tuple[int, int, int] = (72, 112, 168),
    ) -> ImageGenerationResult:
        """Generate an image file at output_path and return metadata."""
        ...


def adapt_reference_inputs(
    *,
    prompt: str,
    reference_images: list[str | Path] | None,
    capabilities: dict[str, Any],
) -> dict[str, Any]:
    """Adapt multi-reference image inputs to a provider's verified capability level."""
    refs = [str(p) for p in (reference_images or []) if p]
    multi_cap = capabilities.get("multiple_references", "unknown")
    single_cap = capabilities.get("single_reference", "unknown")

    if not refs:
        return {
            "reference_mode": "text_only",
            "actual_reference_inputs": [],
            "adapted_prompt": prompt,
            "warnings": [],
        }

    if multi_cap == "supported":
        max_refs = int(capabilities.get("max_references", 4))
        used = refs[:max_refs]
        warnings = []
        if len(refs) > max_refs:
            warnings.append(f"Provider supports at most {max_refs} references; truncated {len(refs)} -> {max_refs}.")
        return {
            "reference_mode": "multi_reference",
            "actual_reference_inputs": used,
            "adapted_prompt": prompt,
            "warnings": warnings,
        }

    if single_cap == "supported":
        return {
            "reference_mode": "single_reference_prompt_fallback",
            "actual_reference_inputs": [refs[0]],
            "adapted_prompt": f"{prompt} [Reference anchor: {Path(refs[0]).name}; additional {max(0, len(refs) - 1)} refs described in prompt]",
            "warnings": [
                f"Provider does not support multi-reference ({multi_cap}); used primary reference {Path(refs[0]).name} only."
            ],
        }

    return {
        "reference_mode": "prompt_only_fallback",
        "actual_reference_inputs": [],
        "adapted_prompt": prompt,
        "warnings": ["Provider does not support image reference inputs; using text prompt only."],
    }


class MockImageGenerationProvider:
    """Deterministic unit-test image provider. Never claims real AI generation."""

    provider_id = "mock"

    def __init__(self, work_dir: str | Path) -> None:
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "multiple_references": "supported",
            "single_reference": "supported",
            "max_references": 6,
            "is_mock": True,
        }

    def generate_image(
        self,
        *,
        prompt: str,
        output_path: str | Path,
        reference_images: list[str | Path] | None = None,
        aspect_ratio: str = "16:9",
        color_hint: tuple[int, int, int] = (72, 112, 168),
    ) -> ImageGenerationResult:
        adapted = adapt_reference_inputs(
            prompt=prompt,
            reference_images=reference_images,
            capabilities=self.capabilities(),
        )
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        w, h = (512, 288) if aspect_ratio == "16:9" else (384, 512) if aspect_ratio == "3:4" else (512, 512)
        out.write_bytes(_minimal_png_bytes(width=w, height=h, rgb=color_hint))
        return ImageGenerationResult(
            provider_id=self.provider_id,
            output_path=out,
            prompt=adapted["adapted_prompt"],
            actual_reference_inputs=adapted["actual_reference_inputs"],
            reference_mode=adapted["reference_mode"],
            is_mock=True,
            is_real_generated=False,
            model="mock-image-v1",
            warnings=adapted["warnings"],
        )


class GeminiImageGenerationProvider:
    """Real Google Gemini / Imagen image generation provider requiring valid API authorization."""

    provider_id = "gemini"

    def __init__(
        self,
        work_dir: str | Path,
        *,
        api_key: str | None = None,
        model: str = "gemini-2.5-flash-image",
    ) -> None:
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.api_key = (api_key if api_key is not None else (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "")).strip()
        self.model = model

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "multiple_references": "supported",
            "single_reference": "supported",
            "max_references": 4,
            "is_mock": False,
        }

    def generate_image(
        self,
        *,
        prompt: str,
        output_path: str | Path,
        reference_images: list[str | Path] | None = None,
        aspect_ratio: str = "16:9",
        color_hint: tuple[int, int, int] = (72, 112, 168),
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderAuthError(
                "Gemini image generation requires GEMINI_API_KEY or GOOGLE_API_KEY. No real image was generated."
            )

        adapted = adapt_reference_inputs(
            prompt=prompt,
            reference_images=reference_images,
            capabilities=self.capabilities(),
        )
        parts: list[dict[str, Any]] = [{"text": adapted["adapted_prompt"]}]
        for ref in adapted["actual_reference_inputs"]:
            ref_path = Path(ref)
            if ref_path.is_file():
                mime = "image/jpeg" if ref_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(ref_path.read_bytes()).decode("ascii"),
                        }
                    }
                )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code in (401, 403):
                raise ProviderAuthError(f"Gemini image API unauthorized ({exc.code}): {detail[:240]}") from exc
            raise ProviderRequestError(f"Gemini image API error ({exc.code}): {detail[:240]}") from exc
        except Exception as exc:
            raise ProviderError(f"Gemini image API request failed: {exc}") from exc

        for cand in body.get("candidates", []):
            for part in cand.get("content", {}).get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    out = Path(output_path)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(base64.b64decode(inline["data"]))
                    return ImageGenerationResult(
                        provider_id=self.provider_id,
                        output_path=out,
                        prompt=adapted["adapted_prompt"],
                        actual_reference_inputs=adapted["actual_reference_inputs"],
                        reference_mode=adapted["reference_mode"],
                        is_mock=False,
                        is_real_generated=True,
                        model=self.model,
                        warnings=adapted["warnings"],
                    )

        raise ProviderRequestError("Gemini image API returned no inline image data.")


def _download_bytes(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _encode_data_uri(path: Path) -> str:
    mime = "image/jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


class SeedreamImageGenerationProvider:
    """Volcengine Ark Seedream (/api/v3/images/generations) real image generation provider."""

    provider_id = "seedream"

    def __init__(
        self,
        work_dir: str | Path,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.api_key = (
            api_key
            if api_key is not None
            else (os.environ.get("ARK_API_KEY") or os.environ.get("VOLCENGINE_API_KEY") or "")
        ).strip()
        self.model = (model or os.environ.get("ARK_IMAGE_MODEL") or "doubao-seedream-4-0-250828").strip()
        self.base_url = (base_url or os.environ.get("ARK_BASE_URL") or "https://ark.cn-beijing.volces.com").rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "label": "火山方舟 Seedream",
            "model": self.model,
            "configured": self.is_configured(),
            "multiple_references": "supported",
            "single_reference": "supported",
            "max_references": 4,
            "is_mock": False,
        }

    def generate_image(
        self,
        *,
        prompt: str,
        output_path: str | Path,
        reference_images: list[str | Path] | None = None,
        aspect_ratio: str = "16:9",
        color_hint: tuple[int, int, int] = (72, 112, 168),
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderAuthError(
                "火山方舟 Seedream 未配置 ARK_API_KEY（或 VOLCENGINE_API_KEY），禁止静默回退到 Mock。"
            )
        adapted = adapt_reference_inputs(
            prompt=prompt,
            reference_images=reference_images,
            capabilities=self.capabilities(),
        )
        size = "1280x720" if aspect_ratio == "16:9" else "768x1024" if aspect_ratio == "3:4" else "1024x1024"
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": adapted["adapted_prompt"],
            "size": size,
            "response_format": "b64_json",
            "watermark": False,
        }
        ref_uris = [_encode_data_uri(Path(r)) for r in adapted["actual_reference_inputs"] if Path(r).is_file()]
        if ref_uris:
            payload["image"] = ref_uris

        req = urllib.request.Request(
            f"{self.base_url}/api/v3/images/generations",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code in (401, 403):
                raise ProviderAuthError(f"Seedream API unauthorized ({exc.code}): {detail[:240]}") from exc
            raise ProviderRequestError(f"Seedream API error ({exc.code}): {detail[:240]}") from exc
        except Exception as exc:
            raise ProviderError(f"Seedream API request failed: {exc}") from exc

        data_items = body.get("data") or []
        if not data_items:
            raise ProviderRequestError("Seedream API returned empty data list.")
        first = data_items[0]
        raw_bytes: bytes | None = None
        if first.get("b64_json"):
            raw_bytes = base64.b64decode(first["b64_json"])
        elif first.get("url"):
            raw_bytes = _download_bytes(first["url"])
        if not raw_bytes:
            raise ProviderRequestError("Seedream API returned neither b64_json nor url.")

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(raw_bytes)
        return ImageGenerationResult(
            provider_id=self.provider_id,
            output_path=out,
            prompt=adapted["adapted_prompt"],
            actual_reference_inputs=adapted["actual_reference_inputs"],
            reference_mode=adapted["reference_mode"],
            is_mock=False,
            is_real_generated=True,
            model=self.model,
            warnings=adapted["warnings"],
        )


class QwenImageGenerationProvider:
    """Alibaba Cloud Bailian DashScope Qwen-Image multimodal generation provider."""

    provider_id = "qwen_image"

    def __init__(
        self,
        work_dir: str | Path,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        workspace_id: str | None = None,
    ) -> None:
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.api_key = (api_key if api_key is not None else os.environ.get("DASHSCOPE_API_KEY", "")).strip()
        self.model = (model or os.environ.get("DASHSCOPE_IMAGE_MODEL") or "qwen-image-3.0").strip()
        ws = (workspace_id if workspace_id is not None else os.environ.get("DASHSCOPE_WORKSPACE_ID", "")).strip()
        default_base = (
            f"https://{ws}.cn-beijing.maas.aliyuncs.com"
            if ws
            else "https://dashscope.aliyuncs.com"
        )
        self.base_url = (base_url or os.environ.get("DASHSCOPE_BASE_URL") or default_base).rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "label": "阿里云百炼 Qwen-Image",
            "model": self.model,
            "configured": self.is_configured(),
            "multiple_references": "supported",
            "single_reference": "supported",
            "max_references": 10,
            "is_mock": False,
        }

    def generate_image(
        self,
        *,
        prompt: str,
        output_path: str | Path,
        reference_images: list[str | Path] | None = None,
        aspect_ratio: str = "16:9",
        color_hint: tuple[int, int, int] = (72, 112, 168),
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ProviderAuthError(
                "阿里云百炼 Qwen-Image 未配置 DASHSCOPE_API_KEY，禁止静默回退到 Mock。"
            )
        adapted = adapt_reference_inputs(
            prompt=prompt,
            reference_images=reference_images,
            capabilities=self.capabilities(),
        )
        content: list[dict[str, Any]] = []
        for ref in adapted["actual_reference_inputs"]:
            rp = Path(ref)
            if rp.is_file():
                content.append({"image": _encode_data_uri(rp)})
        content.append({"text": adapted["adapted_prompt"]})

        size = "1280*720" if aspect_ratio == "16:9" else "768*1024" if aspect_ratio == "3:4" else "1024*1024"
        payload = {
            "model": self.model,
            "input": {"messages": [{"role": "user", "content": content}]},
            "parameters": {"size": size, "prompt_extend": True, "watermark": False},
        }
        req = urllib.request.Request(
            f"{self.base_url}/api/v1/services/aigc/multimodal-generation/generation",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code in (401, 403):
                raise ProviderAuthError(f"Qwen-Image API unauthorized ({exc.code}): {detail[:240]}") from exc
            raise ProviderRequestError(f"Qwen-Image API error ({exc.code}): {detail[:240]}") from exc
        except Exception as exc:
            raise ProviderError(f"Qwen-Image API request failed: {exc}") from exc

        choices = (body.get("output") or {}).get("choices") or []
        for ch in choices:
            parts = ((ch.get("message") or {}).get("content")) or []
            for p in parts:
                img_ref = p.get("image")
                if img_ref:
                    raw_bytes = (
                        base64.b64decode(img_ref.split(",", 1)[1])
                        if str(img_ref).startswith("data:")
                        else _download_bytes(str(img_ref))
                    )
                    out = Path(output_path)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(raw_bytes)
                    return ImageGenerationResult(
                        provider_id=self.provider_id,
                        output_path=out,
                        prompt=adapted["adapted_prompt"],
                        actual_reference_inputs=adapted["actual_reference_inputs"],
                        reference_mode=adapted["reference_mode"],
                        is_mock=False,
                        is_real_generated=True,
                        model=self.model,
                        warnings=adapted["warnings"],
                    )

        raise ProviderRequestError("Qwen-Image API returned no image output.")


def list_image_providers(work_dir: str | Path) -> list[dict[str, Any]]:
    """Return configured status and capabilities for all supported image providers."""
    providers: list[Any] = [
        SeedreamImageGenerationProvider(work_dir),
        QwenImageGenerationProvider(work_dir),
        GeminiImageGenerationProvider(work_dir),
        MockImageGenerationProvider(work_dir),
    ]
    out: list[dict[str, Any]] = []
    for p in providers:
        caps = p.capabilities()
        out.append(
            {
                "provider_id": p.provider_id,
                "label": caps.get("label", p.provider_id),
                "model": caps.get("model", getattr(p, "model", "")),
                "configured": caps.get("configured", bool(getattr(p, "api_key", False)) if not caps.get("is_mock") else True),
                "is_mock": bool(caps.get("is_mock", False)),
                "capabilities": caps,
            }
        )
    return out


def get_image_provider(provider_id: str | None, work_dir: str | Path) -> ImageGenerationProvider:
    pid = (provider_id or "mock").strip().lower()
    if pid in ("mock", "test"):
        return MockImageGenerationProvider(work_dir)
    if pid in ("seedream", "doubao", "ark", "volcengine"):
        return SeedreamImageGenerationProvider(work_dir)
    if pid in ("qwen_image", "qwen", "dashscope", "bailian"):
        return QwenImageGenerationProvider(work_dir)
    if pid in ("gemini", "google", "nano_banana"):
        return GeminiImageGenerationProvider(work_dir)
    raise ProviderRequestError(
        f"Unsupported image provider '{provider_id}'. Supported: seedream, qwen_image, gemini, mock."
    )
