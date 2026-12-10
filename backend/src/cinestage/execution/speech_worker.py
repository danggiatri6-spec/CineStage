"""Durable worker orchestration for provider-neutral speech generation."""
from __future__ import annotations

import asyncio
from typing import Any

from cinestage.editorial.dialogue import DialogueLine, SpeechTake, VoiceProfile
from cinestage.execution.speech import (
    SpeechGenerationError,
    SpeechProvider,
    generate_dialogue_take,
)
from cinestage.execution.speech_store import (
    SQLiteSpeechGenerationStore,
    SpeechJobStateError,
)


class SpeechJobFailed(SpeechGenerationError):
    """A previously recorded generation job failed and needs an explicit retry key."""


async def _renew_while_running(
    store: SQLiteSpeechGenerationStore,
    *,
    job_id: str,
    lease_token: str,
    lost: asyncio.Event,
) -> None:
    interval = max(1.0, store.lease_seconds / 3)
    while True:
        await asyncio.sleep(interval)
        if not store.renew_lease(job_id=job_id, lease_token=lease_token):
            lost.set()
            return


async def run_durable_speech_generation(
    provider: SpeechProvider,
    line: DialogueLine,
    voice: VoiceProfile,
    *,
    store: SQLiteSpeechGenerationStore,
    tenant_id: str,
    project_id: str,
    idempotency_key: str,
    required_controls: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Create/get, lease, synthesize, and persist a take.

    Returns status='in_progress' when another worker owns a live lease. Provider
    idempotency is passed through unchanged to protect the crash-after-submit
    window; exactly-once billing still depends on the provider's own guarantee.
    """
    request_digest = store.request_digest({
        "line": line.model_dump(mode="json"),
        "voice": voice.model_dump(mode="json"),
        "required_controls": sorted(set(required_controls)),
        "provider_capabilities": provider.capabilities.model_dump(mode="json"),
    })
    job = store.create_or_get(
        tenant_id=tenant_id,
        project_id=project_id,
        idempotency_key=idempotency_key,
        request_sha256=request_digest,
    )
    if job["status"] == "succeeded":
        take = store.take_from_job(job)
        if take is None:
            raise SpeechJobStateError("succeeded speech job has no persisted take")
        return {"job_id": job["job_id"], "status": "succeeded", "take": take, "reused": True}
    if job["status"] == "failed":
        raise SpeechJobFailed(job.get("error") or "speech job previously failed")
    claim = store.claim(job["job_id"])
    if claim is None:
        current = store.get(job["job_id"])
        if current and current["status"] == "succeeded":
            take = store.take_from_job(current)
            if take is None:
                raise SpeechJobStateError("succeeded speech job has no persisted take")
            return {"job_id": current["job_id"], "status": "succeeded", "take": take, "reused": True}
        if current and current["status"] == "failed":
            raise SpeechJobFailed(current.get("error") or "speech job previously failed")
        return {"job_id": job["job_id"], "status": "in_progress", "take": None, "reused": True}

    lost = asyncio.Event()
    heartbeat = asyncio.create_task(_renew_while_running(
        store, job_id=job["job_id"], lease_token=claim["lease_token"], lost=lost,
    ))
    try:
        take = await generate_dialogue_take(
            provider, line, voice,
            idempotency_key=idempotency_key,
            required_controls=required_controls,
        )
        if lost.is_set():
            raise SpeechJobStateError("speech worker lost its lease during provider synthesis")
        completed = store.complete(
            job_id=job["job_id"], lease_token=claim["lease_token"], take=take,
        )
        return {"job_id": job["job_id"], "status": completed["status"], "take": take, "reused": False}
    except Exception as exc:
        if not lost.is_set():
            store.fail(
                job_id=job["job_id"],
                lease_token=claim["lease_token"],
                error=f"{type(exc).__name__}: {exc}",
            )
        raise
    finally:
        heartbeat.cancel()
        try:
            await heartbeat
        except asyncio.CancelledError:
            pass
