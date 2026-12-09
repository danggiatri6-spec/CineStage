import pytest

from cinestage.runtime_contracts import (
    RuntimeCapability, RuntimeDescriptor, RuntimeHealth,
)


def descriptor():
    return RuntimeDescriptor(
        runtime_id="local-dev", deployment="desktop_local", version="0.1",
        project_format_version="2",
        capabilities=(
            RuntimeCapability("native_render", True),
            RuntimeCapability("cloud_sync", False, "No remote account configured"),
        ),
    )


def test_runtime_descriptor_reports_only_declared_capabilities():
    value = descriptor()
    assert value.supports("native_render")
    assert not value.supports("cloud_sync")
    assert value.unavailable_reason("cloud_sync") == "No remote account configured"
    assert value.unavailable_reason("unknown") == "capability was not declared by this runtime"


def test_runtime_descriptor_rejects_duplicate_capabilities_and_engine_forks():
    with pytest.raises(ValueError, match="unique"):
        RuntimeDescriptor(
            runtime_id="r", deployment="cloud_remote", version="1",
            project_format_version="2",
            capabilities=(RuntimeCapability("render", True), RuntimeCapability("render", False, "disabled")),
        )
    with pytest.raises(ValueError, match="celstudio"):
        RuntimeDescriptor(
            runtime_id="r", deployment="cloud_remote", version="1",
            project_format_version="2", capabilities=(), engine_id="other-engine",
        )


def test_runtime_capability_requires_reason_for_unavailable_features():
    with pytest.raises(ValueError, match="explain"):
        RuntimeCapability("gpu_render", False)
    assert RuntimeHealth(True, "2026-12-09T00:00:00Z").healthy


def test_runtime_contract_rejects_unknown_deployment_and_invalid_health_timestamp():
    with pytest.raises(ValueError, match="deployment"):
        RuntimeDescriptor(
            runtime_id="r", deployment="mobile", version="1",
            project_format_version="2", capabilities=(),
        )
    with pytest.raises(ValueError, match="ISO-8601"):
        RuntimeHealth(True, "not-a-time")


def test_runtime_health_rejects_timezone_naive_timestamp():
    with pytest.raises(ValueError, match="timezone"):
        RuntimeHealth(True, "2026-12-09T12:00:00")
