"""Local CelStudio project and native frame-rendering routes.

Project directories are resolved by trusted application configuration, never by
paths supplied by HTTP request bodies.
"""
from __future__ import annotations
from typing import Any
from pathlib import Path
import os
import tempfile
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, ConfigDict, Field

from cinestage.execution.principal import ExecutionPrincipal, require_execution_principal
from cinestage.assets.repository import AssetBibleNotFoundError
from .asset_manifest import (
    CelStudioAssetManifest,
    build_celstudio_asset_manifest,
    verify_celstudio_asset_manifest,
    validate_director_targets_against_manifest,
)
from .asset_sync import CelStudioAssetMapping
from .manifest_repository import (
    CelStudioAssetManifestConflictError, CelStudioAssetManifestNotFoundError,
)

from .director_bridge import (CelStudioDirectorMapping, CelStudioProjection, DirectorEpisodeImportRejected, compile_director_to_celstudio_script, import_director_plan_into_episode, import_director_sequence_into_episode)
from .native import NativeCelStudioUnavailable, NativeCelStudioRenderError
from .intelligence import build_celstudio_intelligence
from .storage import SeriesWorkspaceNotFound
from .render_export import NativeEpisodeExportError, render_episode_video
from cinestage.editorial.dialogue import DialogueLine, SpeechTake
from cinestage.editorial.speech_review_store import SpeechReviewConflict, SpeechReviewNotFound
from cinestage.editorial.dialogue_store import DialogueLineConflict, DialogueLineNotFound
from cinestage.editorial.speech_media_store import SpeechMediaError, FileSystemSpeechMediaStore
from .speech_bridge import SpeechLipSyncImportRejected, import_speech_take_lipsync_into_episode


router = APIRouter(prefix="/api/v1/celstudio/projects", tags=["celstudio"])
series_router = APIRouter(prefix="/api/v1/celstudio/series", tags=["celstudio-series"])
MAX_AUDIO_UPLOAD_BYTES = 100 * 1024 * 1024


class DirectorPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    director_plan: dict[str, Any]
    set_name: str
    character_by_actor: dict[str, str]
    projection: dict[str, Any]
    default_scale: float = 1.0
    look_duration: float = 0.18
    expression_duration: float = 0.28


class VerifiedDirectorPreviewRequest(DirectorPreviewRequest):
    bible_id: str = Field(min_length=1)
    asset_manifest_revision: int = Field(ge=1)


class SaveNativeProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    script: dict[str, Any]
    expected_revision: int = Field(ge=0)


class AssetManifestBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bible_id: str = Field(min_length=1)
    mappings: list[dict[str, str]] = Field(default_factory=list)


class AssetManifestVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bible_id: str = Field(min_length=1)
    manifest: dict[str, Any]


class AssetManifestSaveRequest(AssetManifestVerifyRequest):
    expected_revision: int = Field(ge=0)



class SaveNativeSeriesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    series: dict[str, Any]
    expected_revision: int = Field(ge=0)


class CreateNativeEpisodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    episode_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    title: str = Field(default="", max_length=240)


class DirectorEpisodeImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    director_plan: dict[str, Any]
    set_name: str = Field(min_length=1, max_length=160)
    character_by_actor: dict[str, str]
    projection: dict[str, Any]
    expected_revision: int = Field(ge=0)
    default_scale: float = Field(default=1.0, gt=0)
    look_duration: float = Field(default=0.18, gt=0, le=10)
    expression_duration: float = Field(default=0.28, gt=0, le=10)


class DirectorSequenceImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    director_plans: list[dict[str, Any]] = Field(min_length=1, max_length=500)
    approved_shot_ids: list[str] = Field(min_length=1, max_length=500)
    set_name: str = Field(min_length=1, max_length=160)
    character_by_actor: dict[str, str]
    projection: dict[str, Any]
    expected_revision: int = Field(ge=0)
    default_scale: float = Field(default=1.0, gt=0)
    look_duration: float = Field(default=0.18, gt=0, le=10)
    expression_duration: float = Field(default=0.28, gt=0, le=10)




class RegisterDialogueLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line: DialogueLine


class RegisterSpeechTakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    take: SpeechTake


class ReviewSpeechTakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern=r"^(approved|rejected)$")
    expected_revision: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=2000)


class SpeechLipSyncImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_id: str = Field(min_length=1, max_length=160)
    take_id: str = Field(min_length=1, max_length=160)
    take_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    shot_id: str = Field(min_length=1, max_length=160)
    actor_id: str = Field(min_length=1, max_length=160)
    expected_revision: int = Field(ge=0)
    replace_existing_mouth_keys: bool = False


class SaveNativeEpisodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    script: dict[str, Any]
    expected_revision: int = Field(ge=0)


class SaveNativeEpisodeAudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audio_project: dict[str, Any]
    expected_revision: int = Field(ge=0)


class PatchNativeEpisodeAudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operations: list[dict[str, Any]] = Field(min_length=1, max_length=200)
    expected_revision: int = Field(ge=0)


class RestoreNativeEpisodeAudioHistoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)


class PatchNativeEpisodeTimelineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)
    operations: list[dict[str, Any]] = Field(min_length=1, max_length=200)


def _series(request: Request, series_id: str, principal: ExecutionPrincipal, *, write=False):
    if principal.project_id != series_id:
        raise HTTPException(status_code=403, detail="CelStudio Series is outside the authenticated project scope")
    scope = "scripts:write" if write else "scripts:read"
    if scope not in principal.scopes:
        raise HTTPException(status_code=403, detail=f"missing required scope: {scope}")
    adapter = getattr(request.app.state, "celstudio_adapter", None)
    if adapter is None:
        raise HTTPException(status_code=503, detail="CelStudio Series runtime is not configured")
    workspace_provider = getattr(request.app.state, "celstudio_workspace_provider", None)
    if workspace_provider is not None:
        try:
            principal_resolver = getattr(workspace_provider, "resolve_principal_series", None)
            if callable(principal_resolver):
                root = principal_resolver(principal)
            else:
                # Backward-compatible desktop provider contract. Cloud providers
                # must implement principal-aware resolution to enforce tenant scope.
                root = workspace_provider.resolve_series(series_id)
        except SeriesWorkspaceNotFound as exc:
            raise HTTPException(status_code=404, detail="CelStudio Series not found") from exc
    else:
        # Backward-compatible fallback for older desktop configurations.
        series_map = getattr(request.app.state, "celstudio_series", None)
        if not isinstance(series_map, dict):
            raise HTTPException(status_code=503, detail="CelStudio Series workspace provider is not configured")
        root = series_map.get(series_id)
        if root is None:
            raise HTTPException(status_code=404, detail="CelStudio Series not found")
    return adapter, root


