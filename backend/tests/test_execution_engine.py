import pytest
from cinestage.execution import (
    AuthorizationError, ExecutionRejectedError, ExecutionService, JobConflictError,
    JobStatus, JobStore, MockGenerationProvider, ExecutionPrincipal,
)


def attach_test_asset_bible(service, plan):
    """Give service tests a real, generation-ready in-memory Asset Bible."""
    import hashlib
    import json
    from cinestage.assets.bible import (
        AssetBible, AssetKind, AssetRecord, AssetReferenceImage, AssetVersion, ReferenceRole,
    )
    from cinestage.director.compiler_models import AssetSnapshot

    package = plan["routes"][0]["prompt_package"]
    snapshot_id = package.get("asset_snapshot_id", "test-bible:r1")
    bible_id, revision_text = snapshot_id.rsplit(":r", 1)
    assets = []
    normalized_bindings = []
    for index, binding in enumerate(package.get("asset_bindings") or []):
        entity_id = binding.get("entity_id", f"entity-{index}")
        asset_id = binding.get("asset_id", f"asset-{entity_id}")
        version_id = binding.get("version_id", f"version-{entity_id}")
        kind = binding.get("asset_type", "character")
        references = tuple(AssetReferenceImage(
            reference_id=reference_id, asset_version_id=version_id,
            role=ReferenceRole.IDENTITY, content_sha256="a" * 64, approved=True,
        ) for reference_id in binding.get("reference_images", ()))
        version = AssetVersion(
            version_id=version_id, version_number=1, approved=True, locked=True,
            content_sha256=binding.get("content_hash"), reference_images=references,
        )
        assets.append(AssetRecord(
            asset_id=asset_id, entity_id=entity_id, kind=AssetKind(kind),
            canonical_name=binding.get("name", entity_id), versions=(version,),
            active_version_id=version_id,
        ))
        normalized_bindings.append({
            "entity_id": entity_id, "asset_id": asset_id, "version_id": version_id,
            "asset_type": kind, "content_hash": binding.get("content_hash"),
            "reference_images": list(binding.get("reference_images", ())),
        })
    bible = AssetBible(
        project_id="test-project", bible_id=bible_id, revision=int(revision_text),
        assets=tuple(assets),
    )
    snapshot = AssetSnapshot.from_asset_bible(bible)
    canonical = json.dumps(snapshot.model_dump(mode="json", exclude_none=True),
        sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    package.update({
        "asset_snapshot_id": snapshot.snapshot_id,
        "asset_snapshot_version": snapshot.version,
        "asset_snapshot_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "asset_bindings": normalized_bindings,
    })
    parameters = dict(package.get("task_parameters") or {})
    parameters["reference_images"] = [
        reference for binding in normalized_bindings for reference in binding["reference_images"]
    ]
    package["task_parameters"] = parameters

    class Repository:
        def get(self, *, tenant_id, project_id, bible_id):
            assert tenant_id == "test-tenant"
            assert project_id == "test-project"
            assert bible_id == snapshot.snapshot_id.split(":r", 1)[0]
            return bible

    service.asset_bible_repository = Repository()

def compiled_plan():
    revision_id, revision_hash = "test-approved-revision", "c" * 64
    package = {"provider_id": "mock", "model_id": "mock-v1",
        "intent_revision_id": revision_id, "intent_sha256": revision_hash,
        "positive_prompt": "two people exchange a cup", "task_parameters": {"duration": 6}}
    return {"plan": {"intent_revision_id": revision_id, "intent_sha256": revision_hash},
        "compilation_blocked": False, "requires_director_review": False,
        "routes": [{"route": "video", "enabled": True, "prompt_package": package}]}


def test_principal(user_id="test-user", tenant_id="test-tenant", project_id="test-project"):
    return ExecutionPrincipal(user_id=user_id, tenant_id=tenant_id, project_id=project_id,
        scopes=frozenset({"execution:create", "execution:cancel", "execution:read"}))


def authorized_create(service, plan, idempotency_key):
    from types import SimpleNamespace

    class ApprovedRevisionStore:
        record = SimpleNamespace(revision_id="test-approved-revision", status="approved",
            content_sha256="c" * 64, content={})
        def get_revision(self, revision_id):
            return self.record
        def verify_integrity(self, revision_id):
            return True

    revisions = ApprovedRevisionStore()
    attach_test_asset_bible(service, plan)
    approval = service.issue_authorization(plan, revision_store=revisions,
        revision_id=revisions.record.revision_id, principal=test_principal(), route="video")
    return service.create_authorized_job(plan, revision_store=revisions,
        revision_id=revisions.record.revision_id, principal=test_principal(),
        receipt=approval["receipt"], route="video", idempotency_key=idempotency_key)

def test_job_creation_is_idempotent_and_pins_input(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    snapshot = {"prompt": {"text": "hello"}}
    first, created = store.create_job(idempotency_key="request-1", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot=snapshot)
    again, created_again = store.create_job(idempotency_key="request-1", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot=snapshot)
    assert created is True and created_again is False
    assert first.job_id == again.job_id
    assert first.input_sha256 == again.input_sha256
    with pytest.raises(JobConflictError):
        store.create_job(idempotency_key="request-1", route="video",
            provider_id="mock", model_id="mock-v1", input_snapshot={"prompt": "changed"})

def test_claim_lease_and_success_transition(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    job, _ = store.create_job(idempotency_key="request-2", route="keyframe",
        provider_id="mock", model_id="mock-v1", input_snapshot={"prompt": "frame"})
    claimed = store.claim_next("worker-a")
    assert claimed.job_id == job.job_id
    assert claimed.status == JobStatus.RUNNING
    with pytest.raises(JobConflictError):
        store.finish_attempt(job.job_id, "worker-b", success=True)
    done = store.finish_attempt(job.job_id, "worker-a", success=True,
        provider_job_id="provider-1", output={"uri": "mock://frame"}, actual_cost=0.0)
    assert done.status == JobStatus.SUCCEEDED
    assert done.attempt_count == 1
    assert done.attempts[0].status == "succeeded"
    assert done.actual_cost == 0.0

def test_failed_attempt_is_retried_then_terminal(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    job, _ = store.create_job(idempotency_key="request-3", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot={}, max_attempts=2)
    first = store.claim_next("worker-a")
    retried = store.finish_attempt(job.job_id, "worker-a", success=False, error="temporary")
    assert retried.status == JobStatus.QUEUED
    # Make the retry immediately eligible without sleeping.
    with store._connect() as db:
        db.execute("UPDATE jobs SET next_attempt_at=NULL WHERE job_id=?", (job.job_id,))
    second = store.claim_next("worker-b")
    assert second.attempt_count == 2
    failed = store.finish_attempt(job.job_id, "worker-b", success=False, error="permanent")
    assert failed.status == JobStatus.FAILED
    assert len(failed.attempts) == 2

def test_cancel_queued_job(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    job, _ = store.create_job(idempotency_key="request-4", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot={})
    assert store.cancel(job.job_id).status == JobStatus.CANCELLED
    assert store.claim_next("worker") is None

def test_execution_requires_explicit_authorization_and_valid_route(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    provider = MockGenerationProvider()
    service = ExecutionService(store, {"mock": provider})
    with pytest.raises(AuthorizationError):
        service.create_job(compiled_plan(), route="video", idempotency_key="x", user_authorized=False)
    blocked = compiled_plan() | {"compilation_blocked": True}
    with pytest.raises(ExecutionRejectedError):
        service.create_job(blocked, route="video", idempotency_key="y", user_authorized=True)
    with pytest.raises(ExecutionRejectedError):
        service.create_job(compiled_plan(), route="keyframe", idempotency_key="z", user_authorized=True)

def test_mock_provider_execution_end_to_end(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    provider = MockGenerationProvider()
    service = ExecutionService(store, {"mock": provider})
    job, created = authorized_create(service, compiled_plan(), "authorized-1")
    assert created and job.status == JobStatus.QUEUED
    done = service.run_one("worker-1")
    assert done.status == JobStatus.SUCCEEDED
    assert done.output["asset_uri"].startswith("mock://generated/")
    assert done.actual_cost == 0.0


class DeferredProvider(MockGenerationProvider):
    def __init__(self):
        super().__init__()
        self.poll_calls = 0

    def poll(self, provider_job_id):
        from cinestage.execution.providers import ProviderStatus
        self.poll_calls += 1
        if self.poll_calls < 3:
            return ProviderStatus("running")
        return ProviderStatus("succeeded", {"asset_uri": "mock://deferred/final"}, actual_cost=0.25)


def test_remote_polling_does_not_consume_generation_attempts(tmp_path):
    store = JobStore(tmp_path / "polling.sqlite")
    provider = DeferredProvider()
    service = ExecutionService(store, {"mock": provider})
    job, _ = authorized_create(service, compiled_plan(), "deferred-job")

    first = service.run_one("worker-a")
    assert first.status == JobStatus.RUNNING
    assert first.attempt_count == 1
    assert first.provider_job_id == "mock-1"
    assert first.attempts[0].status == "running"
    assert first.next_poll_at is not None

    # Make the scheduled poll immediately due without sleeping.
    with store._connect() as db:
        db.execute("UPDATE jobs SET next_poll_at=NULL WHERE job_id=?", (job.job_id,))
    second = service.run_one("worker-b")
    assert second.status == JobStatus.RUNNING
    assert second.attempt_count == 1
    assert len(second.attempts) == 1
    assert provider.poll_calls == 2

    with store._connect() as db:
        db.execute("UPDATE jobs SET next_poll_at=NULL WHERE job_id=?", (job.job_id,))
    third = service.run_one("worker-c")
    assert third.status == JobStatus.SUCCEEDED
    assert third.attempt_count == 1
    assert len(third.attempts) == 1
    assert third.actual_cost == 0.25
    assert provider.poll_calls == 3


def test_poll_transport_error_keeps_remote_job_and_attempt(tmp_path):
    from cinestage.execution.providers import ProviderStatus

    class FlakyPollProvider(MockGenerationProvider):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def poll(self, provider_job_id):
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("temporary network timeout")
            return ProviderStatus("succeeded", {"asset_uri": "mock://recovered"})

    store = JobStore(tmp_path / "poll-error.sqlite")
    provider = FlakyPollProvider()
    service = ExecutionService(store, {"mock": provider})
    job, _ = authorized_create(service, compiled_plan(), "poll-error-job")

    waiting = service.run_one("worker-a")
    assert waiting.status == JobStatus.RUNNING
    assert waiting.attempt_count == 1
    assert waiting.provider_job_id == "mock-1"
    assert "TimeoutError" in waiting.error

    with store._connect() as db:
        db.execute("UPDATE jobs SET next_poll_at=NULL WHERE job_id=?", (job.job_id,))
    done = service.run_one("worker-b")
    assert done.status == JobStatus.SUCCEEDED
    assert done.attempt_count == 1
    assert len(done.attempts) == 1


def test_worker_lease_heartbeat_extends_lease(tmp_path):
    store = JobStore(tmp_path / "heartbeat.sqlite")
    job, _ = store.create_job(idempotency_key="heartbeat", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot={})
    claimed = store.claim_next("worker-a", lease_seconds=1)
    extended = store.heartbeat(job.job_id, "worker-a", lease_seconds=90)
    assert extended.lease_expires_at > claimed.lease_expires_at
    with pytest.raises(JobConflictError):
        store.heartbeat(job.job_id, "worker-b", lease_seconds=90)


def test_running_job_cancellation_calls_provider_and_closes_attempt(tmp_path):
    store = JobStore(tmp_path / "cancel-running.sqlite")
    provider = MockGenerationProvider()
    service = ExecutionService(store, {"mock": provider})
    job, _ = authorized_create(service, compiled_plan(), "cancel-running")
    claimed = store.claim_next("worker-a")
    store.record_submission(job.job_id, "worker-a", "remote-job-1", 0.0)
    cancelled = service.cancel_job(job.job_id, principal=test_principal())
    assert cancelled.status == JobStatus.CANCELLED
    assert cancelled.cancel_requested is True
    assert "remote-job-1" in provider.cancelled
    assert cancelled.attempts[0].status == "cancelled"
    with pytest.raises(JobConflictError):
        store.finish_attempt(job.job_id, "worker-a", success=True)


def test_cancel_running_without_remote_submission_is_persisted(tmp_path):
    store = JobStore(tmp_path / "cancel-before-submit.sqlite")
    job, _ = store.create_job(idempotency_key="cancel-before-submit", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot={})
    store.claim_next("worker-a")
    cancelled = store.request_cancel(job.job_id)
    assert cancelled.cancel_requested is True
    done = store.finalize_cancel(job.job_id)
    assert done.status == JobStatus.CANCELLED
    assert done.attempts[0].status == "cancelled"


def test_background_heartbeat_prevents_lease_reclaim_during_long_call(tmp_path):
    import time
    from cinestage.execution import LeaseHeartbeat

    store = JobStore(tmp_path / "long-call.sqlite")
    job, _ = store.create_job(idempotency_key="long-call", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot={})
    claimed = store.claim_next("worker-a", lease_seconds=1)

    with LeaseHeartbeat(store, job.job_id, "worker-a", lease_seconds=1):
        time.sleep(1.25)
        assert store.claim_next("worker-b", lease_seconds=1) is None

    completed = store.finish_attempt(job.job_id, "worker-a", success=True)
    assert completed.status == JobStatus.SUCCEEDED
    assert completed.attempt_count == 1
    assert claimed.lease_owner == "worker-a"


def test_authorization_receipt_is_bound_to_trusted_revision_and_consumed_atomically(tmp_path):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from cinestage.execution import JobConflictError

    class TrustedRevisionStore:
        def __init__(self):
            self.record = SimpleNamespace(
                revision_id="revision-approved-1", status="approved",
                content_sha256="a" * 64, content={"revision_id": "revision-approved-1"})
        def get_revision(self, revision_id):
            assert revision_id == self.record.revision_id
            return self.record
        def verify_integrity(self, revision_id):
            return True

    revision_store = TrustedRevisionStore()
    plan = {
        "plan": {"intent_revision_id": revision_store.record.revision_id,
                 "intent_sha256": revision_store.record.content_sha256},
        "compilation_blocked": False, "requires_director_review": False,
        "routes": [{"route": "video", "enabled": True, "prompt_package": {
            "provider_id": "mock", "model_id": "mock-v1",
            "intent_revision_id": revision_store.record.revision_id,
            "intent_sha256": revision_store.record.content_sha256,
            "positive_prompt": "A cinematic scene", "estimated_cost": 0.42}}]
    }
    store = JobStore(tmp_path / "authorized.sqlite")
    service = ExecutionService(store, {"mock": MockGenerationProvider()})
    attach_test_asset_bible(service, plan)
    approval = service.issue_authorization(
        plan, revision_store=revision_store, revision_id=revision_store.record.revision_id,
        principal=test_principal(user_id="user-123"), route="video", ttl_seconds=120)
    job, created = service.create_authorized_job(
        plan, revision_store=revision_store, revision_id=revision_store.record.revision_id,
        principal=test_principal(user_id="user-123"), receipt=approval["receipt"], route="video",
        idempotency_key="one-time-approved-job")
    assert created is True
    assert job.status == JobStatus.QUEUED
    assert job.input_snapshot["director_revision_sha256"] == "a" * 64

    replay, replay_created = service.create_authorized_job(
        plan, revision_store=revision_store, revision_id=revision_store.record.revision_id,
        principal=test_principal(user_id="user-123"), receipt=approval["receipt"], route="video",
        idempotency_key="one-time-approved-job")
    assert replay_created is False
    assert replay.job_id == job.job_id

    with pytest.raises(JobConflictError):
        service.create_authorized_job(
            plan, revision_store=revision_store, revision_id=revision_store.record.revision_id,
            principal=test_principal(user_id="another-user"), receipt=approval["receipt"], route="video",
            idempotency_key="replay-as-another-user")


def test_authorization_receipt_rejects_unapproved_revision_and_plan_tampering(tmp_path):
    from types import SimpleNamespace

    class RevisionStoreStub:
        def __init__(self, status):
            self.record = SimpleNamespace(revision_id="rev-2", status=status,
                content_sha256="b" * 64, content={})
        def get_revision(self, revision_id):
            return self.record
        def verify_integrity(self, revision_id):
            return True

    store = JobStore(tmp_path / "reject-auth.sqlite")
    service = ExecutionService(store, {"mock": MockGenerationProvider()})
    plan = {"plan": {"intent_revision_id": "rev-2", "intent_sha256": "b" * 64},
        "compilation_blocked": False, "requires_director_review": False,
        "routes": [{"route": "video", "enabled": True, "prompt_package": {
            "provider_id": "mock", "model_id": "mock-v1",
            "intent_revision_id": "rev-2", "intent_sha256": "b" * 64}}]}
    with pytest.raises(ExecutionRejectedError):
        service.issue_authorization(plan, revision_store=RevisionStoreStub("draft"),
            revision_id="rev-2", principal=test_principal(user_id="user-1"), route="video")

    trusted = RevisionStoreStub("locked")
    attach_test_asset_bible(service, plan)
    approval = service.issue_authorization(plan, revision_store=trusted,
        revision_id="rev-2", principal=test_principal(user_id="user-1"), route="video")
    tampered = {**plan, "routes": [{"route": "video", "enabled": True,
        "prompt_package": {"provider_id": "mock", "model_id": "mock-v1",
            "intent_revision_id": "rev-2", "intent_sha256": "b" * 64,
            "positive_prompt": "Changed after authorization"}}]}
    attach_test_asset_bible(service, tampered)
    with pytest.raises(JobConflictError):
        service.create_authorized_job(tampered, revision_store=trusted,
            revision_id="rev-2", principal=test_principal(user_id="user-1"), receipt=approval["receipt"],
            route="video", idempotency_key="tampered-plan")


def _issue_test_receipt(store, *, estimated_cost=0.25, ttl_seconds=60):
    from datetime import datetime, timedelta, timezone
    return store.issue_authorization_receipt(
        user_id="receipt-user", revision_id="receipt-revision",
        revision_sha256="d" * 64, plan_sha256="e" * 64,
        route="video", provider_id="mock", model_id="mock-v1",
        estimated_cost=estimated_cost,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds))


def _consume_test_receipt(store, receipt, *, idempotency_key="receipt-job", estimated_cost=0.25):
    return store.create_job_with_receipt(
        receipt=receipt, user_id="receipt-user", revision_id="receipt-revision",
        revision_sha256="d" * 64, plan_sha256="e" * 64,
        idempotency_key=idempotency_key, route="video", provider_id="mock",
        model_id="mock-v1", input_snapshot={"prompt": "approved"},
        estimated_cost=estimated_cost)


def test_authorization_receipt_expiry_is_enforced_at_consumption(tmp_path):
    store = JobStore(tmp_path / "expired-receipt.sqlite")
    receipt = _issue_test_receipt(store)
    with store._connect() as db:
        db.execute("UPDATE authorization_receipts SET expires_at=? WHERE receipt_hash=?",
            ("2000-01-01T00:00:00+00:00",
             __import__("hashlib").sha256(receipt.encode("utf-8")).hexdigest()))
    with pytest.raises(JobConflictError, match="expired"):
        _consume_test_receipt(store, receipt)
    assert store.list_jobs() == ()


def test_authorization_receipt_concurrent_consumption_creates_only_one_job(tmp_path):
    import threading
    store = JobStore(tmp_path / "receipt-race.sqlite")
    receipt = _issue_test_receipt(store)
    barrier = threading.Barrier(2)
    outcomes = []
    lock = threading.Lock()

    def consume(key):
        barrier.wait()
        try:
            result = _consume_test_receipt(store, receipt, idempotency_key=key)
            outcome = ("created", result[0].job_id)
        except JobConflictError:
            outcome = ("rejected", key)
        with lock:
            outcomes.append(outcome)

    workers = [threading.Thread(target=consume, args=(f"race-{i}",)) for i in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)
    assert all(not worker.is_alive() for worker in workers)
    assert sum(kind == "created" for kind, _ in outcomes) == 1
    assert sum(kind == "rejected" for kind, _ in outcomes) == 1
    assert len(store.list_jobs()) == 1


def test_authorization_receipt_job_insert_failure_rolls_back_consumption(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "receipt-rollback.sqlite")
    receipt = _issue_test_receipt(store)
    original_event = store._event

    def fail_event(*args, **kwargs):
        raise RuntimeError("simulated event insert failure")

    monkeypatch.setattr(store, "_event", fail_event)
    with pytest.raises(RuntimeError, match="simulated"):
        _consume_test_receipt(store, receipt)
    assert store.list_jobs() == ()
    with store._connect() as db:
        row = db.execute("SELECT consumed_at, consumed_job_id FROM authorization_receipts").fetchone()
        assert row["consumed_at"] is None
        assert row["consumed_job_id"] is None

    monkeypatch.setattr(store, "_event", original_event)
    job, created = _consume_test_receipt(store, receipt)
    assert created is True
    assert job.status == JobStatus.QUEUED


@pytest.mark.parametrize("invalid_cost", [float("nan"), float("inf"), float("-inf"), -0.01])
def test_execution_cost_estimates_reject_non_finite_or_negative_values(tmp_path, invalid_cost):
    store = JobStore(tmp_path / "invalid-cost.sqlite")
    with pytest.raises(ValueError, match="finite and non-negative"):
        store.create_job(idempotency_key="invalid-cost", route="video",
            provider_id="mock", model_id="mock-v1", input_snapshot={},
            estimated_cost=invalid_cost)
    with pytest.raises(ValueError, match="finite and non-negative"):
        _issue_test_receipt(store, estimated_cost=invalid_cost)


def test_tenant_project_scoped_job_reads_and_lists_are_isolated(tmp_path):
    from cinestage.execution import JobNotFoundError

    store = JobStore(tmp_path / "tenant-scope.sqlite")
    legacy, _ = store.create_job(idempotency_key="legacy-unscoped", route="video",
        provider_id="mock", model_id="mock-v1", input_snapshot={})
    receipt = store.issue_authorization_receipt(
        user_id="user-a", revision_id="rev-a", revision_sha256="a" * 64,
        plan_sha256="b" * 64, route="video", provider_id="mock", model_id="mock-v1",
        estimated_cost=0.1, expires_at=__import__("datetime").datetime.now(
            __import__("datetime").timezone.utc) + __import__("datetime").timedelta(seconds=60),
        tenant_id="tenant-a", project_id="project-a")
    job, created = store.create_job_with_receipt(
        receipt=receipt, user_id="user-a", revision_id="rev-a",
        revision_sha256="a" * 64, plan_sha256="b" * 64,
        idempotency_key="scoped-a", route="video", provider_id="mock",
        model_id="mock-v1", input_snapshot={"prompt": "approved"},
        estimated_cost=0.1, tenant_id="tenant-a", project_id="project-a")
    assert created
    assert [j.job_id for j in store.list_jobs_scoped(
        tenant_id="tenant-a", project_id="project-a")] == [job.job_id]
    assert store.list_jobs_scoped(tenant_id="tenant-a", project_id="project-b") == ()
    assert store.list_jobs_scoped(tenant_id="tenant-b", project_id="project-a") == ()
    with pytest.raises(JobNotFoundError):
        store.get_job_scoped(job.job_id, tenant_id="tenant-a", project_id="project-b")
    with pytest.raises(JobNotFoundError):
        store.get_job_scoped(legacy.job_id, tenant_id="tenant-a", project_id="project-a")


def test_authorization_receipt_cannot_cross_tenant_or_project(tmp_path):
    store = JobStore(tmp_path / "receipt-scope.sqlite")
    from datetime import datetime, timedelta, timezone
    receipt = store.issue_authorization_receipt(
        user_id="user-a", revision_id="rev-a", revision_sha256="a" * 64,
        plan_sha256="b" * 64, route="video", provider_id="mock", model_id="mock-v1",
        estimated_cost=0.1, expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
        tenant_id="tenant-a", project_id="project-a")
    kwargs = dict(receipt=receipt, user_id="user-a", revision_id="rev-a",
        revision_sha256="a" * 64, plan_sha256="b" * 64,
        idempotency_key="cross-scope", route="video", provider_id="mock",
        model_id="mock-v1", input_snapshot={"prompt": "approved"},
        estimated_cost=0.1)
    with pytest.raises(JobConflictError, match="identity or revision binding"):
        store.create_job_with_receipt(**kwargs, tenant_id="tenant-b", project_id="project-a")
    with pytest.raises(JobConflictError, match="identity or revision binding"):
        store.create_job_with_receipt(**kwargs, tenant_id="tenant-a", project_id="project-b")
    assert store.list_jobs() == ()
    created, is_new = store.create_job_with_receipt(
        **{**kwargs, "idempotency_key": "correct-scope"},
        tenant_id="tenant-a", project_id="project-a")
    assert is_new
    replay, is_new = store.create_job_with_receipt(
        **{**kwargs, "idempotency_key": "correct-scope"},
        tenant_id="tenant-a", project_id="project-a")
    assert not is_new and replay.job_id == created.job_id


def test_scoped_cancel_rejects_cross_project_access(tmp_path):
    from cinestage.execution import JobNotFoundError
    store = JobStore(tmp_path / "scoped-cancel.sqlite")
    from datetime import datetime, timedelta, timezone
    receipt = store.issue_authorization_receipt(
        user_id="user-a", revision_id="rev-a", revision_sha256="a" * 64,
        plan_sha256="b" * 64, route="video", provider_id="mock", model_id="mock-v1",
        estimated_cost=0.1, expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
        tenant_id="tenant-a", project_id="project-a")
    job, _ = store.create_job_with_receipt(
        receipt=receipt, user_id="user-a", revision_id="rev-a",
        revision_sha256="a" * 64, plan_sha256="b" * 64,
        idempotency_key="cancel-scoped", route="video", provider_id="mock",
        model_id="mock-v1", input_snapshot={}, estimated_cost=0.1,
        tenant_id="tenant-a", project_id="project-a")
    with pytest.raises(JobNotFoundError):
        store.request_cancel_scoped(job.job_id, tenant_id="tenant-a", project_id="other")
    assert store.get_job_scoped(job.job_id, tenant_id="tenant-a", project_id="project-a").status == JobStatus.QUEUED
    assert store.request_cancel_scoped(job.job_id, tenant_id="tenant-a", project_id="project-a").cancel_requested is True


def test_execution_service_enforces_principal_scopes_and_project_boundary(tmp_path):
    from cinestage.execution import JobNotFoundError

    store = JobStore(tmp_path / "service-principal-scope.sqlite")
    service = ExecutionService(store, {"mock": MockGenerationProvider()})
    job, _ = authorized_create(service, compiled_plan(), "scope-bound-job")

    wrong_project = test_principal(project_id="another-project")
    with pytest.raises(JobNotFoundError):
        service.get_job(job.job_id, principal=wrong_project)
    with pytest.raises(JobNotFoundError):
        service.cancel_job(job.job_id, principal=wrong_project)

    no_read = ExecutionPrincipal(user_id="reader", tenant_id="test-tenant",
        project_id="test-project", scopes=frozenset())
    with pytest.raises(AuthorizationError, match="execution:read"):
        service.get_job(job.job_id, principal=no_read)
    with pytest.raises(AuthorizationError, match="execution:read"):
        service.list_jobs(principal=no_read)
    with pytest.raises(AuthorizationError, match="execution:cancel"):
        service.cancel_job(job.job_id, principal=no_read)

    assert service.list_jobs(principal=test_principal()) == (job,)
    assert service.get_job(job.job_id, principal=test_principal()).job_id == job.job_id


def test_job_events_are_project_scoped(tmp_path):
    from cinestage.execution import JobNotFoundError
    store = JobStore(tmp_path / "event-scope.sqlite")
    service = ExecutionService(store, {"mock": MockGenerationProvider()})
    job, _ = authorized_create(service, compiled_plan(), "event-scope-job")
    events = service.list_job_events(job.job_id, principal=test_principal())
    assert events and events[0]["event_type"] == "queued"
    with pytest.raises(JobNotFoundError):
        service.list_job_events(job.job_id, principal=test_principal(project_id="other-project"))


def test_legacy_database_migration_quarantines_unscoped_jobs_and_receipts(tmp_path):
    import sqlite3
    from cinestage.execution import JobNotFoundError

    path = tmp_path / "legacy-execution.sqlite"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE jobs (
          job_id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE,
          route TEXT NOT NULL, provider_id TEXT NOT NULL, model_id TEXT NOT NULL,
          status TEXT NOT NULL, input_sha256 TEXT NOT NULL, input_snapshot TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
          max_attempts INTEGER NOT NULL, next_attempt_at TEXT, lease_owner TEXT,
          lease_expires_at TEXT, provider_job_id TEXT, output TEXT, error TEXT,
          estimated_cost REAL, actual_cost REAL
        );
        CREATE TABLE authorization_receipts (
          receipt_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, revision_id TEXT NOT NULL,
          revision_sha256 TEXT NOT NULL, plan_sha256 TEXT NOT NULL, route TEXT NOT NULL,
          provider_id TEXT NOT NULL, model_id TEXT NOT NULL, estimated_cost REAL,
          expires_at TEXT NOT NULL, created_at TEXT NOT NULL, consumed_at TEXT, consumed_job_id TEXT
        );
        CREATE TABLE job_attempts (
          job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
          attempt_number INTEGER NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
          provider_job_id TEXT, status TEXT NOT NULL, error TEXT, output TEXT,
          estimated_cost REAL, actual_cost REAL, PRIMARY KEY(job_id, attempt_number)
        );
        CREATE TABLE job_events (
          event_id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL REFERENCES jobs(job_id),
          occurred_at TEXT NOT NULL, event_type TEXT NOT NULL, details TEXT NOT NULL
        );
        INSERT INTO jobs(job_id,idempotency_key,route,provider_id,model_id,status,input_sha256,
          input_snapshot,created_at,updated_at,max_attempts)
        VALUES('legacy-job','legacy-key','video','mock','mock-v1','queued','abc','{}',
          '2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00',3);
    """)
    db.commit()
    db.close()

    store = JobStore(path)
    with store._connect() as migrated:
        job_columns = {row["name"] for row in migrated.execute("PRAGMA table_info(jobs)")}
        receipt_columns = {row["name"] for row in migrated.execute("PRAGMA table_info(authorization_receipts)")}
        legacy = migrated.execute("SELECT tenant_id,project_id,cancel_requested,next_poll_at FROM jobs WHERE job_id='legacy-job'").fetchone()
    assert {"tenant_id", "project_id", "cancel_requested", "next_poll_at"} <= job_columns
    assert {"tenant_id", "project_id"} <= receipt_columns
    assert tuple(legacy) == (None, None, 0, None)
    with pytest.raises(JobNotFoundError):
        store.get_job_scoped("legacy-job", tenant_id="tenant-default", project_id="project-default")
    assert store.list_jobs_scoped(tenant_id="tenant-default", project_id="project-default") == ()


def test_receipt_store_rejects_partial_scope_and_invalid_cost(tmp_path):
    from datetime import datetime, timedelta, timezone
    store = JobStore(tmp_path / "receipt-validation.sqlite")
    expires = datetime.now(timezone.utc) + timedelta(seconds=60)
    base = dict(user_id="user", revision_id="rev", revision_sha256="a" * 64,
        plan_sha256="b" * 64, route="video", provider_id="mock", model_id="mock-v1",
        estimated_cost=0.0, expires_at=expires)
    with pytest.raises(ValueError, match="tenant_id and project_id"):
        store.issue_authorization_receipt(**base, tenant_id="tenant-only")
    with pytest.raises(ValueError, match="tenant_id and project_id"):
        store.issue_authorization_receipt(**base, tenant_id=" ", project_id="project")
    with pytest.raises(ValueError, match="finite and non-negative"):
        store.issue_authorization_receipt(**(base | {"estimated_cost": float("nan")}),
            tenant_id="tenant", project_id="project")


def test_asset_reference_media_is_resolved_only_at_provider_submission(tmp_path):
    from datetime import datetime, timedelta, timezone
    from cinestage.execution.media_resolver import ProviderMediaReference

    class Resolver:
        def __init__(self):
            self.calls = []
        def resolve(self, **kwargs):
            self.calls.append(kwargs)
            return ProviderMediaReference(
                reference_id=kwargs["reference_id"],
                uri="https://media.example.test/short-lived/object?token=temporary",
                mime_type="image/png", content_sha256="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))

    plan = compiled_plan()
    package = plan["routes"][0]["prompt_package"]
    package.update({
        "asset_snapshot_id": "bible:r7", "asset_snapshot_version": "7",
        "asset_snapshot_sha256": "f" * 64,
        "asset_bindings": [{"entity_id": "hero", "reference_images": ["ref-123"]}],
    })
    resolver = Resolver()
    provider = MockGenerationProvider()
    store = JobStore(tmp_path / "asset-media.sqlite")
    service = ExecutionService(store, {"mock": provider}, media_resolver=resolver)
    job, created = authorized_create(service, plan, "asset-media-job")
    assert created
    assert job.input_snapshot["asset_context"] == {
        "tenant_id": "test-tenant", "project_id": "test-project"}
    assert "resolved_media" not in job.input_snapshot["prompt_package"]

    done = service.run_one("media-worker")
    assert done.status == JobStatus.SUCCEEDED
    assert done.output["provenance"]["job_id"] == done.job_id
    assert done.output["provenance"]["attempt_number"] == 1
    assert done.output["provenance"]["director_revision_id"] == "test-approved-revision"
    assert done.output["provenance"]["review_status"] == "pending_review"
    submitted = provider.submissions["asset-media-job"]["prompt_package"]
    assert submitted["resolved_media"][0]["reference_id"] == "ref-123"
    assert submitted["resolved_media"][0]["uri"].startswith("https://")
    assert resolver.calls[0]["tenant_id"] == "test-tenant"
    assert resolver.calls[0]["project_id"] == "test-project"
    assert resolver.calls[0]["asset_snapshot_id"] == "bible:r7"


def test_asset_reference_requires_resolver_before_authorization(tmp_path):
    plan = compiled_plan()
    plan["routes"][0]["prompt_package"]["asset_bindings"] = [
        {"entity_id": "hero", "reference_images": ["ref-123"]}]
    service = ExecutionService(JobStore(tmp_path / "missing-resolver.sqlite"),
                               {"mock": MockGenerationProvider()})
    from types import SimpleNamespace

    class ApprovedRevisionStore:
        record = SimpleNamespace(revision_id="test-approved-revision", status="approved",
            content_sha256="c" * 64, content={})
        def get_revision(self, revision_id): return self.record
        def verify_integrity(self, revision_id): return True

    with pytest.raises(ExecutionRejectedError, match="media resolver"):
        service.issue_authorization(plan, revision_store=ApprovedRevisionStore(),
            revision_id="test-approved-revision", principal=test_principal(), route="video")


def test_asset_reference_rejects_non_https_provider_media(tmp_path):
    from datetime import datetime, timedelta, timezone
    from cinestage.execution.media_resolver import ProviderMediaReference

    class Resolver:
        def resolve(self, **kwargs):
            return ProviderMediaReference(
                reference_id=kwargs["reference_id"], uri="http://unsafe.example.test/image",
                mime_type="image/png", content_sha256="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))

    plan = compiled_plan()
    plan["routes"][0]["prompt_package"].update({
        "asset_snapshot_id": "bible:r1", "asset_snapshot_version": "1",
        "asset_snapshot_sha256": "a" * 64,
        "asset_bindings": [{"entity_id": "hero", "reference_images": ["ref-unsafe"]}],
    })
    provider = MockGenerationProvider()
    service = ExecutionService(JobStore(tmp_path / "unsafe-media.sqlite"),
        {"mock": provider}, media_resolver=Resolver())
    job, _ = authorized_create(service, plan, "unsafe-media-job")
    failed = service.run_one("unsafe-worker")
    # Transient submit failures are retried; no provider job is created.
    assert failed.status == JobStatus.QUEUED
    assert "HTTPS URL" in failed.error
    assert provider.submissions == {}
    assert job.input_snapshot["prompt_package"].get("resolved_media") is None


def test_idempotency_key_is_scoped_to_tenant_and_project(tmp_path):
    from datetime import datetime, timedelta, timezone
    store = JobStore(tmp_path / "tenant-scoped.sqlite")

    def create_for(tenant, project, user):
        expires = datetime.now(timezone.utc) + timedelta(minutes=5)
        receipt = store.issue_authorization_receipt(
            user_id=user, revision_id="rev-1", revision_sha256="a" * 64,
            plan_sha256="b" * 64, route="video", provider_id="mock",
            model_id="mock-v1", estimated_cost=0.0, expires_at=expires,
            tenant_id=tenant, project_id=project,
        )
        return store.create_job_with_receipt(
            receipt=receipt, user_id=user, revision_id="rev-1",
            revision_sha256="a" * 64, plan_sha256="b" * 64,
            idempotency_key="ep01-shot01", route="video", provider_id="mock",
            model_id="mock-v1", input_snapshot={"shot": "same"}, estimated_cost=0.0,
            tenant_id=tenant, project_id=project,
        )

    first, created = create_for("tenant-a", "project-a", "user-a")
    second, second_created = create_for("tenant-b", "project-b", "user-b")
    assert created is True and second_created is True
    assert first.job_id != second.job_id
    with pytest.raises(JobConflictError):
        create_for("tenant-a", "project-a", "user-a")


def test_legacy_global_idempotency_migration_preserves_jobs_and_children(tmp_path):
    import sqlite3

    database = tmp_path / "legacy-jobs.sqlite"
    with sqlite3.connect(database) as db:
        db.executescript("""
            CREATE TABLE jobs (
              job_id TEXT PRIMARY KEY, tenant_id TEXT, project_id TEXT,
              idempotency_key TEXT NOT NULL UNIQUE, route TEXT NOT NULL,
              provider_id TEXT NOT NULL, model_id TEXT NOT NULL, status TEXT NOT NULL,
              input_sha256 TEXT NOT NULL, input_snapshot TEXT NOT NULL,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
              attempt_count INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL,
              next_attempt_at TEXT, next_poll_at TEXT,
              cancel_requested INTEGER NOT NULL DEFAULT 0, lease_owner TEXT,
              lease_expires_at TEXT, provider_job_id TEXT, output TEXT, error TEXT,
              estimated_cost REAL, actual_cost REAL
            );
            CREATE TABLE job_attempts (
              job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
              attempt_number INTEGER NOT NULL, started_at TEXT NOT NULL,
              finished_at TEXT, provider_job_id TEXT, status TEXT NOT NULL,
              error TEXT, output TEXT, estimated_cost REAL, actual_cost REAL,
              PRIMARY KEY(job_id, attempt_number)
            );
            CREATE TABLE job_events (
              event_id INTEGER PRIMARY KEY AUTOINCREMENT,
              job_id TEXT NOT NULL REFERENCES jobs(job_id),
              occurred_at TEXT NOT NULL, event_type TEXT NOT NULL, details TEXT NOT NULL
            );
            INSERT INTO jobs(job_id,idempotency_key,route,provider_id,model_id,status,
              input_sha256,input_snapshot,created_at,updated_at,max_attempts)
              VALUES('legacy-job','legacy-key','video','mock','mock-v1','succeeded',
                'aaaaaaaa','{}','2026-01-01','2026-01-01',3);
            INSERT INTO job_attempts(job_id,attempt_number,started_at,status)
              VALUES('legacy-job',1,'2026-01-01','succeeded');
            INSERT INTO job_events(job_id,occurred_at,event_type,details)
              VALUES('legacy-job','2026-01-01','queued','{}');
        """)

    JobStore(database)
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT job_id FROM jobs WHERE idempotency_key='legacy-key'").fetchone() == ("legacy-job",)
        assert db.execute("SELECT COUNT(*) FROM job_attempts WHERE job_id='legacy-job'").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM job_events WHERE job_id='legacy-job'").fetchone() == (1,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        indexes = db.execute("PRAGMA index_list(jobs)").fetchall()
        unique_columns = []
        for index in indexes:
            if index[2]:
                unique_columns.append(tuple(row[2] for row in db.execute(
                    "PRAGMA index_info('" + index[1] + "')").fetchall()))
        assert ("tenant_id", "project_id", "idempotency_key") in unique_columns
