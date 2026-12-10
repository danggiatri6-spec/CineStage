"""ComfyUI API provider adapter.

The adapter executes only pre-imported, approved API-format workflow graphs. Workflow
JSON remains data; node classes and parameter bindings are checked before submission.
"""
from __future__ import annotations

import copy
import json
import mimetypes
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable, Protocol

from .providers import ProviderConfigurationError, ProviderStatus, ProviderSubmission
from .workflow_templates import WorkflowTemplate

MAX_JSON_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_BINARY_RESPONSE_BYTES = 64 * 1024 * 1024
MAX_UPLOAD_BYTES = 32 * 1024 * 1024


class ComfyUIHTTPClient(Protocol):
    def request_json(self, method: str, path: str, *, body: dict[str, Any] | None = None) -> dict[str, Any]: ...


class UrllibComfyUIClient:
    """Small stdlib HTTP client; authentication headers are deployment-injected."""

    def __init__(self, base_url: str, *, headers: dict[str, str] | None = None, timeout: float = 30):
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("ComfyUI base_url must be an absolute HTTP(S) URL without embedded credentials")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.base_url = base_url.rstrip("/")
        self.headers = {"Accept": "application/json", **(headers or {})}
        self.timeout = timeout

    def request_json(self, method: str, path: str, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = self.base_url + "/" + path.lstrip("/")
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = dict(self.headers)
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_JSON_RESPONSE_BYTES + 1)
                if len(raw) > MAX_JSON_RESPONSE_BYTES:
                    raise RuntimeError("ComfyUI JSON response exceeds configured size limit")
                payload = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(1001).decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"ComfyUI HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"ComfyUI transport error: {exc}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("ComfyUI returned a non-object JSON response")
        return payload


    def upload_image(self, content: bytes, *, filename: str, mime_type: str, subfolder: str = "cinestage") -> str:
        """Upload bounded image bytes using ComfyUI's multipart /upload/image endpoint."""
        if not isinstance(content, bytes) or not content or len(content) > MAX_UPLOAD_BYTES:
            raise ValueError("ComfyUI image upload must be non-empty bytes within the upload limit")
        if mime_type not in {"image/png", "image/jpeg", "image/webp"}:
            raise ValueError("unsupported ComfyUI image upload MIME type")
        safe_name = urllib.parse.quote(filename, safe="._-")
        if safe_name != filename or "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
            raise ValueError("ComfyUI upload filename must be a plain safe filename")
        boundary = "----CineStage" + uuid.uuid4().hex
        body = (
            f"--{boundary}\\r\\nContent-Disposition: form-data; name=\\"image\\"; filename=\\"{filename}\\"\\r\\n"
            f"Content-Type: {mime_type}\\r\\n\\r\\n"
        ).encode("utf-8") + content + (
            f"\\r\\n--{boundary}\\r\\nContent-Disposition: form-data; name=\\"type\\"\\r\\n\\r\\ninput"
            f"\\r\\n--{boundary}\\r\\nContent-Disposition: form-data; name=\\"subfolder\\"\\r\\n\\r\\n{subfolder}"
            f"\\r\\n--{boundary}\\r\\nContent-Disposition: form-data; name=\\"overwrite\\"\\r\\n\\r\\ntrue"
            f"\\r\\n--{boundary}--\\r\\n"
        ).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/upload/image", data=body,
            headers={**self.headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_JSON_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            detail = exc.read(1001).decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"ComfyUI upload HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"ComfyUI upload transport error: {exc}") from exc
        if len(raw) > MAX_JSON_RESPONSE_BYTES:
            raise RuntimeError("ComfyUI upload response exceeds configured size limit")
        payload = json.loads(raw.decode("utf-8"))
        name = payload.get("name") if isinstance(payload, dict) else None
        if not isinstance(name, str) or not name:
            raise RuntimeError("ComfyUI upload response omitted image name")
        returned_subfolder = payload.get("subfolder", subfolder)
        if returned_subfolder != subfolder:
            raise RuntimeError("ComfyUI upload returned an unexpected subfolder")
        return name

    def download_image(self, *, filename: str, subfolder: str = "", image_type: str = "output") -> bytes:
        """Download an output image from ComfyUI's /view endpoint with a hard size cap."""
        if not isinstance(filename, str) or not filename or "/" in filename or "\\" in filename:
            raise ValueError("ComfyUI output filename must be a plain filename")
        if image_type not in {"output", "temp", "input"}:
            raise ValueError("unsupported ComfyUI image type")
        query = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": image_type})
        request = urllib.request.Request(self.base_url + "/view?" + query, headers=self.headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_BINARY_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            detail = exc.read(1001).decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"ComfyUI download HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"ComfyUI download transport error: {exc}") from exc
        if len(raw) > MAX_BINARY_RESPONSE_BYTES:
            raise RuntimeError("ComfyUI output exceeds configured size limit")
        if not raw:
            raise RuntimeError("ComfyUI returned an empty output image")
        return raw


class ComfyUIProvider:
    """Implements CineStage's synchronous GenerationProvider contract for ComfyUI."""

    provider_id = "comfyui"

    def __init__(
        self,
        *,
        model_id: str,
        workflows: dict[str, WorkflowTemplate],
        client: ComfyUIHTTPClient,
        output_persister: Callable[[dict[str, Any]], dict[str, Any]],
        known_node_classes: frozenset[str],
        media_input_resolver: Callable[[dict[str, Any]], str] | None = None,
    ):
        if not model_id.strip():
            raise ValueError("model_id is required")
        self.model_id = model_id
        self.workflows = dict(workflows)
        self.client = client
        self.output_persister = output_persister
        self.known_node_classes = known_node_classes
        self.media_input_resolver = media_input_resolver
        if not self.workflows:
            raise ValueError("at least one approved ComfyUI workflow is required")
        for workflow in self.workflows.values():
            if workflow.provider_id != self.provider_id or workflow.source_format != "comfyui_api":
                raise ValueError("ComfyUIProvider accepts only ComfyUI API-format templates")

    @staticmethod
    def _apply_bindings(graph: dict[str, Any], bindings: dict[str, Any]) -> dict[str, Any]:
        result = copy.deepcopy(graph)
        for key, value in bindings.items():
            if not isinstance(key, str) or "." not in key:
                raise ValueError("workflow binding keys must use '<node_id>.<input_name>'")
            node_id, input_name = key.split(".", 1)
            node = result.get(node_id)
            if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
                raise ValueError(f"binding references unknown node/input: {key}")
            if input_name not in node["inputs"]:
                raise ValueError(f"binding references undeclared workflow input: {key}")
            node["inputs"][input_name] = copy.deepcopy(value)
        return result

    def submit(self, *, route: str, prompt_package: dict[str, Any], idempotency_key: str) -> ProviderSubmission:
        if route not in {"image", "video"}:
            raise ProviderConfigurationError("ComfyUI supports only image and video generation routes")
        allowed_tasks = (
            {"text_to_image", "image_to_image", "unknown"}
            if route == "image"
            else {"image_to_video", "text_to_video", "unknown"}
        )
        selection = prompt_package.get("comfyui_workflow")
        if not isinstance(selection, dict):
            raise ProviderConfigurationError("prompt_package.comfyui_workflow selection is required")
        workflow_id = selection.get("workflow_id")
        workflow = self.workflows.get(workflow_id)
        if workflow is None or selection.get("version") != workflow.version:
            raise ProviderConfigurationError("approved ComfyUI workflow/version is not registered")
        if workflow.task not in allowed_tasks:
            raise ProviderConfigurationError(f"workflow task {workflow.task!r} is incompatible with {route} route")
        if workflow.unresolved_node_classes:
            raise ProviderConfigurationError(
                "workflow has unresolved node classes: " + ", ".join(workflow.unresolved_node_classes)
            )
        if not set(workflow.node_classes).issubset(self.known_node_classes):
            raise ProviderConfigurationError("workflow contains node classes outside the server allow-list")
        bindings = selection.get("bindings", {})
        if not isinstance(bindings, dict):
            raise ValueError("ComfyUI workflow bindings must be an object")
        declared = {port.name for port in workflow.inputs}
        if set(bindings) - declared:
            raise ValueError("ComfyUI workflow contains undeclared logical input bindings")
        missing = {port.name for port in workflow.inputs if port.required} - set(bindings)
        if missing:
            raise ValueError("missing required ComfyUI workflow bindings: " + ", ".join(sorted(missing)))
        node_bindings = selection.get("node_bindings", {})
        if not isinstance(node_bindings, dict):
            raise ValueError("ComfyUI node_bindings must be an object")
        mapped_targets = set(workflow.input_bindings.values())
        missing_mappings = set(bindings) - set(workflow.input_bindings)
        if missing_mappings:
            raise ProviderConfigurationError(
                "logical workflow inputs have no server-declared node mapping: " + ", ".join(sorted(missing_mappings))
            )
        if mapped_targets.intersection(node_bindings):
            raise ValueError("node_bindings cannot override server-declared logical input mappings")
        resolved_media = prompt_package.get("resolved_media", [])
        if not isinstance(resolved_media, list):
            raise ValueError("prompt_package.resolved_media must be a list")
        media_by_id = {
            item.get("reference_id"): item for item in resolved_media
            if isinstance(item, dict) and isinstance(item.get("reference_id"), str)
        }
        mapped_values = {}
        for name, value in bindings.items():
            if isinstance(value, dict) and set(value) == {"$media_ref"}:
                reference_id = value["$media_ref"]
                media = media_by_id.get(reference_id)
                if media is None:
                    raise ProviderConfigurationError(f"media reference {reference_id!r} is not resolved in the immutable job")
                if self.media_input_resolver is None:
                    raise ProviderConfigurationError(
                        "ComfyUI media_input_resolver is required to upload approved references into ComfyUI"
                    )
                uploaded_name = self.media_input_resolver(media)
                if not isinstance(uploaded_name, str) or not uploaded_name.strip():
                    raise RuntimeError("media_input_resolver must return a non-empty ComfyUI input filename")
                mapped_values[name] = uploaded_name
            else:
                mapped_values[name] = value
        graph = self._apply_bindings(workflow.graph, {
            **{workflow.input_bindings[name]: value for name, value in mapped_values.items()},
            **node_bindings,
        })
        # ComfyUI does not expose a general idempotency-key contract. A stable client
        # ID is useful for tracing, but cannot guarantee deduplication after a crash.
        client_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"cinestage:{idempotency_key}"))
        response = self.client.request_json("POST", "/prompt", body={
            "prompt": graph, "client_id": client_id,
            "extra_data": {"cinestage_workflow_id": workflow.workflow_id,
                           "cinestage_workflow_version": workflow.version},
        })
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise RuntimeError("ComfyUI submit response did not include prompt_id")
        return ProviderSubmission(provider_job_id=prompt_id)

    def poll(self, provider_job_id: str) -> ProviderStatus:
        encoded_id = urllib.parse.quote(provider_job_id, safe="")
        history = self.client.request_json("GET", f"/history/{encoded_id}")
        record = history.get(provider_job_id)
        if isinstance(record, dict):
            status = record.get("status") or {}
            status_str = status.get("status_str") if isinstance(status, dict) else None
            if status_str in {"error", "failed"} or (isinstance(status, dict) and status.get("completed") is False and status_str == "error"):
                return ProviderStatus("failed", error=json.dumps(status, ensure_ascii=False)[:2000])
            outputs = record.get("outputs")
            completed = isinstance(status, dict) and status.get("completed") is True
            if isinstance(outputs, dict) and outputs and completed:
                descriptor = self.output_persister({
                    "provider_id": self.provider_id,
                    "model_id": self.model_id,
                    "provider_job_id": provider_job_id,
                    "outputs": outputs,
                    "prompt": record.get("prompt"),
                    "idempotency_key": f"{self.provider_id}:{provider_job_id}",
                })
                if not isinstance(descriptor, dict) or not descriptor.get("asset_uri"):
                    raise RuntimeError("output_persister must return a durable asset_uri descriptor")
                return ProviderStatus("succeeded", output=descriptor)
            if completed:
                return ProviderStatus("failed", error="ComfyUI completed without output files")
            if isinstance(outputs, dict) and outputs:
                return ProviderStatus("running")
        queue = self.client.request_json("GET", "/queue")
        for key, state in (("queue_running", "running"), ("queue_pending", "queued")):
            items = queue.get(key, [])
            if isinstance(items, list) and any(
                isinstance(item, (list, tuple)) and len(item) > 1 and str(item[1]) == provider_job_id
                for item in items
            ):
                return ProviderStatus(state)
        return ProviderStatus("queued")

    def cancel(self, provider_job_id: str) -> None:
        # ComfyUI's interrupt endpoint interrupts the currently executing prompt,
        # not an arbitrary queued prompt. Do not pretend it is job-scoped cancel.
        raise ProviderConfigurationError(
            "ComfyUI does not provide a verified job-scoped cancellation contract in this adapter"
        )