@series_router.get("/{series_id}")
def load_series(series_id: str, request: Request,
                principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, root = _series(request, series_id, principal)
    try:
        result = adapter.load_series(root)
        return {"series": result["series"], "revision": result["revision"]}
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.put("/{series_id}")
def save_series(series_id: str, payload: SaveNativeSeriesRequest, request: Request,
                principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, root = _series(request, series_id, principal, write=True)
    try:
        result = adapter.save_series(root, payload.series, expected_revision=payload.expected_revision)
        return {"series": result["series"], "revision": result["revision"]}
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.get("/{series_id}/episodes")
def list_series_episodes(series_id: str, request: Request,
                         principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, root = _series(request, series_id, principal)
    try:
        return {"episodes": adapter.list_episodes(root)}
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.post("/{series_id}/episodes", status_code=201)
def create_series_episode(series_id: str, payload: CreateNativeEpisodeRequest, request: Request,
                          principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, root = _series(request, series_id, principal, write=True)
    try:
        result = adapter.create_episode(root, payload.episode_id, payload.title)
        return {"script": result["script"], "stored_script": result["stored_script"],
                "revision": result["revision"]}
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.get("/{series_id}/episodes/{episode_id}")
def load_series_episode(series_id: str, episode_id: str, request: Request,
                        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, root = _series(request, series_id, principal)
    try:
        result = adapter.load_episode(root, episode_id)
        return {"script": result["script"], "stored_script": result["stored_script"],
                "revision": result["revision"]}
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.post("/{series_id}/episodes/{episode_id}/director-import")
def import_director_plan_to_series_episode(
    series_id: str, episode_id: str, payload: DirectorEpisodeImportRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Commit one approved Director shot after bridge and native validation."""
    adapter, root = _series(request, series_id, principal, write=True)
    try:
        mapping = CelStudioDirectorMapping(
            set_name=payload.set_name,
            character_by_actor=payload.character_by_actor,
            projection=CelStudioProjection(**payload.projection),
            default_scale=payload.default_scale,
            look_duration=payload.look_duration,
            expression_duration=payload.expression_duration,
        )
        return import_director_plan_into_episode(
            payload.director_plan, adapter, root, episode_id, mapping,
            expected_revision=payload.expected_revision,
        )
    except DirectorEpisodeImportRejected as exc:
        detail = exc.args[0] if exc.args else str(exc)
        if isinstance(detail, str) and "revision conflict" in detail:
            raise HTTPException(status_code=409, detail=detail) from exc
        raise HTTPException(status_code=422, detail=detail) from exc
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.post("/{series_id}/episodes/{episode_id}/director-sequence-import")
def import_director_sequence_to_series_episode(
    series_id: str, episode_id: str, payload: DirectorSequenceImportRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Atomically commit every explicitly approved coverage shot in one revision."""
    adapter, root = _series(request, series_id, principal, write=True)
    try:
        mapping = CelStudioDirectorMapping(
            set_name=payload.set_name,
            character_by_actor=payload.character_by_actor,
            projection=CelStudioProjection(**payload.projection),
            default_scale=payload.default_scale,
            look_duration=payload.look_duration,
            expression_duration=payload.expression_duration,
        )
        return import_director_sequence_into_episode(
            payload.director_plans, payload.approved_shot_ids, adapter, root,
            episode_id, mapping, expected_revision=payload.expected_revision,
        )
    except DirectorEpisodeImportRejected as exc:
        detail = exc.args[0] if exc.args else str(exc)
        if isinstance(detail, str) and "revision conflict" in detail:
            raise HTTPException(status_code=409, detail=detail) from exc
        raise HTTPException(status_code=422, detail=detail) from exc
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.get("/{series_id}/episodes/{episode_id}/shots/{shot_id}/frame")
def render_series_episode_frame(
    series_id: str, episode_id: str, shot_id: str, request: Request,
    t: float = 0.0, width: int | None = None,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    renderer = getattr(adapter, "render_episode_frame", None)
    if not callable(renderer):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no Episode frame renderer")
    try:
        png = renderer(root, episode_id, shot_id, t, width)
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.post("/{series_id}/episodes/{episode_id}/export")
def export_series_episode_video(
    series_id: str, episode_id: str, request: Request,
    width: int | None = None, include_audio: bool = True,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Export a complete native Episode to MP4 without requiring any AI provider."""
    adapter, root = _series(request, series_id, principal)
    exporter = getattr(adapter, "render_episode_video", None)
    try:
        result = (
            exporter(root, episode_id, width=width, include_audio=include_audio)
            if callable(exporter)
            else render_episode_video(adapter, root, episode_id, width=width, include_audio=include_audio)
        )
        path = Path(result["file"]).resolve()
        episode_root = (Path(root) / "episodes" / episode_id).resolve()
        if episode_root not in path.parents or not path.is_file() or path.suffix.lower() != ".mp4":
            raise NativeEpisodeExportError("Export produced an invalid Episode-owned file")
        return FileResponse(path, media_type="video/mp4", filename=result["filename"],
                            headers={"X-CineStage-Frames": str(result["frames"]),
                                     "X-CineStage-FPS": str(result["fps"])})
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.get("/{series_id}/intelligence")
def get_series_celstudio_intelligence(
    series_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Expose evidence-backed native capabilities to AI/editor clients."""
    adapter, _root = _series(request, series_id, principal)
    try:
        return build_celstudio_intelligence(adapter)
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.get("/{series_id}/action-catalogue")
def get_series_action_catalogue(series_id: str, request: Request,
                               principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, _root = _series(request, series_id, principal)
    try:
        return adapter.action_catalogue()
    except Exception as exc:
        raise _translate(exc)


@series_router.get("/{series_id}/episodes/{episode_id}/timeline")
def load_series_episode_timeline(
    series_id: str, episode_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    try:
        return adapter.compile_episode_timeline(root, episode_id)
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.patch("/{series_id}/episodes/{episode_id}/timeline")
def patch_series_episode_timeline(
    series_id: str, episode_id: str, payload: PatchNativeEpisodeTimelineRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal, write=True)
    try:
        return adapter.patch_episode_timeline(
            root, episode_id, payload.operations, expected_revision=payload.expected_revision
        )
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.put("/{series_id}/episodes/{episode_id}")
def save_series_episode(series_id: str, episode_id: str, payload: SaveNativeEpisodeRequest,
                        request: Request,
                        principal: ExecutionPrincipal = Depends(require_execution_principal)):
    adapter, root = _series(request, series_id, principal, write=True)
    try:
        result = adapter.save_episode(root, episode_id, payload.script,
                                      expected_revision=payload.expected_revision)
        return _serialize(result)
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.post("/{series_id}/episodes/{episode_id}/audio/media", status_code=201)
async def import_series_episode_audio_media(
    series_id: str, episode_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Stream an audio upload into a temporary file, then normalize it inside the Episode workspace."""
    adapter, root = _series(request, series_id, principal, write=True)
    importer = getattr(adapter, "import_episode_audio_media", None)
    if not callable(importer):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native audio import API")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_AUDIO_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Audio upload exceeds the 100 MiB limit")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header") from None
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix="cinestage-audio-upload-", suffix=".upload", delete=False) as handle:
            temporary = handle.name
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > MAX_AUDIO_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Audio upload exceeds the 100 MiB limit")
                handle.write(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="Audio upload is empty")
        media = importer(root, episode_id, temporary)
        return {"media": media}
    except HTTPException:
        raise
    except Exception as exc:
        raise _translate(exc) from exc
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


@series_router.patch("/{series_id}/episodes/{episode_id}/audio")
def edit_series_episode_audio(
    series_id: str, episode_id: str, payload: PatchNativeEpisodeAudioRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Apply native audio timeline edits atomically using stable track/clip IDs."""
    adapter, root = _series(request, series_id, principal, write=True)
    editor = getattr(adapter, "edit_episode_audio", None)
    if not callable(editor):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native audio editing API")
    try:
        return editor(root, episode_id, payload.operations,
                      expected_revision=payload.expected_revision)
    except Exception as exc:
        if exc.__class__.__name__ == "AudioProjectError" and "revision conflict" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.post("/{series_id}/episodes/{episode_id}/audio/history/{direction}")
def restore_series_episode_audio_history(
    series_id: str, episode_id: str, direction: str,
    payload: RestoreNativeEpisodeAudioHistoryRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Undo or redo an audio edit as a new revision, with bounded project history."""
    if direction not in {"undo", "redo"}:
        raise HTTPException(status_code=404, detail="Audio history direction must be undo or redo")
    adapter, root = _series(request, series_id, principal, write=True)
    restore = getattr(adapter, "restore_episode_audio_history", None)
    if not callable(restore):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native audio history API")
    try:
        return restore(root, episode_id, direction, expected_revision=payload.expected_revision)
    except Exception as exc:
        if exc.__class__.__name__ == "AudioProjectError" and "revision conflict" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if exc.__class__.__name__ == "AudioProjectError" and "nothing to " in str(exc):
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.get("/{series_id}/episodes/{episode_id}/audio/media")
def stream_series_episode_audio_media(
    series_id: str, episode_id: str, request: Request,
    media_path: str,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Stream an Episode-owned WAV with single-byte-range support for browser seeking."""
    adapter, root = _series(request, series_id, principal)
    resolver = getattr(adapter, "episode_audio_media_path", None)
    if not callable(resolver):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native audio media reader")
    try:
        media_file = resolver(root, episode_id, media_path)
        size = media_file.stat().st_size
        if size <= 0:
            raise HTTPException(status_code=404, detail="Audio media is empty")
        start, end, status_code = 0, size - 1, 200
        range_header = request.headers.get("range")
        if range_header:
            import re
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match or (not match.group(1) and not match.group(2)):
                raise HTTPException(status_code=416, detail="Invalid byte range",
                                    headers={"Content-Range": f"bytes */{size}"})
            first, last = match.groups()
            if not first:
                suffix_length = int(last)
                if suffix_length <= 0:
                    raise HTTPException(status_code=416, detail="Invalid byte range",
                                        headers={"Content-Range": f"bytes */{size}"})
                start = max(0, size - suffix_length)
            else:
                start = int(first)
                end = min(size - 1, int(last)) if last else size - 1
            if start >= size or end < start:
                raise HTTPException(status_code=416, detail="Byte range is not satisfiable",
                                    headers={"Content-Range": f"bytes */{size}"})
            status_code = 206
        length = end - start + 1

        def chunks():
            with media_file.open("rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining:
                    chunk = handle.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            "Cache-Control": "private, no-store",
            "Content-Disposition": "inline",
        }
        if status_code == 206:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        return StreamingResponse(chunks(), status_code=status_code,
                                 media_type="audio/wav", headers=headers)
    except HTTPException:
        raise
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.get("/{series_id}/episodes/{episode_id}/audio/waveform")
def get_series_episode_audio_waveform(
    series_id: str, episode_id: str, request: Request,
    media_path: str, buckets: int = 1000,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Return bounded native waveform peak data for an Episode-owned audio asset."""
    adapter, root = _series(request, series_id, principal)
    reader = getattr(adapter, "episode_audio_waveform", None)
    if not callable(reader):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native waveform API")
    if not 1 <= buckets <= 4096:
        raise HTTPException(status_code=422, detail="buckets must be between 1 and 4096")
    try:
        return reader(root, episode_id, media_path, buckets=buckets)
    except Exception as exc:
        raise _translate(exc) from exc




@series_router.post("/{series_id}/dialogue-lines", status_code=201)
def register_series_dialogue_line(
    series_id: str, payload: RegisterDialogueLineRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Register immutable screenplay dialogue under trusted project identity."""
    if principal.project_id != series_id:
        raise HTTPException(status_code=403, detail="Dialogue line is outside the authenticated project scope")
    if "dialogue:write" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: dialogue:write")
    store = getattr(request.app.state, "dialogue_line_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Authoritative dialogue line store is not configured")
    try:
        record = store.register(
            payload.line, tenant_id=principal.tenant_id,
            project_id=principal.project_id, created_by=principal.user_id,
        )
        return {key: value for key, value in record.items() if key != "line"} | {
            "line": record["line"].model_dump(mode="json")
        }
    except DialogueLineConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@series_router.post("/{series_id}/speech-media", status_code=201)
async def upload_series_speech_media(
    series_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Upload raw audio bytes; the server computes the immutable content digest."""
    if principal.project_id != series_id:
        raise HTTPException(status_code=403, detail="Speech media is outside the authenticated project scope")
    if "speech:write" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: speech:write")
    store = getattr(request.app.state, "speech_media_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Trusted speech media store is not configured")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_AUDIO_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Speech media exceeds upload limit")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc
    body = await request.body()
    if len(body) > MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Speech media exceeds upload limit")
    try:
        return store.put_bytes(body)
    except SpeechMediaError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@series_router.post("/{series_id}/speech-takes", status_code=201)
def register_series_speech_take(
    series_id: str, payload: RegisterSpeechTakeRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Register an immutable take; client review state is reset to needs_review."""
    if principal.project_id != series_id:
        raise HTTPException(status_code=403, detail="Speech take is outside the authenticated project scope")
    if "speech:write" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: speech:write")
    store = getattr(request.app.state, "speech_review_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Authoritative speech review store is not configured")
    dialogue_store = getattr(request.app.state, "dialogue_line_store", None)
    if dialogue_store is None:
        raise HTTPException(status_code=503, detail="Authoritative dialogue line store is not configured")
    media_store = getattr(request.app.state, "speech_media_store", None)
    if media_store is None:
        raise HTTPException(status_code=503, detail="Trusted speech media store is not configured")
    if "dialogue:read" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: dialogue:read")
    try:
        dialogue_store.get(
            payload.take.line_id, tenant_id=principal.tenant_id, project_id=principal.project_id,
        )
        # Never trust a client-supplied digest: resolve and re-hash the stored bytes.
        media_store.read_verified(
            payload.take.media_uri, expected_sha256=payload.take.content_sha256,
        )
        record = store.register(payload.take, tenant_id=principal.tenant_id, project_id=principal.project_id)
        return {key: value for key, value in record.items() if key != "take"} | {"take": record["take"].model_dump(mode="json")}
    except DialogueLineNotFound as exc:
        raise HTTPException(status_code=404, detail="Dialogue line not found") from exc
    except SpeechReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SpeechMediaError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@series_router.post("/{series_id}/speech-takes/{take_id}/review")
def review_series_speech_take(
    series_id: str, take_id: str, payload: ReviewSpeechTakeRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Record an authenticated, revision-checked human review decision."""
    if principal.project_id != series_id:
        raise HTTPException(status_code=403, detail="Speech take is outside the authenticated project scope")
    if "speech:review" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: speech:review")
    store = getattr(request.app.state, "speech_review_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Authoritative speech review store is not configured")
    try:
        record = store.review(
            take_id, tenant_id=principal.tenant_id, project_id=principal.project_id,
            reviewer_user_id=principal.user_id, decision=payload.decision,
            expected_revision=payload.expected_revision, note=payload.note,
        )
        return {key: value for key, value in record.items() if key != "take"} | {"take": record["take"].model_dump(mode="json")}
    except SpeechReviewNotFound as exc:
        raise HTTPException(status_code=404, detail="Speech take not found") from exc
    except SpeechReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@series_router.post("/{series_id}/episodes/{episode_id}/speech-lipsync-import")
def import_speech_lipsync_to_series_episode(
    series_id: str, episode_id: str, payload: SpeechLipSyncImportRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Commit explicit SpeechTake alignment as native Puppet mouth keys."""
    adapter, root = _series(request, series_id, principal, write=True)
    store = getattr(request.app.state, "speech_review_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Authoritative speech review store is not configured")
    if "speech:read" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required scope: speech:read")
    try:
        dialogue_store = getattr(request.app.state, "dialogue_line_store", None)
        if dialogue_store is None:
            raise HTTPException(status_code=503, detail="Authoritative dialogue line store is not configured")
        if "dialogue:read" not in principal.scopes:
            raise HTTPException(status_code=403, detail="missing required scope: dialogue:read")
        approved_take = store.get_approved_take(
            payload.take_id, tenant_id=principal.tenant_id, project_id=principal.project_id,
        )
        media_store = getattr(request.app.state, "speech_media_store", None)
        if media_store is None:
            raise HTTPException(status_code=503, detail="Trusted speech media store is not configured")
        media_store.read_verified(
            approved_take.media_uri, expected_sha256=approved_take.content_sha256,
        )
        if approved_take.content_sha256 != payload.take_content_sha256:
            raise SpeechReviewConflict("submitted take content does not match the server-registered take")
        authoritative_line = dialogue_store.get(
            payload.line_id, tenant_id=principal.tenant_id, project_id=principal.project_id,
        )
        if approved_take.line_id != authoritative_line.line_id:
            raise SpeechReviewConflict("approved speech take is not bound to the authoritative dialogue line")
        return import_speech_take_lipsync_into_episode(
            authoritative_line, approved_take, adapter, root, episode_id,
            shot_id=payload.shot_id,
            actor_id=payload.actor_id,
            expected_revision=payload.expected_revision,
            replace_existing_mouth_keys=payload.replace_existing_mouth_keys,
        )
    except (SpeechReviewNotFound, DialogueLineNotFound) as exc:
        raise HTTPException(status_code=404, detail="Speech take or dialogue line not found") from exc
    except (SpeechReviewConflict, DialogueLineConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SpeechMediaError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SpeechLipSyncImportRejected as exc:
        detail = str(exc)
        if "revision conflict" in detail:
            raise HTTPException(status_code=409, detail=detail) from exc
        raise HTTPException(status_code=422, detail=detail) from exc
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.get("/{series_id}/episodes/{episode_id}/audio")
def load_series_episode_audio(
    series_id: str, episode_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    loader = getattr(adapter, "load_episode_audio", None)
    if not callable(loader):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native audio project API")
    try:
        return loader(root, episode_id)
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.put("/{series_id}/episodes/{episode_id}/audio")
def save_series_episode_audio(
    series_id: str, episode_id: str, payload: SaveNativeEpisodeAudioRequest,
    request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal, write=True)
    saver = getattr(adapter, "save_episode_audio", None)
    if not callable(saver):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no native audio project API")
    try:
        return saver(
            root, episode_id, payload.audio_project,
            expected_revision=payload.expected_revision,
        )
    except Exception as exc:
        if exc.__class__.__name__ == "AudioProjectError" and "revision conflict" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc


@series_router.get("/{series_id}/library")
def catalogue_series_library(
    series_id: str, request: Request, q: str = "", kind: str | None = None,
    used: bool | None = None, episode: str | None = None,
    limit: int = 200, offset: int = 0,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    try:
        return adapter.series_library_catalogue(
            root, q=q, kind=kind, used=used, episode=episode, limit=limit, offset=offset
        )
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.get("/{series_id}/library/usage")
def get_series_library_usage(
    series_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    try:
        return {"usage": adapter.series_library_usage(root)}
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.get("/{series_id}/library/validate")
def validate_series_library(
    series_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    try:
        errors = adapter.validate_series_library(root)
        return {"valid": not errors, "errors": [
            {"path": getattr(error, "path", ""), "message": str(error)} for error in errors
        ]}
    except Exception as exc:
        raise _translate(exc) from exc


@series_router.get("/{series_id}/library/{kind}/{asset_id}/usage")
def get_series_asset_usage(
    series_id: str, kind: str, asset_id: str, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    adapter, root = _series(request, series_id, principal)
    try:
        return {"kind": kind, "asset_id": asset_id,
                "usage": adapter.series_asset_usage(root, kind, asset_id)}
    except Exception as exc:
        raise _translate(exc) from exc


def _adapter(request: Request):
    adapter = getattr(request.app.state, "celstudio_adapter", None)
    projects = getattr(request.app.state, "celstudio_projects", None)
    if adapter is None or not isinstance(projects, dict):
        raise HTTPException(status_code=503, detail="CelStudio native runtime is not configured")
    return adapter, projects


def _project(adapter, projects, project_id: str):
    root = projects.get(project_id)
    if root is None:
        raise HTTPException(status_code=404, detail="CelStudio project not found")
    return root


def _serialize(result):
    data = {"root": str(result.root), "script": result.script}
    revision = getattr(result, "revision", None)
    if revision is not None:
        data["revision"] = revision
    stored_script = getattr(result, "stored_script", None)
    if stored_script is not None:
        data["stored_script"] = stored_script
    film, film_path = getattr(result, "film", None), getattr(result, "film_path", None)
    if film is not None:
        data["film"] = film
    if film_path is not None:
        data["film_path"] = str(film_path)
    return data


def _translate(exc: Exception):
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (NativeCelStudioUnavailable,)):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, (TypeError, ValueError)):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, NativeCelStudioRenderError):
        return HTTPException(status_code=500, detail=str(exc))
    raise exc



def _authorized_asset_bible(request: Request, project_id: str, bible_id: str,
                            principal: ExecutionPrincipal):
    if principal.project_id != project_id:
        raise HTTPException(status_code=403, detail="CelStudio project is outside the authenticated project scope")
    if "assets:read" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required asset scope: assets:read")
    repository = getattr(request.app.state, "asset_bible_repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="Asset Bible repository is not configured")
    try:
        return repository.get(
            tenant_id=principal.tenant_id,
            project_id=principal.project_id,
            bible_id=bible_id,
        )
    except AssetBibleNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Asset Bible not found") from exc


@router.post("/{project_id}/asset-manifest")
def build_asset_manifest(
    project_id: str, payload: AssetManifestBuildRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Build a portable pin manifest from trusted project files and an authorized Asset Bible."""
    adapter, projects = _adapter(request)
    bible = _authorized_asset_bible(request, project_id, payload.bible_id, principal)
    try:
        root = _project(adapter, projects, project_id)
        script = adapter.load(root).script
        mappings = [CelStudioAssetMapping(**item) for item in payload.mappings]
        manifest = build_celstudio_asset_manifest(
            bible, root, script, mappings, native_adapter=adapter
        )
        return {"valid": True, "manifest": manifest.to_dict(), "findings": []}
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/asset-manifest/verify")
def verify_asset_manifest(
    project_id: str, payload: AssetManifestVerifyRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Verify submitted pins against the authenticated Bible and trusted native project."""
    adapter, projects = _adapter(request)
    bible = _authorized_asset_bible(request, project_id, payload.bible_id, principal)
    try:
        root = _project(adapter, projects, project_id)
        script = adapter.load(root).script
        manifest = CelStudioAssetManifest.from_dict(payload.manifest)
        findings = verify_celstudio_asset_manifest(manifest, bible, root, script)
        native_diagnostics = adapter.validate(root, script)
        if native_diagnostics:
            from .asset_sync import CelStudioAssetFinding
            findings = findings + (CelStudioAssetFinding(
                "celstudio.native_project_validation_failed", "error", None, None,
                f"Native CelStudio compiler reported {len(native_diagnostics)} project diagnostic(s).",
            ),)
        return {
            "valid": not findings,
            "findings": [
                {"code": f.code, "severity": f.severity, "asset_id": f.asset_id,
                 "target_id": f.target_id, "message": f.message}
                for f in findings
            ],
        }
    except Exception as exc:
        raise _translate(exc) from exc

@router.post("/{project_id}/asset-manifest/save")
def save_asset_manifest(
    project_id: str, payload: AssetManifestSaveRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Persist a verified manifest as a new immutable repository revision."""
    adapter, projects = _adapter(request)
    if principal.project_id != project_id:
        raise HTTPException(status_code=403, detail="CelStudio project is outside the authenticated project scope")
    if "assets:write" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required asset scope: assets:write")
    repository = getattr(request.app.state, "celstudio_asset_manifest_repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="CelStudio asset manifest repository is not configured")
    bible = _authorized_asset_bible(request, project_id, payload.bible_id, principal)
    try:
        root = _project(adapter, projects, project_id)
        script = adapter.load(root).script
        manifest = CelStudioAssetManifest.from_dict(payload.manifest)
        findings = verify_celstudio_asset_manifest(manifest, bible, root, script)
        diagnostics = adapter.validate(root, script)
        if diagnostics:
            from .asset_sync import CelStudioAssetFinding
            findings = findings + (CelStudioAssetFinding(
                "celstudio.native_project_validation_failed", "error", None, None,
                f"Native CelStudio compiler reported {len(diagnostics)} project diagnostic(s).",
            ),)
        if findings:
            return {"saved": False, "valid": False, "findings": [
                {"code": f.code, "severity": f.severity, "asset_id": f.asset_id,
                 "target_id": f.target_id, "message": f.message} for f in findings
            ]}
        stored = repository.save(
            manifest, tenant_id=principal.tenant_id, project_id=principal.project_id,
            celstudio_project_id=project_id, expected_revision=payload.expected_revision,
        )
        return {"saved": True, "repository_revision": stored.repository_revision,
                "manifest": stored.manifest.to_dict()}
    except CelStudioAssetManifestConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/{project_id}/asset-manifest")
def get_asset_manifest(
    project_id: str, request: Request, revision: int | None = None,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Load current or historical manifest within the authenticated project scope."""
    if principal.project_id != project_id:
        raise HTTPException(status_code=403, detail="CelStudio project is outside the authenticated project scope")
    if "assets:read" not in principal.scopes:
        raise HTTPException(status_code=403, detail="missing required asset scope: assets:read")
    repository = getattr(request.app.state, "celstudio_asset_manifest_repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="CelStudio asset manifest repository is not configured")
    try:
        stored = repository.get(
            tenant_id=principal.tenant_id, project_id=principal.project_id,
            celstudio_project_id=project_id, revision=revision,
        )
        return {"repository_revision": stored.repository_revision,
                "manifest": stored.manifest.to_dict()}
    except CelStudioAssetManifestNotFoundError as exc:
        raise HTTPException(status_code=404, detail="CelStudio asset manifest revision not found") from exc


@router.get("/{project_id}")
def load_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.load(_project(adapter, projects, project_id)))
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/{project_id}/raw")
def load_raw_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.load_raw(_project(adapter, projects, project_id)))
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/validate")
def validate_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        errors = adapter.validate(_project(adapter, projects, project_id))
        return {"valid": not errors, "errors": errors}
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/compile")
def compile_project(project_id: str, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.compile(_project(adapter, projects, project_id)))
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/{project_id}/shots/{shot_id}/frame")
def render_frame(project_id: str, shot_id: str, request: Request,
                 t: float = 0.0, width: int | None = None):
    """Return one PNG frame rendered by CelStudio's native Stage/Puppet compositor."""
    adapter, projects = _adapter(request)
    renderer = getattr(adapter, "render_frame", None)
    if not callable(renderer):
        raise HTTPException(status_code=503, detail="Configured CelStudio adapter has no frame renderer")
    try:
        png = renderer(_project(adapter, projects, project_id), shot_id, t, width)
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise _translate(exc) from exc


@router.post("/{project_id}/director-preview")
def preview_director_plan(project_id: str, payload: DirectorPreviewRequest, request: Request):
    """Compile a DirectorPlan into an unsaved native CelStudio screenplay preview."""
    adapter, projects = _adapter(request)
    try:
        root = _project(adapter, projects, project_id)
        base = adapter.load(root).script
        mapping = CelStudioDirectorMapping(
            set_name=payload.set_name,
            character_by_actor=payload.character_by_actor,
            projection=CelStudioProjection(**payload.projection),
            default_scale=payload.default_scale,
            look_duration=payload.look_duration,
            expression_duration=payload.expression_duration,
        )
        result = compile_director_to_celstudio_script(
            payload.director_plan, base, mapping, native_adapter=adapter, project_root=root
        )
        native_diagnostics = adapter.validate(root, result.script)
        return {"script": result.script, "findings": list(result.findings),
                "native_validation": native_diagnostics, "native_valid": not native_diagnostics, "saved": False}
    except Exception as exc:
        raise _translate(exc) from exc



@router.post("/{project_id}/director-preview-verified")
def preview_director_plan_with_asset_pins(
    project_id: str, payload: VerifiedDirectorPreviewRequest, request: Request,
    principal: ExecutionPrincipal = Depends(require_execution_principal),
):
    """Refuse native preview unless Asset Bible and CelStudio asset pins still match."""
    adapter, projects = _adapter(request)
    bible = _authorized_asset_bible(request, project_id, payload.bible_id, principal)
    try:
        root = _project(adapter, projects, project_id)
        base = adapter.load(root).script
        manifest_repository = getattr(request.app.state, "celstudio_asset_manifest_repository", None)
        if manifest_repository is None:
            raise HTTPException(status_code=503, detail="CelStudio asset manifest repository is not configured")
        try:
            stored_manifest = manifest_repository.get(
                tenant_id=principal.tenant_id,
                project_id=principal.project_id,
                celstudio_project_id=project_id,
                revision=payload.asset_manifest_revision,
            )
        except CelStudioAssetManifestNotFoundError as exc:
            raise HTTPException(status_code=404, detail="CelStudio asset manifest revision not found") from exc
        manifest = stored_manifest.manifest
        if manifest.bible_id != payload.bible_id:
            raise HTTPException(status_code=422, detail="requested Asset Bible does not match the pinned manifest")
        findings = verify_celstudio_asset_manifest(manifest, bible, root, base)
        findings = findings + validate_director_targets_against_manifest(
            manifest, set_name=payload.set_name,
            character_by_actor=payload.character_by_actor,
        )
        native_diagnostics = adapter.validate(root, base)
        if native_diagnostics:
            from .asset_sync import CelStudioAssetFinding
            findings = findings + (CelStudioAssetFinding(
                "celstudio.native_project_validation_failed", "error", None, None,
                f"Native CelStudio compiler reported {len(native_diagnostics)} project diagnostic(s).",
            ),)
        if findings:
            return {
                "saved": False, "preview_blocked": True,
                "findings": [
                    {"code": f.code, "severity": f.severity, "asset_id": f.asset_id,
                     "target_id": f.target_id, "message": f.message}
                    for f in findings
                ],
            }
        mapping = CelStudioDirectorMapping(
            set_name=payload.set_name,
            character_by_actor=payload.character_by_actor,
            projection=CelStudioProjection(**payload.projection),
            default_scale=payload.default_scale,
            look_duration=payload.look_duration,
            expression_duration=payload.expression_duration,
        )
        result = compile_director_to_celstudio_script(
            payload.director_plan, base, mapping, native_adapter=adapter, project_root=root
        )
        diagnostics = adapter.validate(root, result.script)
        return {
            "script": result.script, "findings": list(result.findings),
            "native_validation": diagnostics, "native_valid": not diagnostics,
            "saved": False, "preview_blocked": False,
        }
    except Exception as exc:
        raise _translate(exc) from exc


@router.put("/{project_id}")
def save_project(project_id: str, payload: SaveNativeProjectRequest, request: Request):
    adapter, projects = _adapter(request)
    try:
        return _serialize(adapter.save(
            _project(adapter, projects, project_id), payload.script,
            expected_revision=payload.expected_revision
        ))
    except Exception as exc:
        if exc.__class__.__name__ == "ScriptError":
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _translate(exc) from exc
