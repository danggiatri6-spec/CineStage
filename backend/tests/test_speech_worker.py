import asyncio

import pytest

from cinestage.editorial.dialogue import (
    ActingDirection,
    DialogueLine,
    SpeechProviderCapabilities,
    SpeechTake,
    TakeReviewStatus,
    VoiceProfile,
)
from cinestage.execution.speech_store import SQLiteSpeechGenerationStore, SpeechIdempotencyConflict
from cinestage.execution.speech_worker import run_durable_speech_generation


class WorkerFakeProvider:
    def __init__(self, *, gate=None):
        self.calls = 0
        self.started = asyncio.Event()
        self.gate = gate
        self._capabilities = SpeechProviderCapabilities(
            provider_id="worker-fake",
            locales=("zh-CN",),
            acting_controls=("emotion",),
            output_sample_rates=(48000,),
            output_formats=("wav",),
        )

    @property
    def capabilities(self):
        return self._capabilities

    async def synthesize(self, line, voice, *, idempotency_key):
        self.calls += 1
        self.started.set()
        if self.gate:
            await self.gate.wait()
        return SpeechTake(
            take_id=f"take-{self.calls}",
            line_id=line.line_id,
            media_uri="asset://speech/worker.wav",
            content_sha256="d" * 64,
            duration_samples=48000,
            sample_rate=48000,
            channels=1,
            provider_id="worker-fake",
            voice_profile_revision=voice.revision,
            review_status=TakeReviewStatus.NEEDS_REVIEW,
        )


def worker_request():
    voice = VoiceProfile(
        profile_id="voice-1", character_id="hero", revision=2,
        locale="zh-CN", voice_brief="Warm Mandarin",
    )
    line = DialogueLine(
        line_id="line-1", character_id="hero", text="别过来！",
        locale="zh-CN", voice_profile_id="voice-1",
        start_frame=0, end_frame=48,
        acting=ActingDirection(emotion="fear"),
    )
    return line, voice


def test_durable_worker_persists_take_and_reuses_idempotent_result(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "worker.sqlite3")
    provider = WorkerFakeProvider()
    line, voice = worker_request()

    first = asyncio.run(run_durable_speech_generation(
        provider, line, voice, store=store,
        tenant_id="tenant", project_id="project",
        idempotency_key="dialogue-line-1",
    ))
    second = asyncio.run(run_durable_speech_generation(
        provider, line, voice, store=store,
        tenant_id="tenant", project_id="project",
        idempotency_key="dialogue-line-1",
    ))
    assert first["status"] == "succeeded"
    assert second["status"] == "succeeded"
    assert second["reused"] is True
    assert provider.calls == 1


def test_durable_worker_reports_live_lease_as_in_progress(tmp_path):
    async def scenario():
        store = SQLiteSpeechGenerationStore(tmp_path / "worker.sqlite3")
        gate = asyncio.Event()
        provider = WorkerFakeProvider(gate=gate)
        line, voice = worker_request()
        first = asyncio.create_task(run_durable_speech_generation(
            provider, line, voice, store=store,
            tenant_id="tenant", project_id="project",
            idempotency_key="dialogue-line-1",
        ))
        await provider.started.wait()
        second = await run_durable_speech_generation(
            provider, line, voice, store=store,
            tenant_id="tenant", project_id="project",
            idempotency_key="dialogue-line-1",
        )
        assert second["status"] == "in_progress"
        gate.set()
        completed = await first
        assert completed["status"] == "succeeded"
        assert provider.calls == 1

    asyncio.run(scenario())


def test_durable_worker_rejects_same_key_for_changed_dialogue(tmp_path):
    store = SQLiteSpeechGenerationStore(tmp_path / "worker.sqlite3")
    provider = WorkerFakeProvider()
    line, voice = worker_request()
    asyncio.run(run_durable_speech_generation(
        provider, line, voice, store=store,
        tenant_id="tenant", project_id="project",
        idempotency_key="dialogue-line-1",
    ))
    changed = line.model_copy(update={"text": "现在离开！"})
    with pytest.raises(SpeechIdempotencyConflict):
        asyncio.run(run_durable_speech_generation(
            provider, changed, voice, store=store,
            tenant_id="tenant", project_id="project",
            idempotency_key="dialogue-line-1",
        ))
    assert provider.calls == 1
