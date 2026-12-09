from datetime import datetime, timezone

import pytest

from cinestage.execution.worker import ExecutionBackend, ExecutionWorker, LocalExecutionBackend


class FakeBackend:
    def __init__(self, results):
        self.results = iter(results)
        self.calls = []

    def run_once(self, worker_id):
        self.calls.append(worker_id)
        result = next(self.results)
        if result == "stop":
            worker.stop()
            return None
        return result

    def health(self):
        return {"available": True}


def test_local_backend_delegates_to_durable_execution_service():
    class Service:
        def run_one(self, worker_id, *, lease_seconds, poll_delay_seconds):
            return (worker_id, lease_seconds, poll_delay_seconds)

    backend = LocalExecutionBackend(Service(), lease_seconds=90, poll_delay_seconds=4)
    assert isinstance(backend, ExecutionBackend)
    assert backend.run_once("desktop-worker") == ("desktop-worker", 90, 4)
    assert backend.health()["backend"] == "local-sqlite"


def test_worker_stops_gracefully_when_backend_requests_stop():
    global worker
    backend = FakeBackend([None, "stop"])
    worker = ExecutionWorker(backend, "worker-test", idle_wait_seconds=0.001)
    worker.run_forever()
    assert backend.calls == ["worker-test", "worker-test"]


def test_worker_validates_configuration():
    class Backend:
        def run_once(self, worker_id): return None
        def health(self): return {"available": True}

    with pytest.raises(ValueError):
        ExecutionWorker(Backend(), "", idle_wait_seconds=0.1)
    with pytest.raises(ValueError):
        ExecutionWorker(Backend(), "worker", idle_wait_seconds=0)
    with pytest.raises(ValueError):
        LocalExecutionBackend(object(), lease_seconds=1)
