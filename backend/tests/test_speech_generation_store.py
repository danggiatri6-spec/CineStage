import asyncio
from contextlib import closing

import pytest

from cinestage.editorial.dialogue import DialogueLine, SpeechTake, TakeReviewStatus, VoiceProfile
from cinestage.execution.speech import (
    SpeechJobInProgress, generate_dialogue_take_durable,
)
from cinestage.execution.speech_store import (
    SQLiteSpeechGenerationStore, SpeechIdempotencyConflict,
)


class DurableFakeProvider:
    def __init__(self):
        from cinestage.editorial.dialogue import SpeechProviderCapabilities
        self._capabilities = SpeechProviderCapabilities(
            provider_id="durable-fake", locales=("zh-CN",),
            supports_voice_selection=True, output_sample_rates=(48000,),
        )
        self.calls = 0

    @property
    def capabilities(self):
        return self._capabilities

    async def synthesize(self, line, voice, *, idempotency_key):
        self.calls += 1
        return SpeechTake(
            take_id=f"take-{self.calls}", line_id=line.line_id,
            media_uri="asset://speech/durable.wav", content_sha256="a" * 64,
            duration_samples=48000, sample_rate=48000, channels=1,
            provider_id=self.capabilities.provider_id,
            voice_profile_revision=voice.revision,
            review_status=TakeReviewStatus.NEEDS_REVIEW,
        )


def durable_request():
    voice = VoiceProfile(
        profile_id="voice-durable", character_id="hero", locale="zh-CN",
        voice_brief="Warm", revision=1,
    )
    line = DialogueLine(
        line_id="line-durable", character_id="hero", text="开始！",
        locale="zh-CN", voice_profile_id=voice.profile_id,
        start_frame=0, end_frame=24,
    )
    return line, voice


def test_durable_generation_replay_returns_persisted_take_without_second_provider_call(tmp_path):
    line, voice = durable_request()
    provider = DurableFakeProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    kwargs = dict(
        store=store, tenant_id="tenant-a", project_id="project-a",
        idempotency_key="dialogue-line-1-v1",
    )
    first = asyncio.run(generate_dialogue_take_durable(provider, line, voice, **kwargs))
    second = asyncio.run(generate_dialogue_take_durable(provider, line, voice, **kwargs))
    assert first == second
    assert provider.calls == 1


def test_durable_generation_rejects_idempotency_key_reuse_for_changed_request(tmp_path):
    line, voice = durable_request()
    provider = DurableFakeProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    kwargs = dict(
        store=store, tenant_id="tenant-a", project_id="project-a",
        idempotency_key="same-key",
    )
    asyncio.run(generate_dialogue_take_durable(provider, line, voice, **kwargs))
    changed = line.model_copy(update={"text": "另一句台词"})
    with pytest.raises(SpeechIdempotencyConflict):
        asyncio.run(generate_dialogue_take_durable(provider, changed, voice, **kwargs))
    assert provider.calls == 1


def test_durable_generation_reports_active_worker_lease(tmp_path):
    line, voice = durable_request()
    provider = DurableFakeProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    request = {
        "line": line.model_dump(mode="json"),
        "voice": voice.model_dump(mode="json"),
        "provider_id": provider.capabilities.provider_id,
        "required_controls": [],
    }
    job = store.create_or_get(
        tenant_id="tenant-a", project_id="project-a",
        idempotency_key="leased", request_sha256=store.request_digest(request),
    )
    assert store.claim(job["job_id"]) is not None
    with pytest.raises(SpeechJobInProgress):
        asyncio.run(generate_dialogue_take_durable(
            provider, line, voice, store=store, tenant_id="tenant-a",
            project_id="project-a", idempotency_key="leased",
        ))
    assert provider.calls == 0


def test_durable_generation_isolated_by_tenant_and_project(tmp_path):
    line, voice = durable_request()
    provider = DurableFakeProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3")
    for tenant, project in (("tenant-a", "project-a"), ("tenant-b", "project-a")):
        asyncio.run(generate_dialogue_take_durable(
            provider, line, voice, store=store, tenant_id=tenant,
            project_id=project, idempotency_key="same-key",
        ))
    assert provider.calls == 2


def test_store_renews_only_the_current_running_lease(tmp_path):
    line, voice = durable_request()
    provider = DurableFakeProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3", lease_seconds=10)
    request = {
        "line": line.model_dump(mode="json"),
        "voice": voice.model_dump(mode="json"),
        "provider_id": provider.capabilities.provider_id,
        "required_controls": [],
    }
    job = store.create_or_get(
        tenant_id="tenant-a", project_id="project-a",
        idempotency_key="heartbeat", request_sha256=store.request_digest(request),
    )
    claimed = store.claim(job["job_id"])
    assert claimed is not None
    assert store.renew_lease(job_id=job["job_id"], lease_token=claimed["lease_token"])
    assert not store.renew_lease(job_id=job["job_id"], lease_token="stale-worker-token")


def test_expired_lease_reclaim_fences_out_previous_worker(tmp_path):
    from datetime import datetime, timedelta, timezone

    line, voice = durable_request()
    provider = DurableFakeProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3", lease_seconds=10)
    request = {
        "line": line.model_dump(mode="json"),
        "voice": voice.model_dump(mode="json"),
        "provider_id": provider.capabilities.provider_id,
        "required_controls": [],
    }
    job = store.create_or_get(
        tenant_id="tenant-a", project_id="project-a",
        idempotency_key="reclaim", request_sha256=store.request_digest(request),
    )
    first = store.claim(job["job_id"])
    assert first is not None
    with closing(store._connect()) as db:
        db.execute(
            "UPDATE speech_generation_jobs SET lease_expires_at=? WHERE job_id=?",
            ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), job["job_id"]),
        )
    second = store.claim(job["job_id"])
    assert second is not None
    assert second["lease_token"] != first["lease_token"]
    assert not store.renew_lease(job_id=job["job_id"], lease_token=first["lease_token"])



def test_durable_generation_renews_lease_during_long_provider_call(tmp_path):
    class SlowProvider(DurableFakeProvider):
        async def synthesize(self, line, voice, *, idempotency_key):
            await asyncio.sleep(3.6)
            return await super().synthesize(line, voice, idempotency_key=idempotency_key)

    line, voice = durable_request()
    provider = SlowProvider()
    store = SQLiteSpeechGenerationStore(tmp_path / "speech.sqlite3", lease_seconds=10)
    request = {
        "line": line.model_dump(mode="json"),
        "voice": voice.model_dump(mode="json"),
        "provider_id": provider.capabilities.provider_id,
        "required_controls": [],
    }
    job = store.create_or_get(
        tenant_id="tenant-a", project_id="project-a",
        idempotency_key="long-running", request_sha256=store.request_digest(request),
    )

    async def run_and_probe():
        task = asyncio.create_task(generate_dialogue_take_durable(
            provider, line, voice, store=store, tenant_id="tenant-a",
            project_id="project-a", idempotency_key="long-running",
        ))
        await asyncio.sleep(3.4)
        # The heartbeat has renewed the lease; a competing worker cannot claim it.
        assert store.claim(job["job_id"]) is None
        return await task

    take = asyncio.run(run_and_probe())
    assert take.line_id == line.line_id
    assert provider.calls == 1
