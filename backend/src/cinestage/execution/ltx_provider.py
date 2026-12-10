"""LTX-2.5 direct API provider adapter.

This is a stateless adapter: CineStage ExecutionService owns durable jobs, provider
job IDs, polling schedules, retries and leases. Vendor API assumptions are isolated
here and must be verified against the deployed LTX API version before production use.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Protocol

from .providers import ProviderConfigurationError, ProviderStatus, ProviderSubmission

MAX_JSON_RESPONSE_BYTES = 2 * 1024 * 1024


class LtxHTTPClient(Protocol):
    def request_json(self, method: str, path: str, *, body: dict[str, Any] | None = None,
                     headers: dict[str, str] | None = None) -> dict[str, Any]: ...


class UrllibLtxClient:
    """Bearer-authenticated JSON transport; credentials are injected at runtime."""

    def __init__(self, *, api_key: str, base_url: str = "https://api.ltx.io", timeout: float = 30):
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("LTX base_url must be an absolute HTTPS URL without embedded credentials")
        if not api_key or not api_key.strip() or timeout <= 0:
            raise ValueError("LTX api_key and positive timeout are required")
        self.base_url, self.api_key, self.timeout = base_url.rstrip("/"), api_key, timeout

    def request_json(self, method: str, path: str, *, body: dict[str, Any] | None = None,
                     headers: dict[str, str] | None = None) -> dict[str, Any]:
        url = self.base_url + "/" + path.lstrip("/")
        data = None if body is None else json.dumps(body).encode("utf-8")
        request_headers = {"Accept": "application/json", "Authorization": f"Bearer {self.api_key}",
                           **(headers or {})}
        if data is not None:
            request_headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_JSON_RESPONSE_BYTES + 1)
                if len(raw) > MAX_JSON_RESPONSE_BYTES:
                    raise RuntimeError("LTX JSON response exceeds configured size limit")
                payload = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(1001).decode("utf-8", errors="replace")[:1000]
            error = RuntimeError(f"LTX HTTP {exc.code}: {detail}")
            error.retryable = exc.code in {408, 409, 425, 429} or exc.code >= 500
            raise error from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = RuntimeError(f"LTX transport error: {exc}")
            error.retryable = True
            raise error from exc
        if not isinstance(payload, dict):
            raise RuntimeError("LTX returned a non-object JSON response")
        return payload


class LtxVideoProvider:
    """Implements the shared GenerationProvider contract for LTX-2.5 video jobs."""

    provider_id = "ltx"

    def __init__(self, *, model_id: str, client: LtxHTTPClient,
                 output_persister: Callable[[dict[str, Any]], dict[str, Any]],
                 media_uri_resolver: Callable[[dict[str, Any]], str] | None = None,
                 first_frame_approval_verifier: Callable[[dict[str, Any]], bool] | None = None,
                 resolution: str = "1280x720", fps: int = 24,
                 duration_seconds: int = 8, generate_audio: bool = True):
        if model_id not in {"ltx-2-5-fast", "ltx-2-5-pro"}:
            raise ValueError("model_id must be ltx-2-5-fast or ltx-2-5-pro")
        resolutions = {"1280x720", "720x1280", "720x720", "1080x720", "720x1080",
                       "1920x1080", "1080x1920", "1080x1080", "1620x1080", "1080x1620",
                       "2560x1440", "1440x2560", "1440x1440", "2160x1440", "1440x2160",
                       "3840x2160", "2160x3840", "2160x2160", "3240x2160"}
        if resolution not in resolutions or fps not in {24, 25, 48, 50}:
            raise ValueError("unsupported LTX resolution or FPS")
        high_res = resolution in {"2560x1440", "1440x2560", "1440x1440", "2160x1440",
                                  "1440x2160", "3840x2160", "2160x3840", "2160x2160", "3240x2160"}
        durations = {6, 8, 10} if model_id.endswith("pro") or high_res or fps in {48, 50} else set(range(6, 21, 2))
        if duration_seconds not in durations:
            raise ValueError("unsupported LTX duration for selected model/resolution/FPS")
        self.model_id, self.client, self.output_persister = model_id, client, output_persister
        self.media_uri_resolver = media_uri_resolver
        self.first_frame_approval_verifier = first_frame_approval_verifier
        self.resolution, self.fps = resolution, fps
        self.duration_seconds, self.generate_audio = duration_seconds, bool(generate_audio)

    @staticmethod
    def _prompt(package: dict[str, Any]) -> str:
        prompt = package.get("positive_prompt") or package.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            params = package.get("task_parameters") or {}
            prompt = params.get("positive_prompt") or params.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ProviderConfigurationError("LTX requires a non-empty positive_prompt")
        if len(prompt) > 5000:
            raise ProviderConfigurationError("LTX prompt exceeds the 5000-character limit")
        return prompt

    def _image_uri(self, package: dict[str, Any]) -> str | None:
        approved_first_frame = package.get("approved_first_frame")
        if approved_first_frame is not None:
            if (
                not isinstance(approved_first_frame, dict)
                or self.first_frame_approval_verifier is None
                or not self.first_frame_approval_verifier(approved_first_frame)
            ):
                raise ProviderConfigurationError("approved first-frame binding is missing or invalid")
            uri = approved_first_frame.get("uri")
            parsed = urllib.parse.urlparse(uri or "")
            if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
                raise ProviderConfigurationError("approved first-frame URI must be secure HTTPS")
            if approved_first_frame.get("role") != "composite_first_frame":
                raise ProviderConfigurationError("approved first-frame binding has an invalid role")
            return uri
        references = []
        for binding in package.get("asset_bindings") or []:
            references.extend(binding.get("reference_images") or [])
        params = package.get("task_parameters") or {}
        references.extend(params.get("reference_images") or [])
        # The compiler may repeat a pinned reference in asset_bindings and task_parameters.
        # Deduplicate identical IDs, but reject genuinely distinct references until
        # this adapter supports multi-image conditioning.
        references = list(dict.fromkeys(references))
        resolved = {item.get("reference_id"): item for item in package.get("resolved_media") or []
                    if isinstance(item, dict) and isinstance(item.get("reference_id"), str)}
        if not references:
            return None
        if len(references) > 1:
            raise ProviderConfigurationError("LTX adapter currently accepts exactly one approved first-frame reference")
        # Use the first approved reference only; multi-reference conditioning is not
        # claimed by this API adapter until the vendor contract explicitly supports it.
        media = resolved.get(references[0])
        if media is None:
            raise ProviderConfigurationError("LTX reference image is not present in resolved_media")
        if media.get("role") == "composite_first_frame":
            if self.first_frame_approval_verifier is None or not self.first_frame_approval_verifier(media):
                raise ProviderConfigurationError("composite first frame lacks a valid server-side approval record")
        uri = media.get("uri")
        if not isinstance(uri, str) or not uri.startswith("https://"):
            if self.media_uri_resolver is None:
                raise ProviderConfigurationError("LTX reference requires an HTTPS URI or media_uri_resolver")
            uri = self.media_uri_resolver(media)
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ProviderConfigurationError("LTX image reference must resolve to a secure HTTPS URI")
        return uri

    def submit(self, *, route: str, prompt_package: dict[str, Any],
               idempotency_key: str) -> ProviderSubmission:
        if route != "video":
            raise ProviderConfigurationError("LTX provider supports video route only")
        prompt = self._prompt(prompt_package)
        image_uri = self._image_uri(prompt_package)
        endpoint = "image-to-video" if image_uri else "text-to-video"
        body: dict[str, Any] = {
            "prompt": prompt, "model": self.model_id, "duration": self.duration_seconds,
            "resolution": self.resolution, "fps": self.fps, "generate_audio": self.generate_audio,
        }
        if image_uri:
            body["image_uri"] = image_uri
        response = self.client.request_json(
            "POST", f"/v2/{endpoint}", body=body,
            headers={"Idempotency-Key": idempotency_key},
        )
        provider_job_id = response.get("id")
        if not isinstance(provider_job_id, str) or not provider_job_id:
            raise RuntimeError("LTX submit response did not include job id")
        return ProviderSubmission(provider_job_id=f"{endpoint}:{provider_job_id}")

    def poll(self, provider_job_id: str) -> ProviderStatus:
        if not provider_job_id:
            raise ValueError("provider_job_id is required")
        if ":" not in provider_job_id:
            raise ValueError("provider_job_id is missing its persisted LTX endpoint prefix")
        endpoint, upstream_id = provider_job_id.split(":", 1)
        if endpoint not in {"text-to-video", "image-to-video"} or not upstream_id:
            raise ValueError("provider_job_id has an invalid LTX endpoint prefix")
        status = self.client.request_json(
            "GET", f"/v2/{endpoint}/{urllib.parse.quote(upstream_id, safe='')}"
        )
        state = status.get("status")
        if state in {"pending", "processing"}:
            return ProviderStatus("queued" if state == "pending" else "running")
        if state == "failed":
            detail = status.get("error") or {}
            return ProviderStatus("failed", error=str(detail)[:2000])
        if state != "completed":
            raise RuntimeError(f"LTX returned unknown job status: {state!r}")
        result = status.get("result") or {}
        video_url = result.get("video_url")
        parsed = urllib.parse.urlparse(video_url or "")
        if parsed.scheme != "https" or not parsed.netloc:
            raise RuntimeError("completed LTX job did not return a secure video_url")
        descriptor = self.output_persister({
            "provider_id": self.provider_id, "model_id": self.model_id,
            "provider_job_id": upstream_id, "video_url": video_url,
            "content_type": "video/mp4", "filename": f"{upstream_id}.mp4",
            "duration_seconds": result.get("duration", self.duration_seconds),
            "resolution": self.resolution, "fps": self.fps,
        })
        if not isinstance(descriptor, dict) or not descriptor.get("asset_uri"):
            raise RuntimeError("LTX output_persister must return a durable asset_uri")
        return ProviderStatus("succeeded", output=descriptor)

    def cancel(self, provider_job_id: str) -> None:
        raise ProviderConfigurationError(
            "LTX cancellation is not enabled until a verified job-scoped cancel API is configured"
        )
