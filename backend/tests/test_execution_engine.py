import pytest
from cinestage.execution import (
    AuthorizationError, ExecutionRejectedError, ExecutionService, JobConflictError,
    JobStatus, JobStore, MockGenerationProvider,
)

def compiled_plan():
    package = {"provider_id": "mock", "model_id": "mock-v1",
        "positive_prompt": "two people exchange a cup", "task_parameters": {"duration": 6}}
    return {"compilation_blocked": False, "requires_director_review": False,
        "routes": [{"route": "video", "enabled": True, "prompt_package": package}]}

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
    job, created = service.create_job(compiled_plan(), route="video",
        idempotency_key="authorized-1", user_authorized=True)
    assert created and job.status == JobStatus.QUEUED
    done = service.run_one("worker-1")
    assert done.status == JobStatus.SUCCEEDED
    assert done.output["asset_uri"].startswith("mock://generated/")
    assert done.actual_cost == 0.0
